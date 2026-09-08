"""Public-contract tests for the three-model expanding comparison."""

from __future__ import annotations

import numpy as np
import pandas as pd

from v3_arch.comparison import (
    backward_select,
    expanding_folds,
    inner_split,
    reanchor_weights,
    shifted_data,
    write_combined_report,
)
from v3_arch.mlp_adapter import MLPAdapter


class RecordingAdapter:
    name = "recording"
    calls: list[tuple[int, int]]

    def __init__(self) -> None:
        self.calls = []

    def rank(self, X, y, sample_weight, feature_names, seed):
        return list(feature_names)

    def fit_decision(self, X_train, y_train, w_train, X_valid, y_valid, params, seed):
        self.calls.append((X_train.shape[1], id(X_train)))
        score = X_valid[:, -1]
        return {"state": object(), "valid_proba": score, "epochs": None}


def test_expanding_folds_use_train_then_three_valid_chunks():
    train = np.arange(70)
    valid = np.arange(70, 85)
    folds = expanding_folds(train, valid, n_folds=3)
    assert [len(f.train) for f in folds] == [70, 75, 80]
    assert [len(f.valid) for f in folds] == [5, 5, 5]
    assert [f.valid.tolist() for f in folds] == [
        list(range(70, 75)), list(range(75, 80)), list(range(80, 85))
    ]
    assert all(set(f.train).isdisjoint(f.valid) for f in folds)


def test_inner_split_is_chronological_tail():
    split = inner_split(np.arange(100), valid_fraction=0.15)
    assert split.train.tolist() == list(range(85))
    assert split.valid.tolist() == list(range(85, 100))


def test_reanchored_weights_ignore_later_validation_dates():
    dates = pd.to_datetime(["2024-01-01", "2024-01-02", "2024-01-03", "2024-02-01"])
    returns = np.array([0.02, 0.01, 0.03, 0.50])
    full_ref = dates.max()
    existing = np.abs(returns) * np.exp(-0.1 * (full_ref - dates).days)
    got = reanchor_weights(existing[:3], dates[:3], full_ref, dates[2], lam=0.1)
    expected = np.abs(returns[:3]) * np.exp(-0.1 * (dates[2] - dates[:3]).days)
    np.testing.assert_allclose(got, expected)


def test_backward_selection_retrains_each_candidate_and_scores_three_features():
    rng = np.random.default_rng(4)
    X_train = pd.DataFrame(rng.normal(size=(80, 5)), columns=list("abcde"))
    X_valid = pd.DataFrame(rng.normal(size=(20, 5)), columns=list("abcde"))
    y_train = (X_train["e"] > 0).astype(int).to_numpy()
    y_valid = (X_valid["e"] > 0).astype(int).to_numpy()
    adapter = RecordingAdapter()
    record = backward_select(
        adapter, X_train, y_train, np.ones(80), X_valid, y_valid,
        params={}, seed=7, min_features=3,
    )
    assert [row["n_features"] for row in record["trace"]] == [5, 4, 3]
    assert [width for width, _ in adapter.calls] == [5, 4, 3]
    assert len({identity for _, identity in adapter.calls}) == 3
    assert record["selected_features"] == ["c", "d", "e"]


def test_shifted_data_drops_boundary_instead_of_wrapping():
    data = {
        "X": pd.DataFrame({"x": [10, 20, 30, 40]}),
        "y": np.array([0, 1, 1, 0]), "weight": np.ones(4),
        "dates": pd.Series(pd.date_range("2024-01-01", periods=4)),
        "train": np.array([0, 1]), "valid": np.array([2, 3]),
        "existing_reference": pd.Timestamp("2024-01-04"),
    }
    prior = shifted_data(data, 1)
    future = shifted_data(data, -1)
    assert prior["X"]["x"].tolist() == [20, 30, 40]
    assert prior["y"].tolist() == [0, 1, 1]
    assert prior["train"].tolist() == [0]
    assert prior["valid"].tolist() == [1, 2]
    assert future["X"]["x"].tolist() == [10, 20, 30]
    assert future["y"].tolist() == [1, 1, 0]
    assert future["train"].tolist() == [0, 1]
    assert future["valid"].tolist() == [2]


def test_combined_report_marks_winner_and_includes_fold_and_control_evidence(tmp_path):
    def record(model, scores):
        folds = []
        for number, score in enumerate(scores, 1):
            folds.append({
                "fold": number, "train_start": "2020-01-01", "train_end": "2021-01-01",
                "valid_start": "2021-01-02", "valid_end": "2021-02-01",
                "n_train": 70, "n_valid": 5, "threshold": 0.5,
                "balanced_accuracy": score, "accuracy": score, "f1_up": score,
                "tn": 1, "fp": 1, "fn": 1, "tp": 2,
            })
        return {
            "symbol": "KBANK", "model": model, "features": ["r1", "gap"],
            "folds": folds, "controls": {"shuffled_target": folds},
        }

    path = write_combined_report(
        [record("logreg", [0.7, 0.7, 0.7]), record("mlp", [0.6, 0.6, 0.6])],
        tmp_path / "comparison.md",
    )
    report = path.read_text(encoding="utf-8")
    assert "| KBANK | yes | logreg |" in report
    assert "## Fold evidence" in report
    assert "## Leakage controls and intraday ablations" in report
    assert path.with_suffix(".csv").exists()


def test_mlp_fixed_epoch_refit_and_bundle_round_trip(tmp_path):
    rng = np.random.default_rng(9)
    X = rng.normal(size=(48, 3))
    y = (X[:, 0] + X[:, 1] > 0).astype(int)
    training = {
        "lr": 0.001, "weight_decay": 0.0, "batch_size": 16,
        "max_epochs": 3, "patience": 2, "focal_gamma": 0.0,
        "scheduler": {"enabled": False},
    }
    adapter = MLPAdapter(training, {"hidden_units": 8, "dropout": 0.1}, device="cpu")
    state = adapter.fit_full(X, y, np.ones(len(y)), {}, seed=12, epochs=2)
    assert state["epochs_trained"] == 2
    expected = adapter.predict_proba(state, X)
    path = adapter.save([state], {"features": ["a", "b", "c"]}, tmp_path / "mlp.joblib")
    restored = adapter.load(path)
    np.testing.assert_allclose(adapter.predict_proba(restored["states"][0], X), expected)
