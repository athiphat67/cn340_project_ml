"""Vercel GET /api/candles endpoint."""

from __future__ import annotations

from collections import defaultdict
from http.server import BaseHTTPRequestHandler
from datetime import UTC, date, datetime, timedelta
from urllib.parse import parse_qs, urlsplit
import os

from src.live_fetcher.operations.runtime import make_storage
from src.live_fetcher.market_data.supabase_storage import StorageError
from src.live_fetcher import SYMBOLS
from src.live_fetcher.market_data.feed_policy import THAI, hybrid_enabled
from src.live_fetcher.market_data.market_feed import read_series

from api._http import send_json


def read_candles(storage, query: dict[str, list[str]], *, now=None, local_pi=False) -> tuple[int, dict[str, object]]:
    symbol = query.get("symbol", [""])[0].upper()
    interval = query.get("interval", [""])[0]
    trade_date = query.get("date", [None])[0]
    source = query.get("source", ["set_web_daily" if interval == "1d" else "auto"])[0]
    kind = None
    chronological = False
    try:
        request_now = now or datetime.now(UTC)
        limit = max(1, min(int(query.get("limit", ["120"])[0]), 500))
        if local_pi or os.environ.get("CN340_LOCAL_WORKBENCH") == "1":
            rows = _read_local_pi(storage, symbol, interval, trade_date, query, limit, request_now)
            origin, data_kind = _local_origin(rows, interval)
            return 200, {"status":"ok", "symbol":symbol, "interval":interval,
                "source":origin, "data_kind":data_kind, "candles":rows}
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


def _read_local_pi(storage, symbol, interval, trade_date, query, limit, now):
    if symbol not in SYMBOLS or interval not in {"1m", "5m", "10m", "15m", "30m", "1d"}:
        raise ValueError("unsupported local Pi candle query")
    start = query.get("from", [trade_date or now.astimezone(THAI).date().isoformat()])[0]
    end = query.get("to", [trade_date or now.astimezone(THAI).date().isoformat()])[0]
    start_day, end_day = date.fromisoformat(start), date.fromisoformat(end)
    if start_day > end_day or (end_day-start_day).days > 120:
        raise ValueError("invalid local Pi date range")
    if interval == "1d":
        source_rows = storage.pi_mt5_bars((symbol,), start, end, intervals=("1d",), include_imputed=False)
        canonical_daily = {}
        for row in source_rows:
            if not start <= row["trade_date"] <= end:
                continue
            prior=canonical_daily.get(row["trade_date"])
            if prior is None or (row.get("received_at", ""), row.get("recorded_at", "")) > (prior.get("received_at", ""), prior.get("recorded_at", "")):
                canonical_daily[row["trade_date"]]=row
        return [{**row, "timestamp":row["timestamp"], "source":"pi_securities_mt5", "health":"degraded",
                 "data_kind":"pi_mt5_daily_bar", "quality_flags":["PI_MT5"]}
                for _,row in sorted(canonical_daily.items())[-limit:]]
    source_rows = storage.pi_mt5_bars((symbol,), start, end, intervals=("1m",), include_imputed=False)
    canonical = {}
    for row in source_rows:
        if not row.get("is_complete"):
            continue
        key = row["timestamp"]
        old = canonical.get(key)
        if old is None or (row.get("received_at", ""), row.get("recorded_at", "")) > (old.get("received_at", ""), old.get("recorded_at", "")):
            canonical[key] = row
    rows = _merge_with_provider_bars(storage, symbol, start_day, end_day, canonical.values(), now)
    if interval == "1m":
        return rows[-limit:]
    minutes = int(interval[:-1]); buckets = defaultdict(list)
    for row in rows:
        stamp = datetime.fromisoformat(row["timestamp"].replace("Z", "+00:00")).astimezone(THAI)
        start_at = stamp.replace(minute=stamp.minute // minutes * minutes, second=0, microsecond=0)
        buckets[start_at].append(row)
    result=[]
    for bucket, values in sorted(buckets.items()):
        values.sort(key=lambda row:row["timestamp"])
        origins = {row["source"] for row in values}
        flags = sorted({flag for row in values for flag in row["quality_flags"]})
        expected_end=bucket+timedelta(minutes=minutes)
        if expected_end > now.astimezone(THAI) or len(values) != minutes:
            continue
        result.append({"symbol":symbol,"source":origins.pop() if len(origins) == 1 else "mixed_1m","interval":interval,
            "timestamp":bucket.isoformat(),"bar_end":expected_end.isoformat(),"trade_date":bucket.date().isoformat(),
            "open":values[0]["open"],"high":max(float(row["high"]) for row in values),
            "low":min(float(row["low"]) for row in values),"close":values[-1]["close"],
            "volume":sum(float(row["volume"]) for row in values),"health":values[0]["health"],
            "expected_observations":minutes,"actual_observations":len(values),
            "missing_observations":0,"quality_flags":flags,
            "is_complete":True,"received_at":max((r.get("received_at","") for r in values),default=None)})
    return result[-limit:]


_PROVIDER_FLAGS = {"yahoo_chart_1m": ["YAHOO_UNVERIFIED"], "settrade_open_api_1m": ["SETTRADE_OPEN_API"],
                   "set_web_chart_1m": ["SET_WEB_CHART"]}


def _merge_with_provider_bars(storage, symbol, start_day, end_day, mt5_rows, now):
    """1m rows per trade date: MT5 first, else Yahoo, then the Settrade/SET web tail (source_merge rule)."""
    from src.live_fetcher.market_data.source_merge import merge_by_trade_date, MT5_SOURCE
    mt5_rows = list(mt5_rows)
    mt5 = [{"symbol": symbol, "trade_date": row["trade_date"], "event_start": row["timestamp"],
            "received_at": row["received_at"], "ingested_at": row["recorded_at"],
            "revision_id": f'{row["timestamp"]}:{row["received_at"]}',
            "session": row.get("session") or "morning",  # unlabelled stored rows count as regular
            "source": MT5_SOURCE, "_row": row} for row in mt5_rows]
    provider = {"yahoo_chart_1m": [], "settrade_open_api_1m": [], "set_web_chart_1m": []}
    if hasattr(storage, "read_bars"):
        window = (datetime.combine(start_day, datetime.min.time(), THAI),
                  datetime.combine(end_day + timedelta(days=1), datetime.min.time(), THAI))
        for name in provider:
            provider[name] = storage.read_bars((symbol,), "1m", window, now, source=name).records
    merged = merge_by_trade_date(mt5, provider["yahoo_chart_1m"], provider["settrade_open_api_1m"],
                                  provider["set_web_chart_1m"])
    rows = []
    for record in merged:
        if record["source"] == MT5_SOURCE:
            rows.append({**record["_row"], "source": MT5_SOURCE, "health": "degraded", "quality_flags": ["PI_MT5"]})
        elif record.get("complete", True):
            rows.append({"symbol": symbol, "source": record["source"], "interval": "1m",
                "timestamp": record["event_start"], "bar_end": record["event_end"],
                "trade_date": record["trade_date"], **record["fields"],
                "health": record.get("quality") or "unknown",
                "quality_flags": _PROVIDER_FLAGS.get(record["source"], []),
                "is_complete": True, "received_at": record["received_at"], "recorded_at": record["ingested_at"]})
    return sorted(rows, key=lambda row: row["timestamp"])


def _local_origin(rows, interval):
    """Honest top-level source and data_kind for local candle rows."""
    origins = {row["source"] for row in rows}
    if not origins or origins == {"pi_securities_mt5"}:
        return "pi_securities_mt5", "pi_mt5_bar" if interval == "1m" else "pi_mt5_aggregate"
    if interval == "1d" or len(origins) == 1:
        origin = next(iter(origins))
        return origin, "provider_1m_bar" if interval == "1m" else "provider_aggregate"
    return "yahoo_with_mt5_history", "merged_1m_bar" if interval == "1m" else "merged_aggregate"


class handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        try:
            storage = make_storage()
        except StorageError:
            send_json(self, 503, {"status": "error", "error": "Database unavailable"})
            return
        status, payload = read_candles(storage, parse_qs(urlsplit(self.path).query))
        send_json(self, status, payload)
