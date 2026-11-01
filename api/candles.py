"""Vercel GET /api/candles endpoint."""

from __future__ import annotations

from http.server import BaseHTTPRequestHandler
from datetime import UTC, date, datetime
from urllib.parse import parse_qs, urlsplit

from src.live_fetcher.operations.runtime import make_storage
from src.live_fetcher.market_data.supabase_storage import StorageError
from src.live_fetcher import SYMBOLS
from src.live_fetcher.market_data.feed_policy import THAI, hybrid_enabled
from src.live_fetcher.market_data.market_feed import read_series

from api._http import send_json


def read_candles(storage, query: dict[str, list[str]], *, now=None) -> tuple[int, dict[str, object]]:
    symbol = query.get("symbol", [""])[0].upper()
    interval = query.get("interval", [""])[0]
    trade_date = query.get("date", [None])[0]
    source = query.get("source", ["set_web_daily" if interval == "1d" else "auto"])[0]
    kind = None
    chronological = False
    try:
        request_now = now or datetime.now(UTC)
        limit = max(1, min(int(query.get("limit", ["120"])[0]), 500))
        if interval == "1d":
            if source != "set_web_daily":
                raise ValueError("unsupported daily source")
            rows = storage.daily_market_rows(
                symbol, query.get("from", [""])[0], query.get("to", [""])[0],
                limit=limit, source=source,
            )
        else:
            if symbol not in SYMBOLS or interval not in {"1m", "5m", "10m", "15m", "30m"}:
                raise ValueError("unsupported intraday query")
            if trade_date:
                date.fromisoformat(trade_date)
            historical = bool(trade_date and trade_date < request_now.astimezone(THAI).date().isoformat())
            if source == "auto" and not hybrid_enabled() and interval != "15m" and not historical:
                source = "settrade_web"
            if source not in {"auto", "yahoo_chart_1m", "settrade_web"}:
                raise ValueError("unsupported intraday source")
            if source in {"auto", "yahoo_chart_1m"} or (interval == "15m" and source == "settrade_web"):
                source, rows, kind = read_series(storage, symbol, interval, day=trade_date,
                                                 limit=limit, now=request_now, source=source)
                if interval == "1m" and kind == "provider_1m_bar":
                    rows = [{**row, "health": row.get("quality", "unknown"),
                             "quality_flags": ["YAHOO_UNVERIFIED"]} for row in rows]
                chronological = True
            else:
                rows = storage.candle_rows(symbol, interval, limit, trade_date, source=source)
    except (KeyError, ValueError, TypeError):
        return 400, {"status": "error", "error": "Invalid candle query"}
    except StorageError:
        return 503, {"status": "error", "error": "Database unavailable"}
    return 200, {
        "status": "ok", "symbol": symbol, "interval": interval, "source": source,
        "data_kind": kind or ("quote_snapshot" if interval == "1m" else "polling_aggregate" if interval != "1d" else "daily_ohlc"),
        "candles": rows if interval == "1d" or chronological else list(reversed(rows)),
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
