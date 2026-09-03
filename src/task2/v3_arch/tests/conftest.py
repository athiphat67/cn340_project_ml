"""Shared fixtures for the v3 architecture test suite."""

from __future__ import annotations

import sys
from datetime import time
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

SRC_DIR = Path(__file__).resolve().parents[3]  # src/task2
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

try:
    import torch

    torch.set_num_threads(1)
except ImportError:
    torch = None

from v3_arch import session as v3_session


def _bar_time(h: int, m: int) -> time:
    return time(hour=h, minute=m)


def make_10m_fixture(
    symbol: str = "KBANK",
    dates: list[str] | None = None,
    seed: int = 11,
    include_closing: bool = True,
    drop_lunch: bool = True,
) -> pd.DataFrame:
    """Build 10m bars mirroring the real extension masters (odd minutes + 16:30 closing).

    Morning bars 09:50..12:30 step 10, afternoon bars 14:20..16:30 step 10, plus
    one 16:30 closing-auction bar whose close defines the SET daily close. Prices
    follow a random walk; volumes are lognormal. ``trade_date`` is a Python date.
    """
    date_strs = dates or ["2024-03-04", "2024-03-05"]
    rng = np.random.default_rng(seed)
    price = 100.0
    rows: list[dict] = []

    morning_start, morning_end = 9 * 60 + 50, 12 * 60 + 30
    afternoon_start, afternoon_end = 14 * 60 + 20, 16 * 60 + 20

    for date_str in date_strs:
        day_t = pd.Timestamp(date_str)
        stamp_minutes: list[int] = []
        minute = morning_start
        while minute <= morning_end:
            stamp_minutes.append(minute)
            minute += 10
        minute = afternoon_start
        while minute <= afternoon_end:
            stamp_minutes.append(minute)
            minute += 10
        if include_closing:
            stamp_minutes.append(16 * 60 + 30)

        for minutes in stamp_minutes:
            if drop_lunch and 12 * 60 + 30 <= minutes < 14 * 60:
                continue
            ret = rng.normal(0.0, 0.0012)
            open_ = price
            close = price * np.exp(ret)
            high = max(open_, close) * 1.0004
            low = min(open_, close) * 0.9996
            stamp = day_t.replace(minute=0) + pd.Timedelta(minutes=int(minutes))
            session_label = (
                "closing_label" if minutes == 16 * 60 + 30 else ("morning" if minutes < 12 * 60 + 30 else "afternoon")
            )
            rows.append(
                {
                    "timestamp": stamp.tz_localize("Asia/Bangkok"),
                    "trade_date": day_t.date(),
                    "symbol": symbol,
                    "open": round(open_, 4),
                    "high": round(high, 4),
                    "low": round(low, 4),
                    "close": round(close, 4),
                    "volume": int(rng.lognormal(12.0, 0.4)),
                    "session": session_label,
                }
            )
            price = close
    return pd.DataFrame(rows)


def make_30m_fixture(
    symbol: str = "KBANK",
    dates: list[str] | None = None,
    seed: int = 13,
) -> pd.DataFrame:
    """Canonical 30m grid fixture: 11 bars/day ending with the 16:00 label bar."""
    date_strs = dates or ["2024-03-04", "2024-03-05"]
    rng = np.random.default_rng(seed)
    price = 100.0
    rows: list[dict] = []
    for date_str in date_strs:
        day_t = pd.Timestamp(date_str)
        prev_day_close = None
        for bt in v3_session.BAR_TIMES:
            ret = rng.normal(0.0, 0.0020)
            open_ = price
            close = price * np.exp(ret)
            high = max(open_, close) * 1.0006
            low = min(open_, close) * 0.9994
            stamp = day_t.replace(hour=bt.hour, minute=bt.minute)
            session_label = "morning" if bt in v3_session.MORNING_BAR_TIMES else "afternoon"
            rows.append(
                {
                    "timestamp": stamp.tz_localize("Asia/Bangkok"),
                    "trade_date": day_t.date(),
                    "symbol": symbol,
                    "bar_time": bt,
                    "session": session_label,
                    "open": round(open_, 4),
                    "high": round(high, 4),
                    "low": round(low, 4),
                    "close": round(close, 4),
                    "volume": int(rng.lognormal(13.0, 0.4)),
                }
            )
            price = close
            prev_day_close = close
        # store day close for potential cross-day target in the fixture itself
        if prev_day_close is not None:
            rows[-1]["_day_close"] = prev_day_close
    return pd.DataFrame(rows)


@pytest.fixture(scope="session")
def advaned_10m_fixture() -> pd.DataFrame:
    return make_10m_fixture("ADVANC", seed=3)


@pytest.fixture()
def empty_df() -> pd.DataFrame:
    return pd.DataFrame({"timestamp": pd.Series([], dtype="datetime64[ns, Asia/Bangkok]")})