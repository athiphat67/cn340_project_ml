"""Unadjusted, source-isolated Yahoo minute bars; never official SET actuals."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, time, timedelta
import hashlib
import json
import math
from typing import Callable
from zoneinfo import ZoneInfo

from .. import SYMBOLS

SOURCE = "yahoo_chart_1m"
THAI = ZoneInfo("Asia/Bangkok")


def in_bar_window(stamp: datetime) -> bool:
    clock = stamp.astimezone(THAI).time().replace(tzinfo=None)
    return time(9, 55) <= clock < time(12, 30) or time(13, 55) <= clock < time(16, 40)


def normalize_bars(frame, symbol: str, *, received_at: datetime) -> tuple[list[dict], int]:
    """Reject ambiguous/invalid bars; completeness means an elapsed provider interval only."""
    import pandas as pd

    if symbol not in SYMBOLS or received_at.tzinfo is None:
        raise ValueError("invalid symbol or receipt timezone")
    if frame.empty:
        return [], 0
    if not isinstance(frame.index, pd.DatetimeIndex) or frame.index.tz is None:
        raise ValueError("Yahoo bars require timezone-aware timestamps")
    required = ["Open", "High", "Low", "Close", "Volume"]
    if not set(required) <= set(frame.columns):
        raise ValueError("Yahoo bars are missing OHLCV columns")
    duplicates = frame.index.duplicated(keep=False)
    rows, invalid = [], 0
    for duplicate, (stamp, values) in zip(duplicates, frame.iterrows()):
        local = stamp.to_pydatetime().astimezone(THAI)
        end = local + timedelta(minutes=1)
        if duplicate or local.second or local.microsecond:
            invalid += 1
            continue
        if (local.date() != received_at.astimezone(THAI).date()
                or not in_bar_window(local) or end > received_at):
            continue
        try:
            numbers = [float(values[name]) for name in required]
        except (TypeError, ValueError, OverflowError):
            invalid += 1
            continue
        o, h, low, close, volume = numbers
        if (not all(math.isfinite(value) for value in numbers) or min(o, h, low, close) <= 0
                or volume < 0 or h < max(o, low, close) or low > min(o, h, close)):
            invalid += 1
            continue
        payload = [SOURCE, symbol, local.isoformat(), *numbers]
        digest = hashlib.sha256(json.dumps(payload, separators=(",", ":")).encode()).hexdigest()
        rows.append({
            "source": SOURCE, "symbol": symbol, "source_symbol": symbol + ".BK",
            "timestamp": local.isoformat(), "bar_end": end.isoformat(),
            "trade_date": local.date().isoformat(),
            "open": o, "high": h, "low": low, "close": close, "volume": volume,
            "received_at": received_at.astimezone(UTC).isoformat(), "content_hash": digest,
            "data_kind": "provider_1m_bar", "quality": "degraded", "is_complete": True,
        })
    return sorted(rows, key=lambda row: row["timestamp"]), invalid


def _history(ticker: str, **kwargs):
    import yfinance as yf

    return yf.Ticker(ticker).history(**kwargs)


class YahooSource:
    source_id = SOURCE

    def __init__(self, *, history: Callable = _history, timeout: float = 10,
                 clock: Callable = lambda: datetime.now(UTC)):
        self.history, self.timeout, self.clock = history, timeout, clock

    def fetch(self, symbols: tuple[str, ...]) -> dict:
        if not symbols or len(set(symbols)) != len(symbols) or any(s not in SYMBOLS for s in symbols):
            raise ValueError("unsupported Yahoo symbol selection")

        def one(symbol):
            try:
                # Yahoo can return an empty 1d range during an active SET session.
                # normalize_bars still admits only today's elapsed intervals.
                frame = self.history(symbol + ".BK", period="5d", interval="1m", auto_adjust=False,
                                     back_adjust=False, repair=False, prepost=False,
                                     keepna=True, timeout=self.timeout)
                rows, invalid = normalize_bars(frame, symbol, received_at=self.clock())
                return symbol, rows, None if rows else "unavailable", invalid
            except Exception as error:
                category = "rate_limit" if "ratelimit" in type(error).__name__.lower() else "provider_error"
                # Provider exception text may contain request details. Expose category only.
                return symbol, [], category, 0

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(one, symbols))
        return {"bars": {s: rows for s, rows, _, _ in results},
                "errors": {s: error for s, _, error, _ in results if error},
                "invalid_rows": {s: invalid for s, _, _, invalid in results}}
