"""Vercel GET /api/candles endpoint."""

from __future__ import annotations

from http.server import BaseHTTPRequestHandler
from urllib.parse import parse_qs, urlsplit

from src.live_fetcher.operations.runtime import make_storage
from src.live_fetcher.market_data.supabase_storage import StorageError

from api._http import send_json


def read_candles(storage, query: dict[str, list[str]]) -> tuple[int, dict[str, object]]:
    symbol = query.get("symbol", [""])[0].upper()
    interval = query.get("interval", [""])[0]
    trade_date = query.get("date", [None])[0]
    source = query.get("source", ["set_web_daily" if interval == "1d" else "settrade_web"])[0]
    try:
        limit = int(query.get("limit", ["120"])[0])
        if interval == "1d":
            if source != "set_web_daily":
                raise ValueError("unsupported daily source")
            rows = storage.daily_market_rows(
                symbol, query.get("from", [""])[0], query.get("to", [""])[0],
                limit=limit, source=source,
            )
        else:
            if source != "settrade_web":
                raise ValueError("unsupported intraday source")
            rows = storage.candle_rows(symbol, interval, limit, trade_date, source=source)
    except (KeyError, ValueError, TypeError):
        return 400, {"status": "error", "error": "Invalid candle query"}
    except StorageError:
        return 503, {"status": "error", "error": "Database unavailable"}
    return 200, {
        "status": "ok", "symbol": symbol, "interval": interval, "source": source,
        "candles": rows if interval == "1d" else list(reversed(rows)),
    }


class handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        try:
            storage = make_storage()
        except StorageError:
            send_json(self, 503, {"status": "error", "error": "Database unavailable"})
            return
        status, payload = read_candles(storage, parse_qs(urlsplit(self.path).query))
        send_json(self, status, payload)
