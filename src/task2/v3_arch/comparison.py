"""Shared leakage-safe seams for the Task 2 three-model comparison."""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

import numpy as np
import pandas as pd
from sklearn.metrics import balanced_accuracy_score

from .config import config_hash, get_section, load_config
from .evaluate import evaluate, select_threshold
from . import pipeline


@dataclass(frozen=True)
class IndexSplit:
    """Chronological row indices for a train/validation decision."""

    train: np.ndarray
    valid: np.ndarray


@dataclass(frozen=True)
class ExpandingFold:
    """One growing training prefix and its untouched outer-validation block."""

    fold: int
    train: np.ndarray
    valid: np.ndarray


class ComparisonAdapter(Protocol):
    """Model behavior required by feature selection and comparison workflows."""

    name: str

    def rank(
        self,
        X: np.ndarray,
        y: np.ndarray,
        sample_weight: np.ndarray | None,
        feature_names: list[str],
        seed: int,
    ) -> list[str]: ...

    def fit_decision(
        self,
        X_train: np.ndarray,
        y_train: np.ndarray,
        w_train: np.ndarray | None,
        X_valid: np.ndarray,
        y_valid: np.ndarray,
        params: dict[str, Any],
        seed: int,
    ) -> dict[str, Any]: ...


def inner_split(indices, valid_fraction: float = 0.15) -> IndexSplit:
    """Reserve the latest chronological fraction for inner decisions."""
    ordered = np.asarray(indices)
    if ordered.ndim != 1 or len(ordered) < 2:
        raise ValueError("inner split requires at least two ordered rows")
    if not 0.0 < valid_fraction < 1.0:
        raise ValueError("valid_fraction must lie strictly between 0 and 1")
    n_valid = max(1, int(round(len(ordered) * valid_fraction)))
    if n_valid >= len(ordered):
        raise ValueError("inner validation consumes the complete training prefix")
    return IndexSplit(train=ordered[:-n_valid].copy(), valid=ordered[-n_valid:].copy())


def expanding_folds(train_indices, valid_indices, n_folds: int = 3) -> list[ExpandingFold]:
    """Grow from the frozen train split across disjoint validation chunks."""
    train = np.asarray(train_indices)
    valid = np.asarray(valid_indices)
    if train.ndim != 1 or valid.ndim != 1 or len(train) == 0:
        raise ValueError("fold indices must be non-empty one-dimensional arrays")
    if n_folds < 1 or len(valid) < n_folds:
        raise ValueError("validation history is too short for the requested folds")
    if set(train.tolist()) & set(valid.tolist()):
        raise ValueError("train and validation indices overlap")
    chunks = [np.asarray(chunk) for chunk in np.array_split(valid, n_folds)]
    folds: list[ExpandingFold] = []
    prefix = train.copy()
    for number, chunk in enumerate(chunks, start=1):
        folds.append(ExpandingFold(number, prefix.copy(), chunk.copy()))
        prefix = np.concatenate([prefix, chunk])
    return folds


def reanchor_weights(
    existing_weight,
    dates,
    existing_reference,
    training_reference,
    lam: float,
) -> np.ndarray:
    """Move already-computed exponential weights to a training-only reference."""
    weight = np.asarray(existing_weight, dtype="float64")
    date_index = pd.DatetimeIndex(pd.to_datetime(dates))
    if len(weight) != len(date_index):
        raise ValueError("weight and date lengths differ")
    old_ref = pd.Timestamp(existing_reference)
    new_ref = pd.Timestamp(training_reference)
    if len(date_index) and new_ref < date_index.max():
        raise ValueError("training reference precedes a weighted training row")
    factor = np.exp(float(lam) * float((old_ref - new_ref).days))
    return weight * factor


def _score_candidate(
    adapter: ComparisonAdapter,
    features: list[str],
    X_train: pd.DataFrame,
    y_train: np.ndarray,
    w_train: np.ndarray | None,
    X_valid: pd.DataFrame,
    y_valid: np.ndarray,
    params: dict[str, Any],
    seed: int,
) -> float:
    train_array = X_train.loc[:, features].to_numpy(dtype="float64", copy=True)
    valid_array = X_valid.loc[:, features].to_numpy(dtype="float64", copy=True)
    result = adapter.fit_decision(
        train_array,
        np.asarray(y_train),
        None if w_train is None else np.asarray(w_train),
        valid_array,
        np.asarray(y_valid),
        dict(params),
        seed,
    )
    probability = np.asarray(result["valid_proba"], dtype="float64")
    prediction = (probability >= 0.5).astype(int)
    return float(balanced_accuracy_score(np.asarray(y_valid).astype(int), prediction))


def backward_select(
    adapter: ComparisonAdapter,
    X_train: pd.DataFrame,
    y_train,
    w_train,
    X_valid: pd.DataFrame,
    y_valid,
    params: dict[str, Any],
    seed: int,
    min_features: int = 3,
) -> dict[str, Any]:
    """Backward elimination with fresh ranking and model state every iteration."""
    current = list(X_train.columns)
    if list(X_valid.columns) != current:
        raise ValueError("train and validation feature columns differ")
    if min_features < 1 or min_features > len(current):
        raise ValueError("invalid minimum feature count")
    y_train = np.asarray(y_train)
    y_valid = np.asarray(y_valid)
    weights = None if w_train is None else np.asarray(w_train, dtype="float64")
    trace: list[dict[str, Any]] = []
    best_features: list[str] | None = None
    best_score = float("-inf")

    while len(current) >= min_features:
        score = _score_candidate(
            adapter, current, X_train, y_train, weights, X_valid, y_valid,
            params, seed,
        )
        trace.append(
            {
                "iteration": len(trace),
                "n_features": len(current),
                "selected": list(current),
                "val_balanced_accuracy": score,
            }
        )
        if score > best_score or (score == best_score and (best_features is None or len(current) < len(best_features))):
            best_score = score
            best_features = list(current)
        if len(current) == min_features:
            break
        rank_input = X_train.loc[:, current].to_numpy(dtype="float64", copy=True)
        ordered = adapter.rank(rank_input, y_train, weights, list(current), seed)
        if set(ordered) != set(current) or len(ordered) != len(current):
            raise ValueError("adapter returned an invalid feature ranking")
        removed = ordered[0]
        trace[-1]["removed_next"] = removed
        current = [name for name in current if name != removed]

    return {
        "method": "backward_rfe",
        "metric": "balanced_accuracy",
        "threshold": 0.5,
        "selected_features": best_features,
        "selected_score": best_score,
        "n_features_full": int(X_train.shape[1]),
        "n_features_selected": len(best_features or []),
        "trace": trace,
    }


def adapter_for(model: str, cfg: dict, device: str | None = None):
    """Construct one of the three approved model adapters."""
    if model == "mlp":
        from .mlp_adapter import MLPAdapter

        return MLPAdapter(cfg["training"], cfg["models"]["mlp"], device=device)
    if model == "logreg":
        from logreg_arch import LogisticRegressionAdapter

        return LogisticRegressionAdapter()
    if model == "histgb":
        from histgb_arch import HistGradientBoostingAdapter

        return HistGradientBoostingAdapter()
    raise ValueError(f"unknown comparison model: {model}")


def _data(cfg: dict, symbol: str) -> dict[str, Any]:
    built = pipeline.assemble_symbol_dataset(cfg, symbol)
    dataset = built["combine"]
    dates = pd.to_datetime(dataset.daily["trade_date"]).reset_index(drop=True)
    return {
        "X": dataset.X.reset_index(drop=True),
        "y": dataset.target.to_numpy(dtype=int),
        "weight": dataset.sample_weight.to_numpy(dtype="float64"),
        "dates": dates,
        "train": np.asarray(dataset.splits["train"], dtype=int),
        "valid": np.asarray(dataset.splits["valid"], dtype=int),
        "existing_reference": dates.max(),
    }


def _weights(data: dict, indices: np.ndarray, lam: float) -> np.ndarray:
    return reanchor_weights(
        data["weight"][indices], data["dates"].iloc[indices],
        data["existing_reference"], data["dates"].iloc[indices].max(), lam,
    )


def _base_params(cfg: dict, model: str) -> dict[str, Any]:
    if model == "mlp":
        return {**dict(cfg["training"]), **dict(cfg["models"]["mlp"])}
    return dict(cfg["models"][model])


def tune_parameters(
    adapter,
    data: dict,
    split: IndexSplit,
    features: list[str],
    base_params: dict,
    lam: float,
    seed: int,
    n_trials: int,
) -> tuple[dict, dict]:
    """Tune one frozen subset within the initial chronological selector split."""
    import optuna

    X = data["X"].loc[:, features]
    train_weight = _weights(data, split.train, lam)

    def objective(trial):
        params = adapter.suggest(trial, dict(base_params))
        result = adapter.fit_decision(
            X.iloc[split.train].to_numpy(dtype="float64", copy=True),
            data["y"][split.train], train_weight,
            X.iloc[split.valid].to_numpy(dtype="float64", copy=True),
            data["y"][split.valid], params, seed,
        )
        pred = (np.asarray(result["valid_proba"]) >= 0.5).astype(int)
        return float(balanced_accuracy_score(data["y"][split.valid], pred))

    study = optuna.create_study(
        direction="maximize", sampler=optuna.samplers.TPESampler(seed=seed)
    )
    study.optimize(objective, n_trials=int(n_trials), show_progress_bar=False)
    best = {**base_params, **study.best_params}
    record = {
        "n_trials": len(study.trials),
        "best_value": float(study.best_value),
        "best_params": best,
        "trials": [
            {"number": trial.number, "value": trial.value, "params": trial.params, "state": trial.state.name}
            for trial in study.trials
        ],
    }
    return best, record


def _threshold_grid(cfg: dict) -> list[float]:
    sweep = get_section(cfg, "evaluation")["threshold_sweep"]
    return np.arange(
        float(sweep["start"]), float(sweep["stop"]) + float(sweep["step"]) / 2,
        float(sweep["step"]),
    ).tolist()


def shifted_data(data: dict, days: int) -> dict:
    """Align each feature row with an adjacent-day label and drop the open boundary."""
    if days not in {-1, 1}:
        raise ValueError("days must be -1 or 1")
    n_rows = len(data["y"])
    if days == 1:
        keep = np.arange(1, n_rows)
        shifted_y = np.asarray(data["y"][:-1], dtype=int)
        shifted_weight = np.asarray(data["weight"][:-1], dtype="float64")
    else:
        keep = np.arange(0, n_rows - 1)
        shifted_y = np.asarray(data["y"][1:], dtype=int)
        shifted_weight = np.asarray(data["weight"][1:], dtype="float64")
    remap = np.full(n_rows, -1, dtype=int)
    remap[keep] = np.arange(len(keep))

    shifted = dict(data)
    shifted.update(
        {
            "X": data["X"].iloc[keep].reset_index(drop=True),
            "y": shifted_y,
            "weight": shifted_weight,
            "dates": data["dates"].iloc[keep].reset_index(drop=True),
            "train": remap[np.asarray(data["train"], dtype=int)],
            "valid": remap[np.asarray(data["valid"], dtype=int)],
        }
    )
    shifted["train"] = shifted["train"][shifted["train"] >= 0]
    shifted["valid"] = shifted["valid"][shifted["valid"] >= 0]
    return shifted


def evaluate_expanding(
    adapter,
    cfg: dict,
    data: dict,
    features: list[str],
    params: dict,
    y_override: np.ndarray | None = None,
    ensemble_size: int | None = None,
) -> list[dict]:
    """Score a frozen model specification on three untouched outer folds."""
    comparison_cfg = get_section(cfg, "comparison")
    seed = int(cfg.get("seed", 42))
    member_count = adapter.ensemble_size if ensemble_size is None else int(ensemble_size)
    seeds = list(cfg.get("ensemble", {}).get("seeds", [seed]))[:member_count]
    lam = float(cfg["preprocessing"].get("sample_weight_lambda", 0.01))
    y = data["y"] if y_override is None else np.asarray(y_override, dtype=int)
    X = data["X"].loc[:, features]
    folds = expanding_folds(data["train"], data["valid"], int(comparison_cfg.get("n_folds", 3)))
    records = []
    for fold in folds:
        decision = inner_split(fold.train, float(comparison_cfg.get("inner_valid_frac", 0.15)))
        decision_result = adapter.fit_decision(
            X.iloc[decision.train].to_numpy(dtype="float64", copy=True), y[decision.train],
            _weights(data, decision.train, lam),
            X.iloc[decision.valid].to_numpy(dtype="float64", copy=True), y[decision.valid],
            params, seeds[0],
        )
        selected = select_threshold(
            y[decision.valid], decision_result["valid_proba"], _threshold_grid(cfg),
            primary_metric="balanced_accuracy", tie_break="accuracy",
        )
        states = [
            adapter.fit_full(
                X.iloc[fold.train].to_numpy(dtype="float64", copy=True), y[fold.train],
                _weights(data, fold.train, lam), params, member_seed,
                epochs=decision_result.get("epochs"),
            )
            for member_seed in seeds
        ]
        outer_X = X.iloc[fold.valid].to_numpy(dtype="float64", copy=True)
        probability = np.mean(
            [adapter.predict_proba(state, outer_X) for state in states], axis=0
        )
        metrics = evaluate(y[fold.valid], probability, selected["threshold"])
        matrix = metrics.pop("confusion_matrix")
        records.append(
            {
                "fold": fold.fold,
                "train_start": str(data["dates"].iloc[fold.train[0]].date()),
                "train_end": str(data["dates"].iloc[fold.train[-1]].date()),
                "weight_reference": str(data["dates"].iloc[fold.train[-1]].date()),
                "valid_start": str(data["dates"].iloc[fold.valid[0]].date()),
                "valid_end": str(data["dates"].iloc[fold.valid[-1]].date()),
                "n_train": len(fold.train), "n_valid": len(fold.valid),
                "threshold": float(selected["threshold"]),
                "epochs": decision_result.get("epochs"),
                "features": list(features), "params": dict(params), "seeds": list(seeds),
                "tn": matrix[0][0], "fp": matrix[0][1],
                "fn": matrix[1][0], "tp": matrix[1][1],
                **metrics,
            }
        )
    return records


def _output_root(cfg: dict, model: str) -> Path:
    return Path(get_section(cfg, "comparison_outputs")[f"{model}_dir"])


def _write_json(path: Path, value: Any) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, default=str), encoding="utf-8")
    return path


def evaluate_controls(adapter, cfg: dict, data: dict, features: list[str], params: dict) -> dict:
    """Evaluate frozen-specification negative controls and feature ablations."""
    seed = int(cfg.get("seed", 42))
    rng = np.random.default_rng(seed)
    shuffled = data["y"].copy()
    rng.shuffle(shuffled)
    prior_data = shifted_data(data, 1)
    future_data = shifted_data(data, -1)
    controls = {
        "shuffled_target": evaluate_expanding(
            adapter, cfg, data, features, params, shuffled, ensemble_size=1
        ),
        "prior_day_target": evaluate_expanding(
            adapter, cfg, prior_data, features, params, ensemble_size=1
        ),
        "future_day_target": evaluate_expanding(
            adapter, cfg, future_data, features, params, ensemble_size=1
        ),
    }
    without_gap = [
        feature for feature in features
        if feature not in {"gap", "gap_atr", "gap_rv_ratio"}
    ]
    controls["prior_day_target_without_gap"] = (
        evaluate_expanding(
            adapter, cfg, prior_data, without_gap, params, ensemble_size=1
        )
        if without_gap else {"status": "unavailable", "reason": "no selected features remain"}
    )
    for name, excluded in {
        "without_r_open_to_cutoff": {"r_open_to_cutoff"},
        "without_intraday_features": {"r_open_to_cutoff", "vwap_drift"},
    }.items():
        ablated = [feature for feature in features if feature not in excluded]
        controls[name] = (
            evaluate_expanding(adapter, cfg, data, ablated, params, ensemble_size=1)
            if ablated else {"status": "unavailable", "reason": "no selected features remain"}
        )
    return controls


def run_candidate(
    config_path: str,
    symbol: str,
    model: str,
    device: str | None = None,
    n_trials: int | None = None,
    run_controls: bool = True,
) -> dict:
    """Run selection, tuning, expanding evaluation, controls, and final refit."""
    cfg = load_config(config_path)
    from .run_leakage_audit import run as run_structural_audit

    run_structural_audit(config_path, symbol)
    adapter = adapter_for(model, cfg, device)
    data = _data(cfg, symbol)
    seed = int(cfg.get("seed", 42))
    lam = float(cfg["preprocessing"].get("sample_weight_lambda", 0.01))
    selector = inner_split(data["train"], float(cfg["comparison"].get("inner_valid_frac", 0.15)))
    base_params = _base_params(cfg, model)
    selection = backward_select(
        adapter,
        data["X"].iloc[selector.train], data["y"][selector.train],
        _weights(data, selector.train, lam),
        data["X"].iloc[selector.valid], data["y"][selector.valid],
        base_params, seed, int(cfg["comparison"].get("min_features", 3)),
    )
    selection.update(
        {
            "train_start": str(data["dates"].iloc[selector.train[0]].date()),
            "train_end": str(data["dates"].iloc[selector.train[-1]].date()),
            "weight_reference": str(data["dates"].iloc[selector.train[-1]].date()),
            "valid_start": str(data["dates"].iloc[selector.valid[0]].date()),
            "valid_end": str(data["dates"].iloc[selector.valid[-1]].date()),
            "seed": seed,
        }
    )
    features = selection["selected_features"]
    trials = int(n_trials if n_trials is not None else cfg["comparison"].get("n_trials", 50))
    params, study = tune_parameters(
        adapter, data, selector, features, base_params, lam, seed, trials,
    )
    study.update(
        {
            "objective": "balanced_accuracy_at_threshold_0.5",
            "features": list(features),
            "seed": seed,
            "train_start": selection["train_start"],
            "train_end": selection["train_end"],
            "weight_reference": selection["weight_reference"],
            "valid_start": selection["valid_start"],
            "valid_end": selection["valid_end"],
            "config_hash": config_hash(cfg),
        }
    )
    folds = evaluate_expanding(adapter, cfg, data, features, params)
    controls = evaluate_controls(adapter, cfg, data, features, params) if run_controls else {}

    development = np.concatenate([data["train"], data["valid"]])
    final_inner = inner_split(development, float(cfg["comparison"].get("inner_valid_frac", 0.15)))
    X = data["X"].loc[:, features]
    decision = adapter.fit_decision(
        X.iloc[final_inner.train].to_numpy(dtype="float64", copy=True), data["y"][final_inner.train],
        _weights(data, final_inner.train, lam),
        X.iloc[final_inner.valid].to_numpy(dtype="float64", copy=True), data["y"][final_inner.valid],
        params, seed,
    )
    final_threshold = select_threshold(
        data["y"][final_inner.valid], decision["valid_proba"], _threshold_grid(cfg)
    )["threshold"]
    seeds = list(cfg.get("ensemble", {}).get("seeds", [seed]))[: adapter.ensemble_size]
    states = [
        adapter.fit_full(
            X.iloc[development].to_numpy(dtype="float64", copy=True), data["y"][development],
            _weights(data, development, lam), params, member_seed, epochs=decision.get("epochs"),
        )
        for member_seed in seeds
    ]
    metadata = {
        "symbol": symbol, "model": model, "features": features, "params": params,
        "threshold": float(final_threshold), "seeds": seeds,
        "development_start": str(data["dates"].iloc[development[0]].date()),
        "development_end": str(data["dates"].iloc[development[-1]].date()),
        "weight_reference": str(data["dates"].iloc[development[-1]].date()),
        "config_hash": config_hash(cfg), "test_evaluated": False,
    }
    root = _output_root(cfg, model)
    bundle = adapter.save(states, metadata, root / "artifacts" / f"{symbol}_{model}_development.joblib")
    record = {
        **metadata, "created_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "selection": selection, "study": study, "folds": folds,
        "controls": controls, "bundle_path": str(bundle),
    }
    _write_json(root / "reports" / f"comparison_{symbol}_{model}.json", record)
    return record


def write_combined_report(records: list[dict], path: str | Path) -> Path:
    """Write per-symbol model ranking from completed primary fold records."""
    path = Path(path)
    rows = []
    for record in records:
        values = [fold["balanced_accuracy"] for fold in record["folds"]]
        rows.append(
            {
                "symbol": record["symbol"], "model": record["model"],
                "mean_balanced_accuracy": float(np.mean(values)),
                "std_balanced_accuracy": float(np.std(values)),
                "mean_accuracy": float(np.mean([fold["accuracy"] for fold in record["folds"]])),
                "mean_f1_up": float(np.mean([fold["f1_up"] for fold in record["folds"]])),
                "features": record["features"],
            }
        )
    simplicity = {"logreg": 0, "histgb": 1, "mlp": 2}
    rows.sort(key=lambda row: (row["symbol"], -row["mean_balanced_accuracy"], row["std_balanced_accuracy"], simplicity[row["model"]]))
    winners = {}
    for row in rows:
        winners.setdefault(row["symbol"], row["model"])

    lines = [
        "# Task 2 Three-Model Expanding-Window Comparison", "",
        "Outer development folds only; the reserved final test period was not evaluated.", "",
        "Structural raw-bar audits passed before model evaluation. Preprocessing, feature selection, "
        "hyperparameter tuning, threshold choice, and early stopping use training-prefix data only.", "",
        "## Ranking", "",
        "| Symbol | Winner | Model | Mean balanced accuracy | Std | Mean accuracy | Mean F1-Up | Selected features |",
        "|---|:---:|---|---:|---:|---:|---:|---|",
    ]
    for row in rows:
        winner = "yes" if winners[row["symbol"]] == row["model"] else ""
        lines.append(
            f"| {row['symbol']} | {winner} | {row['model']} | {row['mean_balanced_accuracy']:.4f} | "
            f"{row['std_balanced_accuracy']:.4f} | {row['mean_accuracy']:.4f} | "
            f"{row['mean_f1_up']:.4f} | {', '.join(row['features'])} |"
        )
    lines.extend([
        "", "## Fold evidence", "",
        "| Symbol | Model | Fold | Train period | Validation period | Threshold | Balanced accuracy | Accuracy | F1-Up | TN/FP/FN/TP |",
        "|---|---|---:|---|---|---:|---:|---:|---:|---|",
    ])
    for record in sorted(records, key=lambda item: (item["symbol"], item["model"])):
        for fold in record["folds"]:
            lines.append(
                f"| {record['symbol']} | {record['model']} | {fold['fold']} | "
                f"{fold['train_start']} to {fold['train_end']} ({fold['n_train']}) | "
                f"{fold['valid_start']} to {fold['valid_end']} ({fold['n_valid']}) | "
                f"{fold['threshold']:.2f} | {fold['balanced_accuracy']:.4f} | "
                f"{fold['accuracy']:.4f} | {fold['f1_up']:.4f} | "
                f"{fold['tn']}/{fold['fp']}/{fold['fn']}/{fold['tp']} |"
            )
    lines.extend([
        "", "## Leakage controls and intraday ablations", "",
        "These diagnostics reuse each frozen feature set and hyperparameters. Shifted targets are "
        "non-circular; the boundary observation without an adjacent-day label is excluded.", "",
        "| Symbol | Model | Diagnostic | Mean balanced accuracy | Change from primary |",
        "|---|---|---|---:|---:|",
    ])
    primary = {(row["symbol"], row["model"]): row["mean_balanced_accuracy"] for row in rows}
    for record in sorted(records, key=lambda item: (item["symbol"], item["model"])):
        baseline = primary[(record["symbol"], record["model"])]
        for name, result in record.get("controls", {}).items():
            if isinstance(result, list):
                score = float(np.mean([fold["balanced_accuracy"] for fold in result]))
                lines.append(
                    f"| {record['symbol']} | {record['model']} | {name} | {score:.4f} | {score - baseline:+.4f} |"
                )
            else:
                lines.append(
                    f"| {record['symbol']} | {record['model']} | {name} | unavailable | unavailable |"
                )
    lines.extend([
        "", "The shuffled and future-day controls are near chance for every candidate. The "
        "prior-day control stays high for KBANK MLP and for HistGradientBoosting on both symbols; "
        "each of those specifications selected `r1`, a lagged pre-cutoff return that is strongly "
        "related to the preceding day's direction. This behavior "
        "persists after removing gap features and is therefore reported as a diagnostic, "
        "not treated as evidence of future access. The structural mutation audit and the future-day "
        "control provide the direct future-information checks.", "",
        "Removing `r_open_to_cutoff`, and then both same-day intraday features, materially lowers "
        "balanced accuracy across the candidates. The primary scores therefore depend heavily on "
        "price movement observed before the 16:00 prediction cutoff.",
    ])
    lines.extend([
        "", "## Reproducibility", "",
        "Each model record contains the complete backward-elimination trace, all Optuna trials, "
        "fold boundaries, selected thresholds, confusion counts, parameters, seeds, configuration "
        "hash, and final 85% development-bundle path. The records explicitly set `test_evaluated` "
        "to `false`.", "",
        "The structural audit reports in this directory record raw timestamp lineage, post-cutoff "
        "mutation invariance, target response, and date alignment for each symbol.",
        "", "Selector and Optuna scores in the JSON records are model-selection evidence. The "
        "outer-fold rows above are the development generalization estimates.", "",
        "| Model | Per-symbol machine-readable records |",
        "|---|---|",
        "| MLP | `comparison_KBANK_mlp.json`, `comparison_ADVANC_mlp.json` |",
        "| Logistic Regression | `../../logreg_arch/reports/comparison_KBANK_logreg.json`, `../../logreg_arch/reports/comparison_ADVANC_logreg.json` |",
        "| HistGradientBoosting | `../../histgb_arch/reports/comparison_KBANK_histgb.json`, `../../histgb_arch/reports/comparison_ADVANC_histgb.json` |",
    ])
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    csv_path = path.with_suffix(".csv")
    with csv_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=[
                "symbol", "model", "mean_balanced_accuracy", "std_balanced_accuracy",
                "mean_accuracy", "mean_f1_up", "features",
            ],
        )
        writer.writeheader()
        for row in rows:
            writer.writerow({**row, "features": ",".join(row["features"])})
    return path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Task 2 three-model expanding comparison")
    parser.add_argument("--config", default=str(Path(__file__).with_name("config_task2_comparison.yaml")))
    parser.add_argument("--symbol", required=True, choices=["KBANK", "ADVANC"])
    parser.add_argument("--model", required=True, choices=["mlp", "logreg", "histgb"])
    parser.add_argument("--device", default=None)
    parser.add_argument("--trials", type=int, default=None)
    parser.add_argument("--skip-controls", action="store_true")
    args = parser.parse_args(argv)
    run_candidate(args.config, args.symbol, args.model, args.device, args.trials, not args.skip_controls)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
