from __future__ import annotations

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import pytest

from src.task3.versions5.pipeline.features_m3 import (
    ALL_M3_FEATURES,
    FAMILY_FEATURES,
    build_m3_feature_families,
)


BANGKOK = ZoneInfo("Asia/Bangkok")
CUTOFF = time(15, 59)
DAYS = [date(2021, 1, 1) + timedelta(days=index) for index in range(25)]


def _intraday(*, post_cutoff_price: float | None = None) -> pd.DataFrame:
    rows = []
    schedule = [
        (time(10, 0), "morning", 100.0),
        (time(10, 29), "morning", 101.0),
        (time(12, 29), "morning", 102.0),
        (time(14, 0), "afternoon", 101.0),
        (time(15, 28), "afternoon", 102.0),
        (time(15, 58), "afternoon", 103.0),
    ]
    for day_index, day in enumerate(DAYS):
        scale = 1.0 + day_index / 1000.0
        for stamp_time, session, base_price in schedule:
            stamp = datetime.combine(day, stamp_time, BANGKOK)
            price = base_price * scale
            rows.append(
                {
                    "timestamp": stamp,
                    "bar_end": stamp + timedelta(minutes=1),
                    "trade_date": day,
                    "symbol": "KBANK",
                    "open": price,
                    "high": price + 0.1,
                    "low": price - 0.1,
                    "close": price,
                    "volume": 1000.0,
                    "tick_volume": 10.0,
                    "session": session,
                    "is_complete": True,
                    "is_set_trading_window": True,
                }
            )
        if post_cutoff_price is not None:
            stamp = datetime.combine(day, time(15, 59), BANGKOK)
            rows.append(
                {
                    "timestamp": stamp,
                    "bar_end": stamp + timedelta(minutes=1),
                    "trade_date": day,
                    "symbol": "KBANK",
                    "open": post_cutoff_price,
                    "high": post_cutoff_price,
                    "low": post_cutoff_price,
                    "close": post_cutoff_price,
                    "volume": 1_000_000.0,
                    "tick_volume": 1_000_000.0,
                    "session": "afternoon",
                    "is_complete": True,
                    "is_set_trading_window": True,
                }
            )
    return pd.DataFrame(rows)


def _daily() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "trade_date": DAYS,
            "symbol": "KBANK",
            "close": [100.0 + index * 0.25 + (index % 3) * 0.1 for index in range(len(DAYS))],
        }
    )


def _build(intraday=None, daily=None):
    return build_m3_feature_families(
        _intraday() if intraday is None else intraday,
        _daily() if daily is None else daily,
        symbol="KBANK",
        cutoff=CUTOFF,
        dates=DAYS,
    )


def test_approved_feature_set_contains_exactly_ten_unique_features():
    assert [len(FAMILY_FEATURES[name]) for name in FAMILY_FEATURES] == [4, 3, 3]
    assert len(ALL_M3_FEATURES) == len(set(ALL_M3_FEATURES)) == 10


def test_momentum_features_use_elapsed_opening_window_and_cutoff_range():
    result = _build()["F1_MOMENTUM_REVERSAL"]
    scale = 1.0 + 20 * 0.001
    assert result.loc[20, "opening30_return"] == pytest.approx(0.01)
    assert result.loc[20, "last30m_return"] == pytest.approx(103.0 / 102.0 - 1.0)
    assert result.loc[20, "cutoff_position_in_session_range"] == pytest.approx(
        (103.0 * scale - (100.0 * scale - 0.1))
        / ((103.0 * scale + 0.1) - (100.0 * scale - 0.1))
    )
    assert 0.0 <= result.loc[20, "close_position_20d"] <= 1.0


def test_realized_variation_never_forms_a_return_across_lunch():
    result = _build()["F2_VOLATILITY_STRUCTURE"]
    prices = np.array([100.0, 101.0, 102.0, 101.0, 102.0, 103.0])
    expected_variation = (
        np.square(np.diff(np.log(prices[:3]))).sum()
        + np.square(np.diff(np.log(prices[3:]))).sum()
    )
    session_move = prices[-1] / prices[0] - 1.0
    assert result.loc[20, "session_move_z"] == pytest.approx(
        session_move / np.sqrt(expected_variation)
    )


def test_daily_history_is_strictly_prior_and_has_exact_warmup_boundary():
    result = _build()
    assert result["F1_MOMENTUM_REVERSAL"]["close_position_20d"].iloc[:20].isna().all()
    assert np.isfinite(result["F1_MOMENTUM_REVERSAL"]["close_position_20d"].iloc[20])
    assert result["F2_VOLATILITY_STRUCTURE"]["rv_ratio_20d"].iloc[:20].isna().all()
    assert np.isfinite(result["F2_VOLATILITY_STRUCTURE"]["rv_ratio_20d"].iloc[20])

    reference = _build()
    poisoned_daily = _daily()
    poisoned_daily.loc[poisoned_daily.trade_date == DAYS[20], "close"] = 9999.0
    poisoned = _build(daily=poisoned_daily)
    for family in FAMILY_FEATURES:
        np.testing.assert_array_equal(
            reference[family].iloc[20].to_numpy(float),
            poisoned[family].iloc[20].to_numpy(float),
        )


def test_post_cutoff_bars_cannot_change_any_m3_feature():
    reference = _build()
    poisoned = _build(intraday=_intraday(post_cutoff_price=9999.0))
    for family in FAMILY_FEATURES:
        np.testing.assert_array_equal(
            reference[family].to_numpy(float), poisoned[family].to_numpy(float)
        )


def test_activity_features_use_within_session_price_updates_and_anchor_age():
    result = _build()["F3_ACTIVITY_MICROSTRUCTURE"]
    assert result.loc[20, "price_signed_tick_volume_imbalance"] == pytest.approx(4.0 / 6.0)
    assert result.loc[20, "zero_tick_share"] == 0.0
    assert result.loc[20, "origin_staleness_minutes"] == 0.0
