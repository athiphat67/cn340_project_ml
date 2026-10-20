"""HTTP liveness and read-only worker status for a persistent collector host."""

from __future__ import annotations

import argparse
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import logging
import os
import threading
from time import perf_counter
from typing import Any, Callable

from .collect_settrade import STOP_EXIT_CODE, run_continuous
from ..market_data.supabase_storage import StorageError, SupabaseStorage
from ..market_data.feed_policy import load_settings
from ..prediction.trading_calendar import CalendarError, load_calendar


class CollectorStatus:
    def __init__(self, *, mode: str = "settrade", poll_interval_seconds: int | None = None) -> None:
        self._lock = threading.Lock()
        self._values: dict[str, Any] = {
            "source": "hybrid" if mode == "hybrid" else "settrade_web", "state": "starting",
            "poll_interval_seconds": poll_interval_seconds if poll_interval_seconds is not None
            else load_settings()["poll_seconds"] if mode == "hybrid" else 60,
            "started_at": datetime.now(UTC).isoformat(), "last_cycle_at": None,
            "last_success_at": None, "next_start": None,
        }

    def observe(self, event: dict[str, Any]) -> None:
        now = datetime.now(UTC).isoformat()
        with self._lock:
            kind = event.get("record_type")
            if kind == "collection_wait":
                self._values.update(state="waiting", next_start=event.get("next_start"))
            elif kind == "collection_cycle":
                self._values.update(state="collecting", last_cycle_at=now, next_start=None)
                for key in ("session", "scheduled_at", "status", "symbols_ok", "symbols_error", "candles_upserted"):
                    self._values[key] = event.get(key)
                if event.get("symbols_ok", 0) > 0:
                    self._values["last_success_at"] = now
                self._values["browser_circuit_open"] = event.get("browser_circuit_open", False)
                self._values["provider_cooldown_until"] = event.get("provider_cooldown_until")
                self._values["symbols"] = {
                    symbol: {key: item.get(key) for key in ("status", "source", "mode", "fallback_active", "invalid_rows", "primary_error")}
                    for symbol, item in event.get("symbols", {}).items()
                    if symbol in {"ADVANC", "KBANK", "BBL", "KTB", "SCB", "TRUE", "TTB"} and isinstance(item, dict)
                }

    def finish(self, state: str) -> None:
        with self._lock:
            self._values.update(state=state, stopped_at=datetime.now(UTC).isoformat(), next_start=None)

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return dict(self._values)


def run_worker(status: CollectorStatus, storage: SupabaseStorage, *, calendar, run: Callable | None = None,
               mode: str = "settrade") -> None:
    try:
        if run is None:
            if mode == "hybrid":
                from .collect_market import run_continuous as run
            else:
                run = run_continuous
        result = run(storage, calendar=calendar, on_event=status.observe)
        status.finish(result["status"])
    except CalendarError:
        status.finish("calendar_unavailable")
    except Exception as error:
        logging.getLogger(__name__).error("Collector stopped (%s)", type(error).__name__)
        status.finish("error")


def make_server(status: CollectorStatus, *, host: str = "0.0.0.0", port: int = 7860) -> ThreadingHTTPServer:
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            started = perf_counter()
            route = self.path.split("?", 1)[0]
            if route not in {"/", "/livez", "/health"}:
                self.send_error(404)
                self._access_log(404, started)
                return
            state = status.snapshot()
            active = state["state"] in {"starting", "waiting", "collecting"} and state.get("status") != "storage_error"
            # Liveness stays up after a source stop, so host health checks cannot reset its circuit.
            if route == "/health":
                payload = state
            elif route == "/livez":
                errors = sorted({item.get("primary_error") for item in state.get("symbols", {}).values()
                                 if item.get("primary_error")})
                payload = {"status": "running", "collector_state": state["state"],
                           "last_cycle_at": state.get("last_cycle_at"),
                           "last_source_errors": errors,
                           "provider_cooldown_until": state.get("provider_cooldown_until")}
            else:
                payload = {"status": "running", "collector_state": state["state"]}
            body = json.dumps(payload, separators=(",", ":")).encode()
            code = 200 if route != "/health" or active else 503
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            self._access_log(code, started)

        def _access_log(self, status_code: int, started: float) -> None:
            # Log only a fixed route label and response metadata; never headers,
            # query parameters, client address, request body, or credentials.
            safe_route = self.path.split("?", 1)[0]
            if safe_route not in {"/", "/livez", "/health"}:
                safe_route = "/<unknown>"
            logging.getLogger(__name__).info(json.dumps({
                "event": "http_access", "method": "GET", "route": safe_route,
                "status": status_code, "duration_ms": round((perf_counter() - started) * 1000, 2),
            }, separators=(",", ":")))

        def log_message(self, *_args: Any) -> None:
            pass

    return ThreadingHTTPServer((host, port), Handler)


def check_storage(storage: SupabaseStorage, *, mode: str = "settrade") -> dict[str, Any]:
    """Read schema columns without fetching market rows or writing to the database."""
    checks = {}
    tables = ["observations", "candles_5m", "candles_10m", "candles_30m", "daily_market_history"]
    if mode == "hybrid":
        tables.append("market_bars_1m_latest")
    for table in tables:
        try:
            storage._request("GET", table, query=[("select", "source,symbol"), ("limit", "0")])
            checks[table] = "accessible"
        except StorageError:
            checks[table] = "unavailable"
    return {"ready": all(value == "accessible" for value in checks.values()), "tables": checks,
            "scope": "read-only column access; does not verify indexes or write permissions"}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=os.environ.get("PORT", "7860"))
    parser.add_argument("--check", action="store_true", help="check database access without collecting or writing")
    parser.add_argument("--collector", choices=("settrade", "hybrid"), default=os.environ.get("LIVE_MARKET_DATA_MODE", "settrade"))
    parser.add_argument("--apply", action="store_true", help="enable hybrid collector database writes")
    args = parser.parse_args()
    if args.collector == "hybrid" and not args.check and not args.apply:
        parser.error("hybrid collection requires --apply; use --check for read-only readiness")
    if not 1 <= args.port <= 65535:
        parser.error("port must be between 1 and 65535")
    missing = [name for name in ("SUPABASE_URL", "SUPABASE_SERVICE_ROLE_KEY") if not os.environ.get(name)]
    if missing:
        parser.exit(STOP_EXIT_CODE, "Missing required environment: " + ", ".join(missing) + "\n")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    try:
        calendar = load_calendar()
    except CalendarError:
        parser.exit(STOP_EXIT_CODE, "Reviewed SET calendar unavailable\n")
    storage = SupabaseStorage(os.environ["SUPABASE_URL"], os.environ["SUPABASE_SERVICE_ROLE_KEY"])
    if args.check:
        report = check_storage(storage, mode=args.collector)
        print(json.dumps(report, separators=(",", ":")))
        raise SystemExit(0 if report["ready"] else STOP_EXIT_CODE)
    status = CollectorStatus(mode=args.collector, poll_interval_seconds=(
        load_settings()["poll_seconds"] if args.collector == "hybrid" else 60))
    server = make_server(status, port=args.port)
    threading.Thread(target=run_worker, args=(status, storage), kwargs={"calendar": calendar, "mode": args.collector}, daemon=True).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
