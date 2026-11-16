"""Synthetic SET-shaped sessions for the Task 3 v5 data-quality and gate tests."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pandas as pd
import pyarrow as pa


BANGKOK = ZoneInfo("Asia/Bangkok")
SYMBOLS = ("KBANK", "ADVANC")


def minimal_config(start: date, end: date, **overrides: Any) -> dict[str, Any]:
    config = {
        "eligibility": {"required_prior_official_closes": 20},
        "periods": {"development_start": start.isoformat(), "development_end": end.isoformat()},
        "data_quality": {
            "max_origin_staleness_minutes": 15,
            "max_first_bar_lateness_minutes": 30,
            "max_internal_gap_minutes": 30,
            "min_bars_pre_cutoff": 30,
            "min_volume_reconciliation_ratio": 0.90,
            "volume_field_broken_below": 0.01,
        },
    }
    config["data_quality"].update(overrides)
    return config


def _bars(day: date, minutes: list[time], price: float, symbol: str) -> list[dict[str, Any]]:
    rows = []
    for minute in minutes:
        start = datetime.combine(day, minute, BANGKOK)
        rows.append({
            "timestamp": start,
            "bar_end": start + timedelta(minutes=1),
            "trade_date": day,
            "symbol": symbol,
            "open": price,
            "high": price,
            "low": price,
            "close": price,
            "volume": 1000.0,
            "tick_volume": 10.0,
            "session": "afternoon" if minute >= time(14, 0) else "morning",
            "is_complete": True,
            "is_set_trading_window": True,
        })
    return rows


def synthetic_session(
    symbol: str,
    days: list[date],
    *,
    closing_price: float = 100.0,
    forbidden_price: float | None = None,
    last_minute: time = time(15, 58),
    first_minute: time = time(10, 0),
) -> pa.Table:
    """A full grid of 1-minute bars per day, optionally with a poisoned post-cutoff bar."""
    grid = [time(10, 0)]
    clock = datetime.combine(date(2021, 1, 1), first_minute)
    while clock.time() < last_minute:
        clock += timedelta(minutes=1)
        grid.append(clock.time())
    rows: list[dict[str, Any]] = []
    for day in days:
        rows.extend(_bars(day, grid[:-1], closing_price - 1.0, symbol))
        rows.extend(_bars(day, [grid[-1]], closing_price, symbol))
        if forbidden_price is not None:
            rows.extend(_bars(day, [time(15, 59), time(16, 29)], forbidden_price, symbol))
    return pa.Table.from_pandas(pd.DataFrame(rows), preserve_index=False)


def daily_frame(days: list[date], close: float = 100.0) -> pd.DataFrame:
    rows = []
    for symbol in SYMBOLS:
        for day in days:
            rows.append({
                "trade_date": day, "symbol": symbol, "open": close, "high": close + 1,
                "low": close - 1, "close": close, "volume": len(days) * 1000.0 * 300,
            })
    return pd.DataFrame(rows)
