"""Feature selection, tuning, expanding evaluation, and full-history refit."""

from __future__ import annotations

import csv
import datetime as dt
import json
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from sklearn.metrics import roc_auc_score

from v3_arch import features as v3_features
from v3_arch.comparison import (
    ExpandingFold,
    adapter_for as v3_adapter_for,
    backward_select,
    expanding_folds as v3_expanding_folds,
    inner_split,
    reanchor_weights,
    tune_parameters,
)
from v3_arch.config import config_hash, load_config
from v3_arch.evaluate import evaluate, select_threshold

from . import features as next_features
from .dataset import load_symbol_dataset
from .logreg_model import NextSessionLogisticRegressionAdapter
from .target import NEXT_SESSION_TARGET, SAME_DAY_TARGET, NEXT_SESSION_OPEN_CLOSE_TARGET, configured_target


MODELS = ("mlp", "logreg", "histgb")
SIMPLICITY = {"logreg": 0, "histgb": 1, "mlp": 2}


def adapter_for(model: str, cfg: dict, device: str | None = None):
    """Use the local calibrated Logistic Regression without changing v3."""
    if model == "logreg":
        return NextSessionLogisticRegressionAdapter()
    return v3_adapter_for(model, cfg, device or cfg["training"].get("device"))


def build_expanding_folds(
    outcome_dates: pd.Series,
    split_labels: pd.Series,
    n_folds: int = 3,
) -> list[ExpandingFold]:
    """Grow the configured 70% training split through three 5% validation blocks."""
    dates = pd.Series(pd.to_datetime(outcome_dates)).reset_index(drop=True)
    labels = pd.Series(split_labels).reset_index(drop=True)
    if len(dates) != len(labels):
        raise ValueError("outcome dates and split labels differ in length")
    if len(dates) < n_folds + 2:
        raise ValueError("history is too short for the requested expanding folds")
    if not dates.is_monotonic_increasing or dates.duplicated().any():
        raise ValueError("outcome dates must be strictly increasing")
    train = np.flatnonzero(labels.eq("train").to_numpy())
    valid = np.flatnonzero(labels.eq("valid").to_numpy())
    test = np.flatnonzero(labels.eq("test").to_numpy())
    if not len(train) or not len(valid) or not len(test):
        raise ValueError("train, valid, and test outcome-date splits must all be non-empty")
    if not (
        dates.iloc[train].max() < dates.iloc[valid].min()
        and dates.iloc[valid].max() < dates.iloc[test].min()
    ):
        raise ValueError("outcome-date split boundaries are not chronological")
    return v3_expanding_folds(train, valid, n_folds)


def build_development_folds(
    outcome_dates: pd.Series,
    split_labels: pd.Series,
    n_folds: int = 8,
    initial_fraction: float = 0.55,
    purge_rows: int = 1,
) -> list[ExpandingFold]:
    """Walk forward inside train+validation while never touching test rows."""
    dates = pd.Series(pd.to_datetime(outcome_dates)).reset_index(drop=True)
    labels = pd.Series(split_labels).reset_index(drop=True)
    if len(dates) != len(labels):
        raise ValueError("outcome dates and split labels differ in length")
    if not dates.is_monotonic_increasing or dates.duplicated().any():
        raise ValueError("outcome dates must be strictly increasing")
    if not 0.0 < initial_fraction < 1.0:
        raise ValueError("initial_fraction must lie strictly between 0 and 1")
    if purge_rows < 0:
        raise ValueError("purge_rows must be non-negative")
    development = np.flatnonzero(labels.isin(["train", "valid"]).to_numpy())
    test = np.flatnonzero(labels.eq("test").to_numpy())
    if not len(development) or not len(test):
        raise ValueError("development and test rows must both be present")
    if dates.iloc[development].max() >= dates.iloc[test].min():
        raise ValueError("development and test boundaries are not chronological")
    initial = int(np.floor(len(development) * initial_fraction))
    if initial <= purge_rows or len(development) - initial < n_folds:
        raise ValueError("history is too short for the requested development folds")
    edges = np.linspace(initial, len(development), n_folds + 1, dtype=int)
    folds = []
    for number in range(n_folds):
        valid = development[edges[number] : edges[number + 1]]
        train = development[: edges[number] - purge_rows]
        if not len(train) or not len(valid):
            raise ValueError("a development fold is empty")
        folds.append(ExpandingFold(number + 1, train.copy(), valid.copy()))
    return folds


def _threshold_grid(cfg: dict) -> list[float]:
    sweep = cfg["evaluation"]["threshold_sweep"]
    return np.arange(
        float(sweep["start"]),
        float(sweep["stop"]) + float(sweep["step"]) / 2.0,
        float(sweep["step"]),
    ).tolist()


def _base_params(cfg: dict, model: str) -> dict[str, Any]:
    if model == "mlp":
        return {**dict(cfg["training"]), **dict(cfg["models"]["mlp"])}
    return dict(cfg["models"][model])


def _candidate_features(cfg: dict, model: str, symbol: str) -> tuple[str, list[str]]:
    """Resolve the configured feature family for a candidate model."""
    pool = cfg["features"].get("model_candidate_pools", {}).get(model, "v3")
    if pool == "v3":
        return pool, v3_features.enabled_features()
    if pool == "symbol_official":
        by_symbol = cfg["features"].get("symbol_official_candidates", {})
        if symbol not in by_symbol:
            raise ValueError(f"no symbol_official candidates configured for {symbol}")
        configured = list(by_symbol[symbol])
        unknown = set(configured) - set(next_features.OFFICIAL_CLOSE_FEATURES)
        if unknown:
            raise ValueError(f"unknown official-close features: {sorted(unknown)}")
        return pool, configured
    if pool in {"official_close", "official_momentum"}:
        config_key = f"{pool}_candidates"
        configured = list(
            cfg["features"].get(
                config_key,
                next_features.OFFICIAL_CLOSE_FEATURES,
            )
        )
        unknown = set(configured) - set(next_features.OFFICIAL_CLOSE_FEATURES)
        if unknown:
            raise ValueError(f"unknown official-close features: {sorted(unknown)}")
        return pool, configured
    raise ValueError(f"unknown feature pool {pool!r} for model {model}")


def _data(cfg: dict, symbol: str) -> dict[str, Any]:
    assembled = load_symbol_dataset(cfg, symbol)
    n_rows = len(assembled.target)
    n_folds = int(cfg["comparison"].get("n_folds", 3))
    folds = build_development_folds(
        assembled.outcome_date,
        assembled.split,
        n_folds,
        float(cfg["comparison"].get("development_initial_fraction", 0.55)),
        int(cfg["comparison"].get("purge_rows", 1)),
    )
    train = np.flatnonzero(assembled.split.eq("train").to_numpy())
    valid = np.flatnonzero(assembled.split.eq("valid").to_numpy())
    test = np.flatnonzero(assembled.split.eq("test").to_numpy())
    return {
        "assembled": assembled,
        "X": assembled.X,
        "y": assembled.target.to_numpy(dtype=int),
        "weight": assembled.sample_weight.to_numpy(dtype="float64"),
        "dates": assembled.outcome_date,
        "prediction_dates": assembled.prediction_date,
        "existing_reference": assembled.outcome_date.max(),
        "split_labels": assembled.split,
        "train": train,
        "valid": valid,
        "test": test,
        "development": np.concatenate([train, valid]),
        "all": np.arange(n_rows, dtype=int),
        "folds": folds,
        "validation_folds": build_expanding_folds(
            assembled.outcome_date,
            assembled.split,
            int(cfg["comparison"].get("validation_report_folds", 3)),
        ),
        "development_initial_fraction": float(
            cfg["comparison"].get("development_initial_fraction", 0.55)
        ),
        "purge_rows": int(cfg["comparison"].get("purge_rows", 1)),
    }


def _weights(data: dict, indices: np.ndarray, lam: float) -> np.ndarray:
    return reanchor_weights(
        data["weight"][indices],
        data["dates"].iloc[indices],
        data["existing_reference"],
        data["dates"].iloc[indices].max(),
        lam,
    )


def production_indices(data: dict) -> np.ndarray:
    """Only outcomes realized before the inference day's cutoff may train it."""
    indices = np.asarray(data["all"], dtype=int)
    before_prediction_day = data["dates"].iloc[indices].lt(
        data["assembled"].latest_prediction_date
    ).to_numpy()
    eligible = indices[before_prediction_day]
    if not len(eligible):
        raise ValueError("no resolved history precedes the inference date")
    return eligible


def evaluate_expanding(
    adapter,
    cfg: dict,
    data: dict,
    feature_names: list[str],
    params: dict,
    *,
    y_override: np.ndarray | None = None,
    ensemble_size: int | None = None,
) -> list[dict]:
    """Evaluate one frozen specification on chronological development folds."""
    seed = int(cfg.get("seed", 42))
    member_count = adapter.ensemble_size if ensemble_size is None else ensemble_size
    seeds = list(cfg.get("ensemble", {}).get("seeds", [seed]))[:member_count]
    lam = float(cfg["preprocessing"].get("sample_weight_lambda", 0.01))
    inner_fraction = float(cfg["comparison"].get("inner_valid_fraction", 0.15))
    y = data["y"] if y_override is None else np.asarray(y_override, dtype=int)
    X = data["X"].loc[:, feature_names]
    records = []
    for fold in data["folds"]:
        train_matrix = X.iloc[fold.train].to_numpy(dtype="float64", copy=True)
        train_weight = _weights(data, fold.train, lam)
        if getattr(adapter, "training_score_quantile", False):
            decision_result = {"epochs": None}
            states = [
                adapter.fit_full(
                    train_matrix,
                    y[fold.train],
                    train_weight,
                    params,
                    member_seed,
                )
                for member_seed in seeds
            ]
            train_probability = np.mean(
                [adapter.predict_proba(state, train_matrix) for state in states],
                axis=0,
            )
            threshold = float(
                np.quantile(
                    train_probability,
                    float(cfg["evaluation"].get("training_score_quantile", 0.5)),
                )
            )
        else:
            decision = inner_split(fold.train, inner_fraction)
            decision_result = adapter.fit_decision(
                X.iloc[decision.train].to_numpy(dtype="float64", copy=True),
                y[decision.train],
                _weights(data, decision.train, lam),
                X.iloc[decision.valid].to_numpy(dtype="float64", copy=True),
                y[decision.valid],
                params,
                seeds[0],
            )
            selected = select_threshold(
                y[decision.valid],
                decision_result["valid_proba"],
                _threshold_grid(cfg),
                primary_metric="balanced_accuracy",
                tie_break="accuracy",
            )
            threshold = float(selected["threshold"])
            states = [
                adapter.fit_full(
                    train_matrix,
                    y[fold.train],
                    train_weight,
                    params,
                    member_seed,
                    epochs=decision_result.get("epochs"),
                )
                for member_seed in seeds
            ]
        probability = np.mean(
            [
                adapter.predict_proba(
                    state,
                    X.iloc[fold.valid].to_numpy(dtype="float64", copy=True),
                )
                for state in states
            ],
            axis=0,
        )
        metrics = evaluate(y[fold.valid], probability, threshold)
        metrics["roc_auc"] = (
            float(roc_auc_score(y[fold.valid], probability))
            if len(np.unique(y[fold.valid])) == 2
            else None
        )
        matrix = metrics.pop("confusion_matrix")
        records.append(
            {
                "fold": fold.fold,
                "train_outcome_start": str(data["dates"].iloc[fold.train[0]].date()),
                "train_outcome_end": str(data["dates"].iloc[fold.train[-1]].date()),
                "valid_outcome_start": str(data["dates"].iloc[fold.valid[0]].date()),
                "valid_outcome_end": str(data["dates"].iloc[fold.valid[-1]].date()),
                "n_train": int(len(fold.train)),
                "n_valid": int(len(fold.valid)),
                "threshold": threshold,
                "predicted_up_rate": float(np.mean(probability >= threshold)),
                "epochs": decision_result.get("epochs"),
                "features": list(feature_names),
                "params": dict(params),
                "seeds": list(seeds),
                "tn": matrix[0][0],
                "fp": matrix[0][1],
                "fn": matrix[1][0],
                "tp": matrix[1][1],
                **metrics,
            }
        )
    return records


def _validation_checkpoint_key(folds: list[dict], n_features: int) -> tuple:
    """Rank a specification by worst window, mean, stability, then simplicity."""
    scores = np.asarray([fold["balanced_accuracy"] for fold in folds], dtype="float64")
    return (
        float(np.min(scores)),
        float(np.mean(scores)),
        -float(np.std(scores)),
        -int(n_features),
    )


def _logreg_specification_key(folds: list[dict], n_features: int) -> tuple:
    """Consistency-first key with threshold-free discrimination as a late tie-break."""
    scores = np.asarray([fold["balanced_accuracy"] for fold in folds], dtype="float64")
    aucs = [fold.get("roc_auc") for fold in folds if fold.get("roc_auc") is not None]
    return (
        float(np.min(scores)),
        float(np.mean(scores)),
        -float(np.std(scores)),
        float(np.mean(aucs)) if aucs else 0.5,
        -int(n_features),
    )


def _logreg_parameter_grid(cfg: dict) -> list[dict[str, Any]]:
    grid = cfg["comparison"].get("logreg_grid", {})
    base = dict(cfg["models"]["logreg"])
    return [
        {
            **base,
            "C": float(c_value),
            "scaler": str(scaler),
            "class_weight": "balanced",
        }
        for scaler in grid.get("scalers", ["standard", "quantile"])
        for c_value in grid.get("C", [0.001, 0.01, 0.1, 1.0, 10.0, 100.0])
    ]


def select_logreg_specification(
    adapter,
    cfg: dict,
    data: dict,
    candidate_features: list[str],
    min_features: int,
) -> tuple[dict, dict, list[dict], dict]:
    """Tune and backward-eliminate on development folds, never test rows."""
    if min_features < 1 or min_features > len(candidate_features):
        raise ValueError("invalid Logistic Regression minimum feature count")
    parameter_grid = _logreg_parameter_grid(cfg)
    cache: dict[tuple, list[dict]] = {}

    def evaluate_spec(features: list[str], params: dict) -> list[dict]:
        key = (
            tuple(features),
            params["scaler"],
            float(params["C"]),
            params.get("class_weight"),
        )
        if key not in cache:
            cache[key] = evaluate_expanding(adapter, cfg, data, features, params)
        return cache[key]

    def best_for(features: list[str]) -> dict:
        candidates = []
        for params in parameter_grid:
            folds = evaluate_spec(features, params)
            candidates.append(
                {
                    "features": list(features),
                    "params": dict(params),
                    "folds": folds,
                    "key": _logreg_specification_key(folds, len(features)),
                }
            )
        return max(candidates, key=lambda item: item["key"])

    current = list(candidate_features)
    trace = []
    while len(current) >= min_features:
        checkpoint = best_for(current)
        scores = [float(fold["balanced_accuracy"]) for fold in checkpoint["folds"]]
        aucs = [
            float(fold["roc_auc"])
            for fold in checkpoint["folds"]
            if fold.get("roc_auc") is not None
        ]
        step = {
            "iteration": len(trace),
            "n_features": len(current),
            "selected": list(current),
            "params": dict(checkpoint["params"]),
            "validation_balanced_accuracy": scores,
            "worst_validation_balanced_accuracy": float(np.min(scores)),
            "mean_validation_balanced_accuracy": float(np.mean(scores)),
            "std_validation_balanced_accuracy": float(np.std(scores)),
            "mean_validation_roc_auc": float(np.mean(aucs)) if aucs else None,
            "folds": checkpoint["folds"],
        }
        trace.append(step)
        if len(current) == min_features:
            break
        removal_candidates = []
        for removed in current:
            retained = [feature for feature in current if feature != removed]
            candidate = best_for(retained)
            candidate["removed"] = removed
            removal_candidates.append(candidate)
        next_checkpoint = max(removal_candidates, key=lambda item: item["key"])
        step["removed_next"] = next_checkpoint["removed"]
        current = list(next_checkpoint["features"])

    best = max(
        trace,
        key=lambda item: _logreg_specification_key(
            item["folds"], item["n_features"]
        ),
    )
    selection = {
        "method": "development_expanding_backward_elimination",
        "metric": "balanced_accuracy",
        "checkpoint_objective": (
            "max_worst_then_mean_then_stability_then_auc_then_simplicity"
        ),
        "calibration": "median_training_score_from_same_fitted_model",
        "selected_features": list(best["selected"]),
        "selected_score": best["mean_validation_balanced_accuracy"],
        "selected_worst_score": best["worst_validation_balanced_accuracy"],
        "n_features_full": len(candidate_features),
        "n_features_selected": best["n_features"],
        "trace": trace,
    }
    study = {
        "method": "exhaustive_development_grid_with_backward_elimination",
        "n_trials": len(cache),
        "best_value": best["mean_validation_balanced_accuracy"],
        "best_params": dict(best["params"]),
        "grid": {
            "C": sorted({float(params["C"]) for params in parameter_grid}),
            "scalers": sorted({str(params["scaler"]) for params in parameter_grid}),
            "class_weight": "balanced",
        },
    }
    return selection, dict(best["params"]), list(best["folds"]), study


def select_validation_checkpoint(
    adapter,
    cfg: dict,
    data: dict,
    selection: dict,
    params: dict,
) -> tuple[dict, list[dict]]:
    """Select a train-ranked backward-elimination checkpoint on validation only."""
    checkpoints = []
    for step in selection["trace"]:
        selected = list(step["selected"])
        folds = evaluate_expanding(
            adapter,
            cfg,
            data,
            selected,
            params,
            ensemble_size=1,
        )
        scores = [float(fold["balanced_accuracy"]) for fold in folds]
        checkpoints.append(
            {
                "n_features": len(selected),
                "features": selected,
                "train_inner_balanced_accuracy": float(
                    step["val_balanced_accuracy"]
                ),
                "validation_balanced_accuracy": scores,
                "worst_validation_balanced_accuracy": float(np.min(scores)),
                "mean_validation_balanced_accuracy": float(np.mean(scores)),
                "std_validation_balanced_accuracy": float(np.std(scores)),
                "folds": folds,
            }
        )
    best = max(
        checkpoints,
        key=lambda item: _validation_checkpoint_key(
            item["folds"], item["n_features"]
        ),
    )
    selected = dict(selection)
    selected.update(
        {
            "method": "train_ranked_backward_rfe_validation_checkpoint",
            "checkpoint_objective": (
                "max_worst_validation_balanced_accuracy_then_mean_then_stability"
            ),
            "selected_features": list(best["features"]),
            "selected_score": best["mean_validation_balanced_accuracy"],
            "selected_worst_score": best["worst_validation_balanced_accuracy"],
            "n_features_selected": best["n_features"],
            "validation_checkpoints": checkpoints,
        }
    )
    return selected, best["folds"]


def _subset_for_shift(data: dict, direction: int) -> dict:
    """Create an adjacent-target diagnostic dataset with fresh folds."""
    if direction == -1:
        keep = np.arange(0, len(data["y"]) - 1)
        shifted_y = data["y"][1:]
        shifted_weight = data["weight"][1:]
    elif direction == 1:
        keep = np.arange(1, len(data["y"]))
        shifted_y = data["y"][:-1]
        shifted_weight = data["weight"][:-1]
    else:
        raise ValueError("direction must be -1 or 1")
    subset = {
        key: value.iloc[keep].reset_index(drop=True)
        if isinstance(value, (pd.Series, pd.DataFrame))
        else value[keep]
        for key, value in data.items()
        if key in {"X", "dates", "prediction_dates", "split_labels"}
    }
    subset.update(
        {
            "y": np.asarray(shifted_y, dtype=int),
            "weight": np.asarray(shifted_weight, dtype="float64"),
            "existing_reference": subset["dates"].max(),
        }
    )
    subset["folds"] = build_development_folds(
        subset["dates"],
        subset["split_labels"],
        len(data["folds"]),
        float(data.get("development_initial_fraction", 0.55)),
        int(data.get("purge_rows", 1)),
    )
    subset["train"] = np.flatnonzero(subset["split_labels"].eq("train").to_numpy())
    subset["valid"] = np.flatnonzero(subset["split_labels"].eq("valid").to_numpy())
    subset["test"] = np.flatnonzero(subset["split_labels"].eq("test").to_numpy())
    subset["development"] = np.concatenate([subset["train"], subset["valid"]])
    subset["all"] = np.arange(len(subset["y"]), dtype=int)
    subset["development_initial_fraction"] = float(
        data.get("development_initial_fraction", 0.55)
    )
    subset["purge_rows"] = int(data.get("purge_rows", 1))
    return subset


def evaluate_controls(adapter, cfg: dict, data: dict, features: list[str], params: dict) -> dict:
    seed = int(cfg.get("seed", 42))
    shuffled = data["y"].copy()
    np.random.default_rng(seed).shuffle(shuffled)
    controls = {
        "shuffled_target": evaluate_expanding(
            adapter, cfg, data, features, params, y_override=shuffled, ensemble_size=1
        ),
        "prior_session_target": evaluate_expanding(
            adapter, cfg, _subset_for_shift(data, 1), features, params, ensemble_size=1
        ),
        "future_session_target": evaluate_expanding(
            adapter, cfg, _subset_for_shift(data, -1), features, params, ensemble_size=1
        ),
    }
    for name, excluded in {
        "without_r_open_to_cutoff": {"r_open_to_cutoff"},
        "without_intraday_features": {"r_open_to_cutoff", "vwap_drift"},
    }.items():
        retained = [feature for feature in features if feature not in excluded]
        controls[name] = (
            evaluate_expanding(adapter, cfg, data, retained, params, ensemble_size=1)
            if retained
            else {"status": "unavailable", "reason": "no selected features remain"}
        )
    return controls


def _write_json(path: Path, value: Any) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, default=str), encoding="utf-8")
    return path


def test_baselines(data: dict) -> dict:
    """Return leakage-safe test baselines selected from development labels only."""
    development_truth = data["y"][data["development"]]
    test_truth = data["y"][data["test"]]
    majority_class = int(np.mean(development_truth) >= 0.5)
    majority_probability = np.full(len(test_truth), float(majority_class))
    return {
        "development_majority": {
            "class": majority_class,
            "metrics": evaluate(test_truth, majority_probability, threshold=0.5),
        }
    }


def run_candidate(
    config_path: str | Path,
    symbol: str,
    model: str,
    device: str | None = None,
    n_trials: int | None = None,
    run_controls: bool = True,
) -> dict:
    """Run selection, tuning, expanding validation, test, and history refit."""
    cfg = load_config(config_path)
    adapter = adapter_for(model, cfg, device)
    data = _data(cfg, symbol)
    seed = int(cfg.get("seed", 42))
    lam = float(cfg["preprocessing"].get("sample_weight_lambda", 0.01))
    base_params = _base_params(cfg, model)
    pool, candidate_features = _candidate_features(cfg, model, symbol)
    min_features = int(
        cfg["comparison"].get("min_features_by_pool", {}).get(
            pool, cfg["comparison"].get("min_features", 3)
        )
    )
    if model == "logreg":
        selection, params, folds, study = select_logreg_specification(
            adapter,
            cfg,
            data,
            candidate_features,
            min_features,
        )
        features = list(selection["selected_features"])
    else:
        selector = inner_split(
            data["train"],
            float(cfg["comparison"].get("inner_valid_fraction", 0.15)),
        )
        selection = backward_select(
            adapter,
            data["X"].iloc[selector.train].loc[:, candidate_features],
            data["y"][selector.train],
            _weights(data, selector.train, lam),
            data["X"].iloc[selector.valid].loc[:, candidate_features],
            data["y"][selector.valid],
            base_params,
            seed,
            min_features,
        )
        features = list(selection["selected_features"])
        trials = int(
            n_trials
            if n_trials is not None
            else cfg["comparison"].get("n_trials", 50)
        )
        params, study = tune_parameters(
            adapter, data, selector, features, base_params, lam, seed, trials
        )
        folds = evaluate_expanding(adapter, cfg, data, features, params)
    controls = evaluate_controls(adapter, cfg, data, features, params) if run_controls else {}

    development = data["development"]
    test_indices = data["test"]
    X = data["X"].loc[:, features]
    seeds = list(cfg.get("ensemble", {}).get("seeds", [seed]))[: adapter.ensemble_size]
    development_matrix = X.iloc[development].to_numpy(dtype="float64", copy=True)
    if getattr(adapter, "training_score_quantile", False):
        decision = {"epochs": None}
        development_states = [
            adapter.fit_full(
                development_matrix,
                data["y"][development],
                _weights(data, development, lam),
                params,
                member_seed,
            )
            for member_seed in seeds
        ]
        development_score = np.mean(
            [
                adapter.predict_proba(state, development_matrix)
                for state in development_states
            ],
            axis=0,
        )
        threshold = float(
            np.quantile(
                development_score,
                float(cfg["evaluation"].get("training_score_quantile", 0.5)),
            )
        )
    else:
        final_inner = inner_split(
            development,
            float(cfg["comparison"].get("inner_valid_fraction", 0.15)),
        )
        decision = adapter.fit_decision(
            X.iloc[final_inner.train].to_numpy(dtype="float64", copy=True),
            data["y"][final_inner.train],
            _weights(data, final_inner.train, lam),
            X.iloc[final_inner.valid].to_numpy(dtype="float64", copy=True),
            data["y"][final_inner.valid],
            params,
            seed,
        )
        threshold = select_threshold(
            data["y"][final_inner.valid],
            decision["valid_proba"],
            _threshold_grid(cfg),
        )["threshold"]
        development_states = [
            adapter.fit_full(
                development_matrix,
                data["y"][development],
                _weights(data, development, lam),
                params,
                member_seed,
                epochs=decision.get("epochs"),
            )
            for member_seed in seeds
        ]
    test_probability = np.mean(
        [
            adapter.predict_proba(
                state, X.iloc[test_indices].to_numpy(dtype="float64", copy=True)
            )
            for state in development_states
        ],
        axis=0,
    )
    test_metrics = evaluate(data["y"][test_indices], test_probability, threshold)

    metadata = {
        "symbol": symbol,
        "model": model,
        "target": configured_target(cfg),
        "feature_cutoff": "16:00 Asia/Bangkok; bars through 15:30",
        "features": features,
        "params": params,
        "threshold": float(threshold),
        "threshold_method": (
            "median_training_score_from_same_fitted_model"
            if getattr(adapter, "training_score_quantile", False)
            else "inner_chronological_validation_sweep"
        ),
        "seeds": seeds,
        "sample_weight": f"abs(target_return) * exp(-{lam} * age_days)",
        "loss": (
            "weighted_focal_gamma_2"
            if model == "mlp"
            else "weighted_logistic"
            if model == "logreg"
            else "weighted_binary_log_loss"
        ),
        "labeled_prediction_start": str(data["prediction_dates"].iloc[0].date()),
        "labeled_prediction_end": str(data["prediction_dates"].iloc[-1].date()),
        "outcome_start": str(data["dates"].iloc[0].date()),
        "outcome_end": str(data["dates"].iloc[-1].date()),
        "n_labeled": int(len(data["y"])),
        "latest_inference_date": str(data["assembled"].latest_prediction_date.date()),
        "config_hash": config_hash(cfg),
        "evaluation_protocol": (
            "70_train_15_validation_15_historical_test_with_8_development_folds"
        ),
        "development_fold_count": len(data["folds"]),
        "development_outcome_end": str(data["dates"].iloc[development[-1]].date()),
        "test_outcome_start": str(data["dates"].iloc[test_indices[0]].date()),
        "test_outcome_end": str(data["dates"].iloc[test_indices[-1]].date()),
        "historical_test_previously_exposed_by_smoke_run": True,
        "untouched_test_available": False,
        "deployment_status": "paper_trade_only",
    }
    artifact_dir = Path(cfg["outputs"]["artifacts_dir"])
    development_bundle_path = adapter.save(
        development_states,
        metadata,
        artifact_dir / f"{symbol}_{model}_development.joblib",
    )
    all_indices = production_indices(data)
    all_matrix = X.iloc[all_indices].to_numpy(dtype="float64", copy=True)
    production_states = [
        adapter.fit_full(
            all_matrix,
            data["y"][all_indices],
            _weights(data, all_indices, lam),
            params,
            member_seed,
            epochs=decision.get("epochs"),
        )
        for member_seed in seeds
    ]
    if getattr(adapter, "training_score_quantile", False):
        production_score = np.mean(
            [adapter.predict_proba(state, all_matrix) for state in production_states],
            axis=0,
        )
        production_threshold = float(
            np.quantile(
                production_score,
                float(cfg["evaluation"].get("training_score_quantile", 0.5)),
            )
        )
    else:
        production_threshold = float(threshold)
    production_metadata = {
        **metadata,
        "threshold": production_threshold,
        "threshold_reference": "resolved_history_before_inference_date",
        "fitted_outcome_end": str(data["dates"].iloc[all_indices].max().date()),
        "n_fitted": int(len(all_indices)),
    }
    bundle_path = adapter.save(
        production_states,
        production_metadata,
        artifact_dir / f"{symbol}_{model}_all_history.joblib",
    )
    record = {
        **metadata,
        "created_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "selection": selection,
        "study": study,
        "folds": folds,
        "controls": controls,
        "test_metrics": test_metrics,
        "test_baselines": test_baselines(data),
        "development_bundle_path": str(development_bundle_path),
        "production_bundle_path": str(bundle_path),
        "production_threshold": production_threshold,
        "bundle_path": str(bundle_path),
    }
    reports_dir = Path(cfg["outputs"]["reports_dir"])
    _write_json(reports_dir / f"comparison_{symbol}_{model}.json", record)
    return record


def choose_winners(records: list[dict]) -> dict[str, str]:
    """Choose by worst validation window, mean, stability, then simplicity."""
    winners = {}
    for symbol in sorted({record["symbol"] for record in records}):
        candidates = []
        for record in records:
            if record["symbol"] != symbol:
                continue
            scores = [float(fold["balanced_accuracy"]) for fold in record["folds"]]
            candidates.append(
                (
                    -float(np.min(scores)),
                    -float(np.mean(scores)),
                    float(np.std(scores)),
                    SIMPLICITY[record["model"]],
                    record["model"],
                )
            )
        winners[symbol] = min(candidates)[4]
    return winners


def deployment_gates(records: list[dict], winners: dict[str, str]) -> dict[str, dict]:
    """Gate paper-trading signals without allowing test scores to choose models."""
    by_key = {(record["symbol"], record["model"]): record for record in records}
    gates = {}
    for symbol, model in winners.items():
        record = by_key[(symbol, model)]
        development_scores = [
            float(fold["balanced_accuracy"]) for fold in record["folds"]
        ]
        test_score = float(record["test_metrics"]["balanced_accuracy"])
        baseline_score = float(
            record["test_baselines"]["development_majority"]["metrics"][
                "balanced_accuracy"
            ]
        )
        development_consistent = bool(min(development_scores) > 0.5)
        descriptive_test_pass = bool(test_score > baseline_score)
        paper_trade_eligible = development_consistent and descriptive_test_pass
        reasons = []
        if not development_consistent:
            reasons.append("at_least_one_development_window_not_above_0.50")
        if not descriptive_test_pass:
            reasons.append("descriptive_historical_test_not_above_baseline")
        if paper_trade_eligible:
            reasons.append("requires_unseen_forward_and_cost_validation")
        gates[symbol] = {
            "model": model,
            "development_worst_balanced_accuracy": min(development_scores),
            "development_mean_balanced_accuracy": float(np.mean(development_scores)),
            "descriptive_test_balanced_accuracy": test_score,
            "descriptive_test_baseline": baseline_score,
            "paper_trade_eligible": paper_trade_eligible,
            "signal_status": (
                "paper_trade_candidate" if paper_trade_eligible else "no_trade"
            ),
            "eligible_for_live_orders": False,
            "reasons": reasons,
        }
    return gates


def write_combined_report(records: list[dict], path: str | Path) -> Path:
    targets = {record.get("target", NEXT_SESSION_TARGET) for record in records}
    if len(targets) != 1:
        raise ValueError("combined report requires exactly one target definition")
    target_name = targets.pop()
    configured_target({"target": {"name": target_name}})
    same_day = target_name == SAME_DAY_TARGET
    next_open_close = target_name == NEXT_SESSION_OPEN_CLOSE_TARGET
    path = Path(path)
    winners = choose_winners(records)
    rows = []
    for record in records:
        scores = [float(fold["balanced_accuracy"]) for fold in record["folds"]]
        rows.append(
            {
                "symbol": record["symbol"],
                "model": record["model"],
                "winner": winners[record["symbol"]] == record["model"],
                "worst_balanced_accuracy": float(np.min(scores)),
                "mean_balanced_accuracy": float(np.mean(scores)),
                "std_balanced_accuracy": float(np.std(scores)),
                "mean_accuracy": float(np.mean([fold["accuracy"] for fold in record["folds"]])),
                "mean_f1_up": float(np.mean([fold["f1_up"] for fold in record["folds"]])),
                "mean_roc_auc": float(
                    np.mean(
                        [
                            fold["roc_auc"]
                            for fold in record["folds"]
                            if fold.get("roc_auc") is not None
                        ]
                    )
                ),
                "test_balanced_accuracy": float(record["test_metrics"]["balanced_accuracy"]),
                "test_accuracy": float(record["test_metrics"]["accuracy"]),
                "test_f1_up": float(record["test_metrics"]["f1_up"]),
                "features": list(record["features"]),
            }
        )
    rows.sort(
        key=lambda row: (
            row["symbol"],
            -row["worst_balanced_accuracy"],
            -row["mean_balanced_accuracy"],
            row["std_balanced_accuracy"],
            SIMPLICITY[row["model"]],
        )
    )
    lines = [
        "# Task 2 Same-Day Open-to-Close Expanding-Window Comparison" if same_day else "# Task 2 Next-Session Open-to-Close Expanding-Window Comparison" if next_open_close else "# Task 2 Next-Session Expanding-Window Comparison",
        "",
        ("Up means the same trading session's final close is strictly greater than its opening price. "
         if same_day else "Up means the next trading session's final close is strictly greater than that next session's own opening price. "
         if next_open_close else "Up means the next trading session's final close is strictly greater than the current session's final close. ")
        + "Features use only bars through 15:30 for a 16:00 prediction; ties are Not Up.",
        "",
        "The protocol retains the chronological 70% train, 15% validation, and 15% historical test split by outcome date. Feature selection, tuning, calibration, and winner selection use only the first 85% development period through eight purged expanding windows; the initial prefix is 55% of development and the remaining rows form eight disjoint outer blocks. The final 15% is scored only after each specification is frozen.",
        "",
        "The historical test period was already exposed and is descriptive, not pristine. Production bundles are refitted separately using only outcomes dated before the inference day; its final outcome cannot enter fitting or threshold calibration.",
        "",
        "Training uses the same weighting and loss strategy as v3: absolute target-aligned return times exponential recency decay; weighted focal loss (gamma 2) for MLP, weighted logistic loss for Logistic Regression, and weighted binary log loss for HistGradientBoosting. Validation and test metrics are unweighted.",
        "",
        "MLP and HistGradientBoosting retain 50-trial Optuna tuning on their original v3 feature pool. Logistic Regression uses a per-symbol official-close/peer pool, exhaustive Standard-versus-Quantile scaling and C tuning, and backward elimination. Its threshold is the median training score from the same fitted model, avoiding threshold transfer across refits.",
        "",
        "| Symbol | Development winner | Model | Worst development BA | Mean development BA | Std | Mean AUC | Development accuracy | Development F1-Up | Test BA | Test accuracy | Test F1-Up | Selected features |",
        "|---|:---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|",
    ]
    for row in rows:
        lines.append(
            f"| {row['symbol']} | {'yes' if row['winner'] else ''} | {row['model']} | "
            f"{row['worst_balanced_accuracy']:.4f} | "
            f"{row['mean_balanced_accuracy']:.4f} | {row['std_balanced_accuracy']:.4f} | "
            f"{row['mean_roc_auc']:.4f} | "
            f"{row['mean_accuracy']:.4f} | {row['mean_f1_up']:.4f} | "
            f"{row['test_balanced_accuracy']:.4f} | {row['test_accuracy']:.4f} | "
            f"{row['test_f1_up']:.4f} | "
            f"{', '.join(row['features'])} |"
        )
    lines.extend(
        [
            "",
            "## Fold evidence",
            "",
            "| Symbol | Model | Fold | Training outcomes | Validation outcomes | Threshold | Balanced accuracy | ROC AUC | Accuracy | F1-Up |",
            "|---|---|---:|---|---|---:|---:|---:|---:|---:|",
        ]
    )
    for record in sorted(records, key=lambda item: (item["symbol"], item["model"])):
        for fold in record["folds"]:
            lines.append(
                f"| {record['symbol']} | {record['model']} | {fold['fold']} | "
                f"{fold['train_outcome_start']} to {fold['train_outcome_end']} ({fold['n_train']}) | "
                f"{fold['valid_outcome_start']} to {fold['valid_outcome_end']} ({fold['n_valid']}) | "
                f"{fold['threshold']:.6f} | {fold['balanced_accuracy']:.4f} | "
                f"{fold.get('roc_auc', float('nan')):.4f} | "
                f"{fold['accuracy']:.4f} | {fold['f1_up']:.4f} |"
            )
    lines.extend(
        [
            "",
            "## Fixed historical test",
            "",
            "All candidates retain their development-selected features, parameters, thresholds, and epoch counts. Test rankings are descriptive and do not replace development winners.",
            "",
            "| Symbol | Development winner | Model | Test outcomes | Threshold | Balanced accuracy | Accuracy | Macro-F1 | F1-Up | TN/FP/FN/TP |",
            "|---|:---:|---|---|---:|---:|---:|---:|---:|---|",
        ]
    )
    for record in sorted(records, key=lambda item: (item["symbol"], item["model"])):
        metrics = record["test_metrics"]
        matrix = metrics["confusion_matrix"]
        lines.append(
            f"| {record['symbol']} | {'yes' if winners[record['symbol']] == record['model'] else ''} | "
            f"{record['model']} | {record['test_outcome_start']} to {record['test_outcome_end']} "
            f"({metrics['n_samples']}) | {record['threshold']:.2f} | "
            f"{metrics['balanced_accuracy']:.4f} | {metrics['accuracy']:.4f} | "
            f"{metrics['f1_macro']:.4f} | {metrics['f1_up']:.4f} | "
            f"{matrix[0][0]}/{matrix[0][1]}/{matrix[1][0]}/{matrix[1][1]} |"
        )
    lines.extend(
        [
            "",
            "## Historical-test baseline",
            "",
            "The baseline predicts the majority class observed in train plus validation; no test label is used to choose it.",
            "",
            "| Symbol | Development winner | Winner test BA | Development-majority class | Baseline test BA | Winner beats baseline |",
            "|---|---|---:|---|---:|:---:|",
        ]
    )
    by_key = {(record["symbol"], record["model"]): record for record in records}
    for symbol in sorted(winners):
        winner = by_key[(symbol, winners[symbol])]
        baseline = winner["test_baselines"]["development_majority"]
        winner_score = float(winner["test_metrics"]["balanced_accuracy"])
        baseline_score = float(baseline["metrics"]["balanced_accuracy"])
        lines.append(
            f"| {symbol} | {winner['model']} | {winner_score:.4f} | "
            f"{baseline['class']} | {baseline_score:.4f} | "
            f"{'yes' if winner_score > baseline_score else 'no'} |"
        )
    gates = deployment_gates(records, winners)
    lines.extend(
        [
            "",
            "## Deployment gate",
            "",
            "The test period was previously exposed, so passing this gate permits paper trading only. No model is eligible for automatic live orders until it passes genuinely unseen forward data and transaction-cost/slippage checks.",
            "",
            "| Symbol | Winner | Worst development BA | Test BA | Status | Live orders |",
            "|---|---|---:|---:|---|:---:|",
        ]
    )
    for symbol in sorted(gates):
        gate = gates[symbol]
        lines.append(
            f"| {symbol} | {gate['model']} | "
            f"{gate['development_worst_balanced_accuracy']:.4f} | "
            f"{gate['descriptive_test_balanced_accuracy']:.4f} | "
            f"{gate['signal_status']} | no |"
        )
    lines.extend(
        [
            "",
            "## Diagnostics and intraday ablations",
            "",
            "| Symbol | Model | Diagnostic | Mean balanced accuracy | Change from primary |",
            "|---|---|---|---:|---:|",
        ]
    )
    primary = {
        (row["symbol"], row["model"]): row["mean_balanced_accuracy"] for row in rows
    }
    for record in sorted(records, key=lambda item: (item["symbol"], item["model"])):
        baseline = primary[(record["symbol"], record["model"])]
        for name, result in record.get("controls", {}).items():
            if isinstance(result, list):
                score = float(np.mean([fold["balanced_accuracy"] for fold in result]))
                lines.append(
                    f"| {record['symbol']} | {record['model']} | {name} | "
                    f"{score:.4f} | {score - baseline:+.4f} |"
                )
            else:
                lines.append(
                    f"| {record['symbol']} | {record['model']} | {name} | unavailable | unavailable |"
                )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    with path.with_suffix(".csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        for row in rows:
            writer.writerow({**row, "features": ",".join(row["features"])})
    return path
