from __future__ import annotations

import numpy as np
import pandas as pd

from next_day_arch.comparison import (
    _subset_for_shift,
    build_development_folds,
    build_expanding_folds,
    choose_winners,
    deployment_gates,
    test_baselines as build_test_baselines,
    production_indices,
)


def test_eight_development_folds_exclude_test_and_apply_one_row_purge():
    outcome_dates = pd.Series(pd.bdate_range("2024-01-01", periods=200))
    splits = pd.Series(["train"] * 140 + ["valid"] * 30 + ["test"] * 30)

    folds = build_development_folds(
        outcome_dates,
        splits,
        n_folds=8,
        initial_fraction=0.55,
        purge_rows=1,
    )

    assert len(folds) == 8
    assert np.array_equal(
        np.concatenate([fold.valid for fold in folds]),
        np.arange(int(np.floor(170 * 0.55)), 170),
    )
    for fold in folds:
        assert fold.train[-1] + 2 == fold.valid[0]
        assert set(fold.train).isdisjoint(set(fold.valid))
        assert not set(np.arange(170, 200)).intersection(
            np.concatenate([fold.train, fold.valid])
        )


def test_three_expanding_folds_cover_validation_and_leave_test_untouched():
    outcome_dates = pd.Series(pd.bdate_range("2024-01-01", periods=100))
    splits = pd.Series(["train"] * 70 + ["valid"] * 15 + ["test"] * 15)

    folds = build_expanding_folds(outcome_dates, splits, n_folds=3)

    assert len(folds) == 3
    assert len(folds[0].train) == 70
    assert all(len(fold.valid) == 5 for fold in folds)
    assert len(folds[-1].train) == 80
    assert np.array_equal(np.concatenate([fold.valid for fold in folds]), np.arange(70, 85))
    assert not set(np.arange(85, 100)).intersection(
        set(np.concatenate([np.concatenate([fold.train, fold.valid]) for fold in folds]))
    )
    for fold in folds:
        assert set(fold.train).isdisjoint(set(fold.valid))
        assert outcome_dates.iloc[fold.train].max() < outcome_dates.iloc[fold.valid].min()


def test_winner_tie_breaks_by_variance_then_model_simplicity():
    def record(model: str, scores: list[float]) -> dict:
        return {
            "symbol": "KBANK",
            "model": model,
            "folds": [{"balanced_accuracy": value} for value in scores],
        }

    winners = choose_winners(
        [
            record("mlp", [0.7, 0.8]),
            record("histgb", [0.75, 0.75]),
            record("logreg", [0.75, 0.75]),
        ]
    )

    assert winners == {"KBANK": "logreg"}


def test_winner_prioritizes_worst_validation_window_before_mean():
    def record(model: str, scores: list[float]) -> dict:
        return {
            "symbol": "KBANK",
            "model": model,
            "folds": [{"balanced_accuracy": value} for value in scores],
        }

    winners = choose_winners(
        [
            record("mlp", [0.70, 0.45, 0.70]),
            record("logreg", [0.52, 0.52, 0.52]),
        ]
    )

    assert winners == {"KBANK": "logreg"}


def test_shifted_diagnostic_moves_sample_weights_with_the_target():
    dates = pd.Series(pd.bdate_range("2024-01-01", periods=20))
    splits = pd.Series(["train"] * 14 + ["valid"] * 3 + ["test"] * 3)
    folds = build_expanding_folds(dates, splits, n_folds=3)
    data = {
        "X": pd.DataFrame({"x": np.arange(20)}),
        "y": np.arange(20),
        "weight": np.arange(20, dtype=float) + 100.0,
        "dates": dates,
        "prediction_dates": dates - pd.Timedelta(days=1),
        "split_labels": splits,
        "folds": folds,
        "development_initial_fraction": 0.55,
        "purge_rows": 1,
    }

    future = _subset_for_shift(data, -1)
    prior = _subset_for_shift(data, 1)

    np.testing.assert_array_equal(future["y"], np.arange(1, 20))
    np.testing.assert_array_equal(future["weight"], np.arange(1, 20) + 100.0)
    np.testing.assert_array_equal(prior["y"], np.arange(0, 19))
    np.testing.assert_array_equal(prior["weight"], np.arange(0, 19) + 100.0)


def test_historical_test_baseline_uses_development_majority_only():
    data = {
        "y": np.array([1, 1, 1, 0, 0, 0, 1, 1]),
        "development": np.array([0, 1, 2, 3]),
        "test": np.array([4, 5, 6, 7]),
    }

    baseline = build_test_baselines(data)["development_majority"]

    assert baseline["class"] == 1
    assert baseline["metrics"]["balanced_accuracy"] == 0.5


def test_deployment_gate_can_block_without_changing_development_winner():
    records = [
        {
            "symbol": "ADVANC",
            "model": "logreg",
            "folds": [
                {"balanced_accuracy": 0.53},
                {"balanced_accuracy": 0.55},
            ],
            "test_metrics": {"balanced_accuracy": 0.49},
            "test_baselines": {
                "development_majority": {
                    "metrics": {"balanced_accuracy": 0.5}
                }
            },
        }
    ]

    gate = deployment_gates(records, {"ADVANC": "logreg"})["ADVANC"]

    assert gate["model"] == "logreg"
    assert gate["signal_status"] == "no_trade"
    assert gate["paper_trade_eligible"] is False
    assert gate["eligible_for_live_orders"] is False


def test_refit_excludes_prediction_day_outcome_even_when_historically_labeled():
    from types import SimpleNamespace
    dates = pd.Series(pd.bdate_range("2026-08-24", periods=5))
    data = {"all": np.arange(5), "dates": dates,
            "assembled": SimpleNamespace(latest_prediction_date=dates.iloc[-1])}
    np.testing.assert_array_equal(production_indices(data), [0, 1, 2, 3])
