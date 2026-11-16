"""Guards for the revision 5.2 scale-free feature set.

The point of the revision is that no feature carries a price level, and that a
volatility feature stops encoding how many bars a session had. Both are easy to
undo by accident, so both are pinned here.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import pytest

from src.task3.versions5.pipeline.features_v52 import (
    FEATURE_NAMES_V52,
    build_f0_v52_dataset,
)
from tests.task3_v5_fixtures import daily_frame, synthetic_session

BANGKOK = ZoneInfo("Asia/Bangkok")
CUTOFF = time(15, 59)
DAYS = [date(2021, 1, 4), date(2021, 1, 5), date(2021, 1, 6)]


def _dataset(**kwargs):
    table = synthetic_session("KBANK", DAYS, **kwargs)
    return build_f0_v52_dataset(table.to_pandas(), daily_frame(DAYS), symbol="KBANK",
                                cutoff=CUTOFF)


def test_no_feature_carries_a_price_level():
    assert "cutoff_price" not in FEATURE_NAMES_V52
    assert "previous_official_close" not in FEATURE_NAMES_V52


def test_cutoff_price_is_kept_as_an_anchor_but_is_not_a_feature():
    frame = _dataset()
    assert "cutoff_price" in frame.columns
    assert set(FEATURE_NAMES_V52).isdisjoint({"cutoff_price"})


def test_overnight_gap_is_the_cutoff_price_against_the_previous_close():
    """The fixture closes every day at 100 and reaches the cutoff at 100, so the gap is 0."""
    frame = _dataset()
    values = frame["overnight_gap"].to_numpy(dtype=float)
    assert np.isnan(values[0]), "the first day has no previous close"
    assert np.allclose(values[1:], 0.0)

    raised = build_f0_v52_dataset(
        synthetic_session("KBANK", DAYS, closing_price=110.0).to_pandas(),
        daily_frame(DAYS, close=100.0), symbol="KBANK", cutoff=CUTOFF,
    )
    assert np.allclose(raised["overnight_gap"].to_numpy(dtype=float)[1:], 0.10)


def _wiggling_session(bars: int, *, seed: int = 7):
    """One day of bars whose per-minute moves are i.i.d., so only the count differs."""
    generator = np.random.default_rng(seed)
    steps = generator.normal(0.0, 0.002, size=bars)
    prices = 100.0 * np.exp(np.cumsum(steps))
    start = datetime.combine(DAYS[0], time(10, 0), BANGKOK)
    rows = [
        {
            "timestamp": start + timedelta(minutes=index),
            "bar_end": start + timedelta(minutes=index + 1),
            "trade_date": DAYS[0], "symbol": "KBANK",
            "open": price, "high": price, "low": price, "close": price,
            "volume": 1000.0, "tick_volume": 10.0, "spread": 50.0,
            "is_complete": True, "is_set_trading_window": True,
        }
        for index, price in enumerate(prices)
    ]
    return pd.DataFrame(rows)


def test_realized_volatility_no_longer_grows_with_session_length():
    """At the same per-minute volatility, a longer session must not read as more volatile.

    The old `F0_V5_MINIMAL` form summed squared returns without dividing, so it grew
    with the bar count across the 120-to-279 range real sessions span.
    """
    daily = daily_frame(DAYS)
    values, old_form = [], []
    for bars in (120, 279):
        frame = _wiggling_session(bars)
        built = build_f0_v52_dataset(frame, daily, symbol="KBANK", cutoff=CUTOFF)
        values.append(float(built["realized_volatility_per_bar"].iloc[0]))
        returns = np.diff(np.log(frame["close"].to_numpy(dtype=float)))
        old_form.append(float(np.sqrt(np.square(returns).sum())))
    assert values[1] == pytest.approx(values[0], rel=0.25)
    assert old_form[1] > old_form[0] * 1.3, "the old form should be the one that drifts"


def test_the_same_day_official_close_never_reaches_a_feature():
    normal = _dataset()
    poisoned = _dataset()
    poisoned_daily = daily_frame(DAYS, close=999.0)
    moved = build_f0_v52_dataset(synthetic_session("KBANK", DAYS).to_pandas(),
                                 poisoned_daily, symbol="KBANK", cutoff=CUTOFF)
    intraday_only = ["open_to_cutoff_return", "intraday_range", "realized_volatility_per_bar"]
    assert np.allclose(normal[intraday_only].to_numpy(dtype=float),
                       moved[intraday_only].to_numpy(dtype=float), equal_nan=True)
    assert poisoned is not None
