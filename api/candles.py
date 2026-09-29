"""Vercel GET /api/candles endpoint."""

from __future__ import annotations

from http.server import BaseHTTPRequestHandler
from urllib.parse import parse_qs, urlsplit

from src.live_fetcher.operations.runtime import make_storage
from src.live_fetcher.market_data.supabase_storage import StorageError

from api._http import send_json


class handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        query = parse_qs(urlsplit(self.path).query)
        symbol = query.get("symbol", [""])[0].upper()
        interval = query.get("interval", [""])[0]
        trade_date = query.get("date", [None])[0]
        try:
            limit = int(query.get("limit", ["120"])[0])
            rows = make_storage().candle_rows(symbol, interval, limit, trade_date)
        except (KeyError, ValueError, TypeError):
            send_json(self, 400, {"status": "error", "error": "Invalid candle query"})
            return
        except StorageError:
            send_json(self, 503, {"status": "error", "error": "Database unavailable"})
            return
        send_json(
            self,
            200,
            {"status": "ok", "symbol": symbol, "interval": interval, "candles": list(reversed(rows))},
        )
