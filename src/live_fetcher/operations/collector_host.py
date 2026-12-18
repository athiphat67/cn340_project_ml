"""HTTP liveness and read-only worker status for a persistent collector host."""

from __future__ import annotations

import argparse
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import logging
import os
import threading
from time import sleep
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
            "last_success_at": None, "next_start": None, "next_retry_at": None,
            "restart_count": 0, "last_failure_type": None, "last_failure_at": None,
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
                self._values["attempt_log_status"] = event.get("attempt_log_status", "unknown")
                if event.get("symbols_ok", 0) > 0:
                    self._values["last_success_at"] = now
                self._values["browser_circuit_open"] = event.get("browser_circuit_open", False)
                self._values["provider_cooldown_until"] = event.get("provider_cooldown_until")
                self._values["symbols"] = {
                    symbol: {key: item.get(key) for key in ("status", "source", "mode", "fallback_active", "invalid_rows", "primary_error")}
                    for symbol, item in event.get("symbols", {}).items()
                    if symbol in {"ADVANC", "KBANK", "BBL", "KTB", "SCB", "TRUE", "TTB"} and isinstance(item, dict)
                }

    def finish(self, state: str, *, failure: Exception | None = None) -> None:
        with self._lock:
            self._values.update(state=state, stopped_at=datetime.now(UTC).isoformat(),
                                next_start=None, next_retry_at=None)
            if failure is not None:
                self._values.update(last_failure_type=type(failure).__name__,
                                    last_failure_at=datetime.now(UTC).isoformat())

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return dict(self._values)


def run_worker(status: CollectorStatus, storage: SupabaseStorage, *, calendar, run: Callable | None = None,
               mode: str = "settrade", retry_sleep: Callable[[float], None] = sleep,
               max_retry_delay_seconds: int = 300, max_retries: int = 5) -> None:
    if not isinstance(max_retries, int) or max_retries < 0:
        raise ValueError("max_retries must be a nonnegative integer")
    default_hybrid = run is None and mode == "hybrid"
    if run is None:
        if default_hybrid:
            from .collect_market import run_continuous as run
        else:
            run = run_continuous

    hybrid_router = None
    retry_count = 0
    while True:
        if retry_count:
            with status._lock:
                status._values.update(state="starting", next_retry_at=None)
        try:
            run_kwargs = {}
            if default_hybrid:
                if hybrid_router is None:
                    from .collect_market import build_router
                    hybrid_router = build_router()
                run_kwargs["router"] = hybrid_router
            result = run(storage, calendar=calendar, on_event=status.observe, **run_kwargs)
            status.finish(result["status"])
            return
        except CalendarError as error:
            status.finish("calendar_unavailable", failure=error)
            return
        except Exception as error:
            if retry_count >= max_retries:
                logging.getLogger(__name__).error(
                    "Collector retries exhausted (%s) after %s retries",
                    type(error).__name__, retry_count,
                )
                status.finish("retry_exhausted", failure=error)
                return
            # Only unexpected runtime failures reach this path. Normal provider
            # cooldowns and explicit source stops remain owned by the collector.
            retry_count += 1
            delay = min(5 * (2 ** min(retry_count - 1, 6)), max_retry_delay_seconds)
            logging.getLogger(__name__).error(
                "Collector run failed (%s); retrying in %s seconds (attempt %s)",
                type(error).__name__, delay, retry_count,
            )
            with status._lock:
                status._values.update(state="recovering", restart_count=retry_count,
                                      last_failure_type=type(error).__name__,
                                      last_failure_at=datetime.now(UTC).isoformat(),
                                      next_retry_at=(datetime.now(UTC) + timedelta(seconds=delay)).isoformat())
            retry_sleep(delay)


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
                payload = {"status": "running", "process_status": "running",
                           "collector_state": state["state"],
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
        tables.extend(("market_bars_1m_latest", "market_collection_attempts"))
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
