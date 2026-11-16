from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd

from src.task3.versions5.pipeline.evaluation import regression_metrics
from src.task3.versions5.pipeline.models import inverse_target, transform_target
from src.task3.versions5_3.pipeline.m0 import (
    attach_next_session_labels,
    build_next_session_mapping,
    build_purged_folds,
    select_targets,
)


def test_next_session_mapping_uses_calendar_not_calendar_days() -> None:
    friday = date(2026, 9, 18)
    monday = date(2026, 9, 21)
    wednesday = date(2026, 9, 23)
    missing_tuesday = date(2026, 9, 22)

    mapping = build_next_session_mapping(
        [friday, monday, wednesday],
        [friday, monday, missing_tuesday, wednesday],
        partition_end=wednesday,
    ).set_index("origin_trade_date")

    assert mapping.loc[friday, "target_trade_date"] == monday
    assert mapping.loc[monday, "target_trade_date"] == wednesday
    assert mapping.loc[missing_tuesday, "mapping_status"] == "MISSING_ORIGIN_SESSION"
    assert mapping.loc[wednesday, "mapping_status"] == "HORIZON_OUT_OF_WINDOW"


def test_fold_purge_removes_origin_whose_label_is_validation_start() -> None:
    days = [date(2026, 1, day) for day in range(1, 8)]
    mapping = build_next_session_mapping(days, days, partition_end=days[-1])
    references = [
        {"fold_id": 1, "validation_dates": ["2026-01-04", "2026-01-05"]},
        {"fold_id": 2, "validation_dates": ["2026-01-06", "2026-01-07"]},
    ]

    folds = build_purged_folds(days[:-1], mapping, references)

    assert folds[0]["train_dates"] == ["2026-01-01", "2026-01-02"]
    assert folds[0]["purged_dates"] == ["2026-01-03"]
    assert folds[1]["purged_dates"] == ["2026-01-05"]


def test_next_session_label_join_keeps_origin_and_target_separate() -> None:
    first = date(2026, 1, 2)
    second = date(2026, 1, 5)
    mapping = build_next_session_mapping([first, second], [first], partition_end=second)
    features = pd.DataFrame(
        {
            "symbol": ["KBANK"],
            "trade_date": [first],
            "cutoff_price": [100.0],
            "official_close": [101.0],
        }
    )
    daily = pd.DataFrame(
        {
            "symbol": ["KBANK", "KBANK"],
            "trade_date": [first, second],
            "close": [101.0, 103.0],
        }
    )

    joined = attach_next_session_labels(features, mapping, daily, symbol="KBANK")

    assert joined.loc[0, "origin_trade_date"] == first
    assert joined.loc[0, "target_trade_date"] == second
    assert joined.loc[0, "target_close"] == 103.0
    assert "official_close" not in joined


def test_targets_round_trip_next_session_close_and_metrics_reference() -> None:
    cutoff = np.array([100.0, 200.0])
    next_close = np.array([101.0, 198.0])
    for target in ("T0_RAW_CLOSE", "T1_GAP", "T2_SIMPLE_RETURN", "T3_LOG_RETURN"):
        transformed = transform_target(target, next_close, cutoff)
        np.testing.assert_allclose(inverse_target(target, transformed, cutoff), next_close)

    metrics = regression_metrics(
        np.array([10.0, 12.0]), np.array([9.0, 14.0]), np.array([9.0, 11.0])
    )
    assert np.isclose(metrics["rmse"], np.sqrt(2.5))
    assert metrics["mae"] == 1.5
    assert metrics["oos_r2_vs_b0"] == -1.5


def test_target_selection_applies_registered_tie_order() -> None:
    def result(rmse: float) -> dict:
        return {
            "aggregate": {"rmse": rmse, "mae": rmse},
            "folds": {str(index): {"rmse": rmse} for index in range(1, 5)},
        }

    symbol_metrics = {}
    for target, rmse in {
        "T0_RAW_CLOSE": 11.0,
        "T1_GAP": 10.0,
        "T2_SIMPLE_RETURN": 9.70,
        "T3_LOG_RETURN": 9.705,
    }.items():
        symbol_metrics[target] = {anchor: result(rmse) for anchor in ("A0_RIDGE", "A1_EXTRATREES")}
    config = {
        "targets": {"working_proposal": "T3_LOG_RETURN"},
        "selection": {
            "reference_target": "T1_GAP",
            "minimum_rmse_improvement_each_anchor": 0.02,
            "minimum_fold_wins_each_anchor": 3,
            "maximum_single_fold_degradation": 0.05,
            "maximum_mae_degradation_each_anchor": 0.01,
            "tie_tolerance": 0.001,
            "tie_order": ["T1_GAP", "T2_SIMPLE_RETURN", "T3_LOG_RETURN", "T0_RAW_CLOSE"],
            "fallback_target": "T1_GAP",
        },
    }

    decision = select_targets({"KBANK": symbol_metrics}, config)["KBANK"]

    assert decision["recommended_target"] == "T2_SIMPLE_RETURN"
    assert decision["structural_choice_required"] is True
