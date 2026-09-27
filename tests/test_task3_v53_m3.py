from __future__ import annotations

from datetime import date, time
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

from src.task3.versions5.pipeline.features_m3 import (
    FAMILY_FEATURES,
    _intraday_features,
    _position,
    build_m3_feature_families,
)
from src.task3.versions5_3.pipeline.m3 import (
    CONFIRMATORY,
    REPORT_ONLY,
    _same_features,
    _selected_family,
)


CONFIG = Path("src/task3/versions5_3/configs/phase3_v53.yaml")


def test_registered_feature_names_match_frozen_builder() -> None:
    config = yaml.safe_load(CONFIG.read_text(encoding="utf-8"))
    assert {config["experiments"][name]["family"]:
            tuple(config["experiments"][name]["features"])
            for name in CONFIRMATORY} == FAMILY_FEATURES
    assert config["experiments"][REPORT_ONLY]["role"] == "REPORT_ONLY"
    assert tuple(config["experiments"][REPORT_ONLY]["families"]) == tuple(FAMILY_FEATURES)
    assert config["parent"]["experiment"] == "D0_PARENT"


def test_promotion_tie_chooses_smaller_family_and_ignores_nonpromotion() -> None:
    def outcome(decision: str, gain: float) -> dict:
        return {
            "decision": decision,
            "gate_a_incremental": {"per_anchor": {
                name: {"rmse_improvement": gain} for name in ("A0_RIDGE", "A1_EXTRATREES")
            }},
        }

    selected = _selected_family({
        "F1": outcome("PROMOTE", 0.03),
        "F2": outcome("PROMOTE", 0.0295),
        "F3": outcome("PARK", 0.09),
    }, {"F1": 4, "F2": 3, "F3": 3}, 0.001)
    assert selected["experiment"] == "F2"
    assert _selected_family({"F1": outcome("PARK", 0.09)}, {"F1": 4}, 0.001)[
        "experiment"
    ] == "F0_V52_SCALE_FREE"


def test_warmup_boundary_and_same_day_close_cannot_enter_feature_row() -> None:
    dates = [day.date() for day in pd.bdate_range("2026-01-01", periods=23)]
    daily = pd.DataFrame({
        "trade_date": dates, "symbol": "TEST", "close": np.linspace(100, 122, len(dates)),
    })
    bars = []
    for day in dates[19:21]:
        for minute, price in (("09:31", 100.0), ("09:32", 101.0), ("15:59", 102.0)):
            bars.append({
                "trade_date": day, "symbol": "TEST",
                "timestamp": pd.Timestamp(f"{day} {minute}") - pd.Timedelta(minutes=1),
                "bar_end": pd.Timestamp(f"{day} {minute}"), "open": price,
                "high": price + 0.5, "low": price - 0.5, "close": price,
                "tick_volume": 2, "is_complete": True, "is_set_trading_window": True,
            })
    intraday = pd.DataFrame(bars)
    scored = dates[19:21]
    original = build_m3_feature_families(
        intraday, daily, symbol="TEST", cutoff=time(15, 59), dates=scored
    )
    assert np.isnan(original["F1_MOMENTUM_REVERSAL"].iloc[0]["close_position_20d"])
    assert np.isfinite(original["F1_MOMENTUM_REVERSAL"].iloc[1]["close_position_20d"])
    changed = daily.copy()
    changed.loc[changed.trade_date == scored[1], "close"] *= 10
    candidate = build_m3_feature_families(
        intraday, changed, symbol="TEST", cutoff=time(15, 59), dates=scored
    )
    assert all(np.array_equal(original[name].iloc[1], candidate[name].iloc[1], equal_nan=True)
               for name in FAMILY_FEATURES)
    future_changed = daily.copy()
    future_changed.loc[future_changed.trade_date == dates[21], "close"] *= 10
    future_candidate = build_m3_feature_families(
        intraday, future_changed, symbol="TEST", cutoff=time(15, 59), dates=scored
    )
    assert _same_features(original, future_candidate)
    flat_history = daily.copy()
    flat_history["close"] = 100.0
    guarded = build_m3_feature_families(
        intraday, flat_history, symbol="TEST", cutoff=time(15, 59), dates=scored
    )
    assert not np.isfinite(guarded["F2_VOLATILITY_STRUCTURE"].iloc[1]["rv_ratio_20d"])


def test_denominator_guards_and_cutoff_invariance() -> None:
    day = date(2026, 1, 5)
    assert _position(5, 5, 5) == 0.5
    bars = pd.DataFrame({
        "trade_date": [day, day],
        "timestamp": pd.to_datetime([f"{day} 09:30", f"{day} 09:31"]),
        "bar_end": pd.to_datetime([f"{day} 09:31", f"{day} 09:32"]),
        "open": [100.0, 100.0], "high": [100.0, 100.0],
        "low": [100.0, 100.0], "close": [100.0, 100.0],
        "tick_volume": [0.0, 0.0], "_seconds": [34260, 34320],
        "_continuous_session": ["morning", "morning"],
    })
    features = _intraday_features(bars, cutoff=time(15, 59)).iloc[0]
    assert np.isnan(features["late_vol_share"])
    assert np.isnan(features["session_move_z"])
    assert np.isnan(features["price_signed_tick_volume_imbalance"])
    assert features["cutoff_position_in_session_range"] == 0.5
    unchanged = {name: pd.DataFrame({"x": [1.0, np.nan]}) for name in FAMILY_FEATURES}
    assert _same_features(unchanged, unchanged)
