"""Tiny HTTP server for cron fetches and the live health dashboard."""

from __future__ import annotations

from datetime import UTC, datetime, time
import hmac
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
from typing import Any, Callable
from urllib.parse import parse_qs, unquote, urlsplit
from zoneinfo import ZoneInfo

from .. import SESSIONS, SYMBOLS, TIMEZONE
from ..market_data.fetch_once import floor_candle
from .runtime import make_storage, missing_environment, run_predict
from ..market_data.supabase_storage import StorageError, SupabaseStorage
from ..prediction.trading_calendar import CalendarError, load_calendar


THAI_TIMEZONE = ZoneInfo(TIMEZONE)
STALE_AFTER_SECONDS = 180
TRADING_CALENDAR = load_calendar()
MARKET_DATA_SOURCE = "settrade_web"

DASHBOARD_PATH = Path(__file__).resolve().parents[3] / "public" / "index.html"
DASHBOARD_ASSET_ROOT = DASHBOARD_PATH.parent / "dashboard"


def utc_now() -> datetime:
    return datetime.now(UTC)


def _parse_time(value: str | None) -> datetime | None:
    if not value:
        return None
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return parsed if parsed.tzinfo else None


def market_is_open(now: datetime) -> bool:
    local = now.astimezone(THAI_TIMEZONE)
    try:
        trading_day = TRADING_CALENDAR.is_trading_day(local.date())
    except CalendarError:
        trading_day = False
    if not trading_day:
        return False
    return any(
        time.fromisoformat(start) <= local.time() < time.fromisoformat(end)
        for _, start, end in SESSIONS
    )


def market_session(now: datetime) -> str:
    local = now.astimezone(THAI_TIMEZONE)
    try:
        trading_day = TRADING_CALENDAR.is_trading_day(local.date())
    except CalendarError:
        trading_day = False
    if not trading_day:
        return "closed"
    for session, start, end in SESSIONS:
        if time.fromisoformat(start) <= local.time() < time.fromisoformat(end):
            return session
    return "closed"


def build_health(
    storage: SupabaseStorage, *, now: datetime | None = None, source: str = MARKET_DATA_SOURCE,
) -> dict[str, Any]:
    checked_at = now or utc_now()
    try:
        observations, candles_by_interval = storage.health_rows(source=source)
    except StorageError:
        return {
            "status": "error",
            "checked_at": checked_at.isoformat(),
            "symbols": {
                symbol: {
                    "status": "ERROR",
                    "last_observation_time": None,
                    "last_source_data_time": None,
                    "last_successful_received_time": None,
                    "last_complete_bar_end": None,
                    "latency_ms": None,
                    "data_delay_seconds": None,
                    "candle_ready": False,
                    "error": "Database unavailable",
                }
                for symbol in SYMBOLS
            },
            "database": "error",
            "source": source,
        }

    health: dict[str, dict[str, Any]] = {}
    for symbol in SYMBOLS:
        symbol_rows = sorted(
            (row for row in observations if row.get("symbol") == symbol),
            key=lambda row: row.get("request_time") or "",
            reverse=True,
        )
        success = next((row for row in symbol_rows if row.get("status") == "OK"), None)
        latest_error = next((row for row in symbol_rows if row.get("status") != "OK"), None)
        latest_candles = {
            interval: next(
                (row for row in candles_by_interval.get(interval, []) if row.get("symbol") == symbol),
                None,
            )
            for interval in ("5m", "10m", "30m")
        }
        candle = latest_candles["10m"]
        success_time = _parse_time(success.get("received_time")) if success else None
        source_time = _parse_time(success.get("source_data_time")) if success else None
        error_is_latest = bool(
            latest_error
            and (not success or (latest_error.get("request_time") or "") > (success.get("request_time") or ""))
        )
        if not success:
            status = "ERROR" if latest_error else "NO_DATA"
        elif error_is_latest:
            status = "ERROR"
        elif not market_is_open(checked_at):
            status = "MARKET_CLOSED"
        elif any(
            stamp is None or not 0 <= (checked_at - stamp.astimezone(UTC)).total_seconds() <= STALE_AFTER_SECONDS
            for stamp in (success_time, source_time)
        ):
            status = "STALE"
        else:
            status = "HEALTHY"

        observation_time = _parse_time(success.get("observation_time")) if success else None
        candle_end = _parse_time(candle.get("bar_end")) if candle else None
        candle_ready = bool(observation_time and candle_end and candle_end >= floor_candle(observation_time))
        health[symbol] = {
            "status": status,
            "source": source,
            "last_observation_time": success.get("observation_time") if success else None,
            "last_source_data_time": success.get("source_data_time") if success else None,
            "last_successful_received_time": success.get("received_time") if success else None,
            "last_complete_bar_end": candle.get("bar_end") if candle and candle.get("health", "healthy") == "healthy" else None,
            "last_candle_bar_end": candle.get("bar_end") if candle else None,
            "latency_ms": success.get("latency_ms") if success else None,
            "data_delay_seconds": success.get("data_delay_seconds") if success else None,
            "candle_ready": bool(candle_ready and candle.get("health", "healthy") == "healthy"),
            "error": latest_error.get("error_message") if latest_error else None,
            "candles": {
                interval: {
                    "last_complete_bar_end": row.get("bar_end") if row and row.get("health", "healthy") == "healthy" else None,
                    "last_candle_bar_end": row.get("bar_end") if row else None,
                    "available": bool(row),
                    "health": row.get("health", "healthy") if row else "invalid",
                    "expected_observations": row.get("expected_observations") if row else None,
                    "actual_observations": row.get("actual_observations") if row else None,
                    "missing_observations": row.get("missing_observations") if row else None,
                    "coverage_ratio": row.get("coverage_ratio") if row else None,
                    "quality_flags": row.get("quality_flags", []) if row else [],
                }
                for interval, row in latest_candles.items()
            },
        }

    statuses = {value["status"] for value in health.values()}
    overall = "error" if "ERROR" in statuses else "healthy" if statuses <= {"HEALTHY", "MARKET_CLOSED"} else "degraded"
    return {
        "status": overall,
        "checked_at": checked_at.isoformat(),
        "market_open": market_is_open(checked_at),
        "market_session": market_session(checked_at),
        "symbols": health,
        "database": "ok",
        "source": source,
    }


class Application:
    def __init__(
        self,
        storage: SupabaseStorage,
        fetch_action: Callable[[], dict[str, Any]] | None,
        fetch_secret: str,
        predict_action: Callable[[], dict[str, Any]] | None = None,
    ) -> None:
        if not fetch_secret:
            raise ValueError("FETCH_ENDPOINT_SECRET is missing")
        self.storage = storage
        self.fetch_action = fetch_action
        self.fetch_secret = fetch_secret
        self.predict_action = predict_action

    @staticmethod
    def _json(status: int, payload: dict[str, Any]) -> tuple[int, str, bytes]:
        return status, "application/json; charset=utf-8", json.dumps(payload, separators=(",", ":")).encode()

    def handle(self, method: str, path: str, headers: dict[str, str]) -> tuple[int, str, bytes]:
        parsed = urlsplit(path)
        route = parsed.path
        query = parse_qs(parsed.query)
        if method == "GET" and route == "/":
            try:
                dashboard = DASHBOARD_PATH.read_bytes()
            except OSError:
                return self._json(503, {"status": "error", "error": "Dashboard unavailable"})
            return 200, "text/html; charset=utf-8", dashboard
        if method == "GET" and route.startswith("/dashboard/"):
            relative_path = unquote(route.removeprefix("/dashboard/"))
            try:
                asset_path = (DASHBOARD_ASSET_ROOT / relative_path).resolve()
                asset_path.relative_to(DASHBOARD_ASSET_ROOT.resolve())
            except (OSError, ValueError):
                return self._json(404, {"status": "error", "error": "Not found"})
            asset_types = {".css": "text/css; charset=utf-8", ".js": "text/javascript; charset=utf-8"}
            content_type = asset_types.get(asset_path.suffix)
            if not content_type or not asset_path.is_file():
                return self._json(404, {"status": "error", "error": "Not found"})
            try:
                return 200, content_type, asset_path.read_bytes()
            except OSError:
                return self._json(404, {"status": "error", "error": "Not found"})
        if method == "GET" and route in {"/health", "/api/health"}:
            payload = build_health(self.storage, source=MARKET_DATA_SOURCE)
            return self._json(200 if payload.get("database") == "ok" else 503, payload)
        if method == "GET" and route == "/api/capabilities":
            from ..dashboard.catalog import dashboard_capabilities

            return self._json(200, dashboard_capabilities())
        if method == "GET" and route == "/api/us_market":
            from api.us_market import read_us_market

            status, payload = read_us_market(query)
            return self._json(status, payload)
        if method == "GET" and route == "/api/metrics":
            from api.metrics import read_metrics

            status, payload = read_metrics(self.storage, query)
            return self._json(status, payload)
        if method == "GET" and route == "/api/predictions":
            from api.predictions import read_predictions

            status, payload = read_predictions(self.storage, query)
            return self._json(status, payload)
        if method == "GET" and route == "/api/candles":
            symbol = query.get("symbol", [""])[0].upper()
            interval = query.get("interval", [""])[0]
            trade_date = query.get("date", [None])[0]
            source = query.get("source", ["set_web_daily" if interval == "1d" else MARKET_DATA_SOURCE])[0]
            try:
                limit = int(query.get("limit", ["120"])[0])
                if interval == "1d":
                    if source != "set_web_daily":
                        raise ValueError("unsupported daily source")
                    rows = self.storage.daily_market_rows(
                        symbol, query.get("from", [""])[0], query.get("to", [""])[0],
                        limit=limit, source=source,
                    )
                else:
                    if source != MARKET_DATA_SOURCE:
                        raise ValueError("unsupported intraday source")
                    rows = (
                        self.storage.candle_rows(symbol, interval, limit, trade_date, source=source)
                        if trade_date else
                        self.storage.candle_rows(symbol, interval, limit, source=source)
                    )
            except (KeyError, ValueError, TypeError):
                return self._json(400, {"status": "error", "error": "Invalid candle query"})
            except StorageError:
                return self._json(503, {"status": "error", "error": "Database unavailable"})
            return self._json(200, {"status": "ok", "symbol": symbol, "interval": interval,
                                   "source": source,
                                   "candles": rows if interval == "1d" else list(reversed(rows))})
        if method == "POST" and route == "/fetch":
            if self.fetch_action is None:
                return self._json(410, {
                    "status": "disabled",
                    "error": "Use the Settrade browser collector for market-data collection",
                })
            supplied = headers.get("x-fetch-secret", "")
            if not hmac.compare_digest(supplied, self.fetch_secret):
                return self._json(401, {"status": "error", "error": "Unauthorized"})
            try:
                result = self.fetch_action()
            except StorageError:
                return self._json(503, {"status": "error", "error": "Database unavailable"})
            except Exception:
                return self._json(500, {"status": "error", "error": "Internal server error"})
            return self._json(502 if result["status"] == "error" else 200, result)
        if method == "POST" and route == "/predict":
            supplied = headers.get("x-fetch-secret", "")
            if not hmac.compare_digest(supplied, self.fetch_secret):
                return self._json(401, {"status": "error", "error": "Unauthorized"})
            if self.predict_action is None:
                return self._json(503, {"status": "error", "error": "Prediction runner unavailable"})
            try:
                result = self.predict_action()
            except StorageError:
                return self._json(503, {"status": "error", "error": "Database unavailable"})
            except Exception:
                return self._json(500, {"status": "error", "error": "Internal server error"})
            return self._json(200 if result.get("status") in {"ok", "degraded"} else 503, result)
        if route == "/fetch":
            return self._json(405, {"status": "error", "error": "Method not allowed"})
        if route == "/predict":
            return self._json(405, {"status": "error", "error": "Method not allowed"})
        return self._json(404, {"status": "error", "error": "Not found"})


class Handler(BaseHTTPRequestHandler):
    app: Application

    def _handle(self) -> None:
        status, content_type, body = self.app.handle(
            self.command,
            self.path,
            {key.lower(): value for key, value in self.headers.items()},
        )
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    do_GET = _handle
    do_POST = _handle


def main() -> None:
    invalid = missing_environment()
    if invalid:
        raise SystemExit("Invalid environment: " + "; ".join(invalid))
    storage = make_storage()
    Handler.app = Application(
        storage,
        None,
        os.environ["FETCH_ENDPOINT_SECRET"],
        predict_action=run_predict,
    )
    port = int(os.environ.get("PORT", "7860"))
    if not 1 <= port <= 65535:
        raise SystemExit("PORT must be between 1 and 65535")
    server = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    print(f"live_fetcher listening on port {port}")
    server.serve_forever()


if __name__ == "__main__":
    main()
