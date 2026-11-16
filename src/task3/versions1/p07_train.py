"""Phase 7: train Task 3 candidates and record every experiment.

Phase 7 reads only the passing Phase 5 training feature artifact plus Phase 4
baseline and Phase 6 preprocessing evidence.  Feature bundles are screened with
Ridge on the frozen train folds, then four model families are compared on the
selected bundle.  External validation and test values remain unopened.

Run from the repository root::

    python -m src.task3.versions1.p07_train
"""

from __future__ import annotations

import argparse
import io
import json
import logging
import warnings
from collections.abc import Mapping, Sequence
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
from sklearn.base import RegressorMixin
from sklearn.ensemble import GradientBoostingRegressor, RandomForestRegressor
from sklearn.exceptions import ConvergenceWarning
from sklearn.linear_model import Ridge
from sklearn.neural_network import MLPRegressor
from sklearn.pipeline import Pipeline

from .p00_config import (
    Task3Config,
    build_arg_parser,
    config_from_args,
    configure_logging,
)
from .p04_baselines import (
    BASELINE_METRICS_FILENAME,
    BASELINE_PHASE,
    PARAMETERIZATION_FILENAME,
    regression_metrics,
)
from .p05_features import (
    CUTOFF_PROOF_FILENAME,
    FEATURE_BUNDLE_FILENAME,
    FEATURE_PHASE,
    FEATURE_REGISTRY_FILENAME,
    FEATURE_TRAIN_FILENAME,
    TEST_SEAL_FILENAME,
    feature_bundle_spec,
)
from .p06_preprocess import (
    FIT_SCOPE_PROOF_FILENAME,
    FROZEN_FOLDS,
    PREPROCESS_PHASE,
    PREPROCESSING_SPEC_FILENAME,
    assert_no_nan,
    build_pipeline,
)
from .utils import (
    MANIFEST_FILENAME,
    build_run_manifest,
    file_sha256,
    json_bytes,
    load_json,
    write_new,
    write_run_manifest,
)


EXPERIMENT_PHASE = "experiments"
PHASE_SLUG = "phase-7-training-and-experiment-tracking"
EXPERIMENT_LOG_FILENAME = "experiments.jsonl"
MODEL_CHECKSUMS_FILENAME = "model_checksums.json"
MODEL_DIRECTORY = "models"
OOF_DIRECTORY = "oof_predictions"

BUNDLE_ORDER = ("F0", "F1", "F2", "F3", "F4")
BUNDLE_SELECTION_MARGIN = 0.002
MODEL_FAMILIES = ("ridge", "random_forest", "gradient_boosting", "mlp")
STOCHASTIC_FAMILIES = frozenset(
    {"random_forest", "gradient_boosting", "mlp"}
)
SEED_COUNT = 3

DEFAULT_MODEL_PARAMETERS: dict[str, dict[str, Any]] = {
    "ridge": {"alpha": 1.0},
    "random_forest": {
        "n_estimators": 500,
        "max_depth": 8,
        "min_samples_leaf": 5,
        "max_features": 1.0,
        "bootstrap": True,
        "n_jobs": 1,
    },
    "gradient_boosting": {
        "n_estimators": 200,
        "learning_rate": 0.05,
        "max_depth": 2,
        "min_samples_leaf": 5,
        "loss": "squared_error",
    },
    "mlp": {
        "hidden_layer_sizes": (32,),
        "alpha": 1e-3,
        "learning_rate_init": 1e-3,
        "activation": "relu",
        "solver": "adam",
        "max_iter": 1000,
        "tol": 1e-4,
        "early_stopping": False,
    },
}


class TrainingError(ValueError):
    """Raised when Phase 7 inputs or training violate the frozen protocol."""


def candidate_seeds(model_family: str, base_seed: int) -> list[int]:
    """Return the frozen seed list for one candidate family."""
    if model_family not in MODEL_FAMILIES:
        raise TrainingError(f"Unknown model family: {model_family!r}")
    if model_family == "ridge":
        return [base_seed]
    return [base_seed + offset for offset in range(SEED_COUNT)]


def build_estimator(model_family: str, seed: int) -> RegressorMixin:
    """Build the first frozen Phase 8 configuration for a Phase 7 candidate."""
    if model_family not in MODEL_FAMILIES:
        raise TrainingError(f"Unknown model family: {model_family!r}")
    parameters = dict(DEFAULT_MODEL_PARAMETERS[model_family])
    if model_family == "ridge":
        return Ridge(**parameters)
    parameters["random_state"] = seed
    if model_family == "random_forest":
        return RandomForestRegressor(**parameters)
    if model_family == "gradient_boosting":
        return GradientBoostingRegressor(**parameters)
    return MLPRegressor(**parameters)


def select_feature_bundle(
    median_skill_by_bundle: Mapping[str, float],
) -> dict[str, Any]:
    """Select the simplest bundle within the frozen margin of the best score."""
    if set(median_skill_by_bundle) != set(BUNDLE_ORDER):
        raise TrainingError("Bundle screening must contain exactly F0 through F4")
    scores = {bundle: float(median_skill_by_bundle[bundle]) for bundle in BUNDLE_ORDER}
    if not all(np.isfinite(score) for score in scores.values()):
        raise TrainingError("Bundle screening scores must be finite")
    best_bundle = max(BUNDLE_ORDER, key=lambda bundle: scores[bundle])
    best_score = scores[best_bundle]
    eligible = [
        bundle
        for bundle in BUNDLE_ORDER
        if best_score - scores[bundle] < BUNDLE_SELECTION_MARGIN
    ]
    selected = eligible[0]
    return {
        "selected_bundle": selected,
        "best_scoring_bundle": best_bundle,
        "selection_margin": BUNDLE_SELECTION_MARGIN,
        "median_fold_skill_by_bundle": scores,
        "eligible_bundles_in_simplicity_order": eligible,
        "selection_rule": (
            "Highest median train-fold skill; choose the simplest cumulative bundle "
            "when its score is less than 0.002 below the best score."
        ),
    }


def _date_window(frame: pd.DataFrame, *, start: date, end: date) -> pd.DataFrame:
    return frame.loc[
        (frame["trade_date"] >= start) & (frame["trade_date"] <= end)
    ].copy().reset_index(drop=True)


def fold_partitions(
    frame: pd.DataFrame,
) -> list[tuple[Mapping[str, Any], pd.DataFrame, pd.DataFrame]]:
    """Materialize the five frozen expanding train/validation fold partitions."""
    if "trade_date" not in frame:
        raise TrainingError("Fold input is missing trade_date")
    prepared = frame.copy()
    prepared["trade_date"] = pd.to_datetime(prepared["trade_date"]).dt.date
    partitions = []
    for fold in FROZEN_FOLDS:
        fold_train = _date_window(
            prepared,
            start=fold["train_start"],
            end=fold["train_end"],
        )
        fold_validation = _date_window(
            prepared,
            start=fold["validation_start"],
            end=fold["validation_end"],
        )
        if fold_train.empty or fold_validation.empty:
            raise TrainingError(f"Frozen fold {fold['fold']} contains an empty partition")
        if fold_train["trade_date"].max() >= fold_validation["trade_date"].min():
            raise TrainingError(f"Frozen fold {fold['fold']} is not chronological")
        partitions.append((fold, fold_train, fold_validation))
    return partitions


def _latest_phase_dir(output_root: Path, phase: str) -> Path:
    candidates = sorted(
        directory
        for directory in (output_root / phase).glob("*")
        if (directory / MANIFEST_FILENAME).is_file()
    )
    if not candidates:
        raise FileNotFoundError(f"No {phase} run found under {output_root}")
    return candidates[-1]


def _verified_output(
    directory: Path,
    manifest: Mapping[str, Any],
    filename: str,
) -> tuple[Path, str]:
    path = directory / filename
    checksum = file_sha256(path)
    if manifest.get("outputs", {}).get(filename) != checksum:
        raise TrainingError(f"Artifact checksum mismatch: {path}")
    return path, checksum


def _load_training_inputs(
    config: Task3Config,
    *,
    features_dir: Path,
    preprocess_dir: Path,
    baseline_dir: Path,
) -> tuple[
    pd.DataFrame,
    list[dict[str, Any]],
    dict[str, list[str]],
    dict[str, Any],
    dict[str, str],
    dict[str, Any],
]:
    """Load only Phase 7-permitted values and verify upstream lineage."""
    inputs: dict[str, str] = {}

    feature_manifest_path = features_dir / MANIFEST_FILENAME
    feature_manifest = load_json(feature_manifest_path)
    if feature_manifest.get("status") != "PASS":
        raise TrainingError("Phase 7 requires a passing Phase 5 manifest")
    if (
        feature_manifest.get("test_values_used") is not False
        or feature_manifest.get("test_features_materialized") is not False
    ):
        raise TrainingError("Phase 5 manifest does not preserve the test seal")
    inputs[str(feature_manifest_path)] = file_sha256(feature_manifest_path)
    feature_paths: dict[str, Path] = {}
    for filename in (
        FEATURE_REGISTRY_FILENAME,
        FEATURE_BUNDLE_FILENAME,
        FEATURE_TRAIN_FILENAME,
        CUTOFF_PROOF_FILENAME,
        TEST_SEAL_FILENAME,
    ):
        path, checksum = _verified_output(features_dir, feature_manifest, filename)
        feature_paths[filename] = path
        inputs[str(path)] = checksum

    registry_payload = load_json(feature_paths[FEATURE_REGISTRY_FILENAME])
    registry = registry_payload.get("features")
    if not isinstance(registry, list):
        raise TrainingError("Feature registry artifact has no feature list")
    bundle_payload = load_json(feature_paths[FEATURE_BUNDLE_FILENAME])
    bundles = bundle_payload.get("bundles")
    if bundles != feature_bundle_spec():
        raise TrainingError("Feature bundle artifact differs from the frozen F0-F4 spec")
    if bundle_payload.get("registry_sha256") != inputs[
        str(feature_paths[FEATURE_REGISTRY_FILENAME])
    ]:
        raise TrainingError("Feature bundle artifact is not linked to the registry")
    cutoff = load_json(feature_paths[CUTOFF_PROOF_FILENAME])
    if not cutoff.get("checks") or not all(cutoff["checks"].values()):
        raise TrainingError("Phase 5 cutoff proof contains a failed check")
    seal = load_json(feature_paths[TEST_SEAL_FILENAME])
    if (
        seal.get("test_values_used") is not False
        or seal.get("test_features_materialized") is not False
    ):
        raise TrainingError("Phase 5 test-seal attestation failed")

    preprocess_manifest_path = preprocess_dir / MANIFEST_FILENAME
    preprocess_manifest = load_json(preprocess_manifest_path)
    if preprocess_manifest.get("status") != "PASS":
        raise TrainingError("Phase 7 requires a passing Phase 6 manifest")
    if preprocess_manifest.get("test_values_used") is not False:
        raise TrainingError("Phase 6 manifest does not preserve the test seal")
    inputs[str(preprocess_manifest_path)] = file_sha256(preprocess_manifest_path)
    preprocess_path, preprocess_sha = _verified_output(
        preprocess_dir,
        preprocess_manifest,
        PREPROCESSING_SPEC_FILENAME,
    )
    proof_path, proof_sha = _verified_output(
        preprocess_dir,
        preprocess_manifest,
        FIT_SCOPE_PROOF_FILENAME,
    )
    inputs[str(preprocess_path)] = preprocess_sha
    inputs[str(proof_path)] = proof_sha
    preprocess_spec = load_json(preprocess_path)
    fit_scope = load_json(proof_path)
    registry_sha = inputs[str(feature_paths[FEATURE_REGISTRY_FILENAME])]
    if preprocess_spec.get("feature_registry_sha256") != registry_sha:
        raise TrainingError("Phase 6 preprocessing spec uses a different registry")
    if (
        preprocess_spec.get("test_values_used") is not False
        or fit_scope.get("test_values_used") is not False
    ):
        raise TrainingError("Phase 6 preprocessing evidence does not preserve the test seal")

    baseline_manifest_path = baseline_dir / MANIFEST_FILENAME
    baseline_manifest = load_json(baseline_manifest_path)
    if baseline_manifest.get("status") != "PASS":
        raise TrainingError("Phase 7 requires a passing Phase 4 manifest")
    if baseline_manifest.get("test_values_used") is not False:
        raise TrainingError("Phase 4 manifest does not preserve the test seal")
    inputs[str(baseline_manifest_path)] = file_sha256(baseline_manifest_path)
    baseline_path, baseline_sha = _verified_output(
        baseline_dir,
        baseline_manifest,
        BASELINE_METRICS_FILENAME,
    )
    parameterization_path, parameterization_sha = _verified_output(
        baseline_dir,
        baseline_manifest,
        PARAMETERIZATION_FILENAME,
    )
    inputs[str(baseline_path)] = baseline_sha
    inputs[str(parameterization_path)] = parameterization_sha
    baseline_metrics = load_json(baseline_path)
    parameterization = load_json(parameterization_path)
    selected = parameterization.get("selected_parameterization_by_symbol", {})
    if set(selected) != set(config.symbols) or set(selected.values()) != {"delta"}:
        raise TrainingError("Phase 7 requires frozen delta parameterization for every symbol")

    train = pd.read_parquet(feature_paths[FEATURE_TRAIN_FILENAME])
    train["trade_date"] = pd.to_datetime(train["trade_date"]).dt.date
    feature_names = [str(item["name"]) for item in registry]
    required = {"symbol", "trade_date", "target_level", "target_delta", "close_prev"}
    missing = sorted(required - set(train.columns))
    if missing:
        raise TrainingError(f"Phase 5 train artifact is missing columns: {missing}")
    assert_no_nan(train, feature_names)
    numeric_required = ["target_level", "target_delta", "close_prev"]
    if not np.isfinite(train[numeric_required].to_numpy(dtype="float64")).all():
        raise TrainingError("Training targets contain non-finite values")
    if train.duplicated(["symbol", "trade_date"]).any():
        raise TrainingError("Training artifact contains duplicate symbol/date rows")
    if set(train["symbol"].astype(str).unique()) != set(config.symbols):
        raise TrainingError("Training artifact does not contain the configured symbols")
    train_end = config.evaluation_splits["train"]["end_date_exclusive"]
    if train["trade_date"].max() >= train_end:
        raise TrainingError("Phase 7 training artifact contains external valid or test rows")

    evidence = {
        "feature_registry_sha256": registry_sha,
        "preprocessing_spec_sha256": preprocess_sha,
        "mase_scale_by_symbol": baseline_metrics.get("mase_scale_by_symbol", {}),
        "canonical_naive_train_mae_by_symbol": {
            symbol: baseline_metrics.get("naive_mae_by_symbol_split", {})
            .get(symbol, {})
            .get("train")
            for symbol in config.symbols
        },
    }
    if set(evidence["mase_scale_by_symbol"]) != set(config.symbols):
        raise TrainingError("Phase 4 MASE scales are incomplete")
    return train, registry, bundles, evidence, inputs, preprocess_spec


def _registry_for_features(
    registry: Sequence[Mapping[str, Any]],
    feature_names: Sequence[str],
) -> list[dict[str, Any]]:
    by_name = {str(item["name"]): dict(item) for item in registry}
    missing = [name for name in feature_names if name not in by_name]
    if missing:
        raise TrainingError(f"Bundle references unregistered features: {missing}")
    return [by_name[name] for name in feature_names]


def _fit_with_warnings(
    pipeline: Pipeline,
    x: pd.DataFrame,
    y: pd.Series,
) -> list[dict[str, str]]:
    with warnings.catch_warnings(record=True) as captured:
        warnings.simplefilter("always")
        pipeline.fit(x, y)
    return [
        {"category": item.category.__name__, "message": str(item.message)}
        for item in captured
    ]


def _trial_hypothesis(stage: str, model_family: str, bundle: str) -> str:
    if stage == "bundle_screen":
        return (
            f"Test whether cumulative feature bundle {bundle} improves Ridge over "
            "the naive persistence baseline on frozen train folds."
        )
    return (
        f"Test whether the default {model_family} candidate captures stable delta "
        f"structure using the frozen {bundle} feature bundle."
    )


def _run_trial(
    *,
    frame: pd.DataFrame,
    registry: Sequence[Mapping[str, Any]],
    features: Sequence[str],
    bundle: str,
    symbol: str,
    stage: str,
    model_family: str,
    seed: int,
    sequence: int,
    parent_trial_id: str | None,
    mase_scale: float,
    canonical_naive_mae: float,
    config: Task3Config,
    feature_registry_sha256: str,
    preprocessing_spec_sha256: str,
) -> tuple[dict[str, Any], pd.DataFrame, Pipeline]:
    """Fit one model/seed on all frozen folds and return its OOF evidence."""
    trial_id = (
        f"trial-{sequence:03d}-{symbol.lower()}-{stage}-{bundle.lower()}-"
        f"{model_family}-seed-{seed}"
    )
    selected_registry = _registry_for_features(registry, features)
    oof_parts: list[pd.DataFrame] = []
    fold_metrics: list[dict[str, Any]] = []
    captured_warnings: list[dict[str, Any]] = []

    for fold, fold_train, fold_validation in fold_partitions(frame):
        estimator = build_estimator(model_family, seed)
        pipeline = build_pipeline(
            model_family,
            estimator,
            registry=selected_registry,
        )
        fit_warnings = _fit_with_warnings(
            pipeline,
            fold_train[list(features)],
            fold_train["target_delta"],
        )
        captured_warnings.extend(
            {**item, "scope": f"fold-{fold['fold']}"} for item in fit_warnings
        )
        predicted_delta = pipeline.predict(fold_validation[list(features)])
        predicted_close = fold_validation["close_prev"].to_numpy(dtype="float64") + np.asarray(
            predicted_delta,
            dtype="float64",
        )
        actual_close = fold_validation["target_level"].astype("float64")
        naive_close = fold_validation["close_prev"].astype("float64")
        naive_mae = float(np.abs(actual_close.to_numpy() - naive_close.to_numpy()).mean())
        metrics = regression_metrics(
            actual_close,
            pd.Series(predicted_close),
            scale=mase_scale,
            naive_mae=naive_mae,
        )
        fold_metrics.append(
            {
                "fold": int(fold["fold"]),
                "train_rows": int(len(fold_train)),
                "validation_rows": int(len(fold_validation)),
                "train_end": fold_train["trade_date"].max().isoformat(),
                "validation_start": fold_validation["trade_date"].min().isoformat(),
                "validation_end": fold_validation["trade_date"].max().isoformat(),
                "naive_mae": round(naive_mae, 8),
                **metrics,
            }
        )
        oof_parts.append(
            pd.DataFrame(
                {
                    "trial_id": trial_id,
                    "symbol": symbol,
                    "fold": int(fold["fold"]),
                    "trade_date": fold_validation["trade_date"].to_numpy(),
                    "actual_close": actual_close.to_numpy(dtype="float64"),
                    "close_prev": naive_close.to_numpy(dtype="float64"),
                    "actual_delta": fold_validation["target_delta"].to_numpy(
                        dtype="float64"
                    ),
                    "predicted_delta": np.asarray(predicted_delta, dtype="float64"),
                    "predicted_close": predicted_close,
                    "naive_close": naive_close.to_numpy(dtype="float64"),
                }
            )
        )

    oof = pd.concat(oof_parts, ignore_index=True).sort_values(
        ["trade_date", "fold"],
        kind="stable",
    )
    if oof.duplicated(["symbol", "trade_date"]).any():
        raise TrainingError(f"OOF predictions contain duplicate rows: {trial_id}")
    oof["absolute_error"] = np.abs(oof["actual_close"] - oof["predicted_close"])
    oof["naive_absolute_error"] = np.abs(oof["actual_close"] - oof["naive_close"])
    aggregate_naive_mae = float(oof["naive_absolute_error"].mean())
    aggregate_metrics = regression_metrics(
        oof["actual_close"],
        oof["predicted_close"],
        scale=mase_scale,
        naive_mae=aggregate_naive_mae,
    )
    fold_skills = [float(item["skill_score"]) for item in fold_metrics]

    final_estimator = build_estimator(model_family, seed)
    final_pipeline = build_pipeline(
        model_family,
        final_estimator,
        registry=selected_registry,
    )
    final_warnings = _fit_with_warnings(
        final_pipeline,
        frame[list(features)],
        frame["target_delta"],
    )
    captured_warnings.extend({**item, "scope": "full-train"} for item in final_warnings)
    convergence_failed = any(
        item["category"] == ConvergenceWarning.__name__ for item in captured_warnings
    )
    fitted_model = final_pipeline.named_steps["model"]
    valid_window = config.evaluation_splits["valid"]
    record = {
        "run_id": config.run_id,
        "trial_id": trial_id,
        "stage": stage,
        "hypothesis": _trial_hypothesis(stage, model_family, bundle),
        "trial_sequence": sequence,
        "parent_trial_id": parent_trial_id,
        "task": "task3",
        "symbol": symbol,
        "code_version": config.code_version,
        "feature_bundle": bundle,
        "features": list(features),
        "feature_registry_sha256": feature_registry_sha256,
        "preprocessing_spec_sha256": preprocessing_spec_sha256,
        "parameterization": "delta",
        "train_period": [
            frame["trade_date"].min().isoformat(),
            frame["trade_date"].max().isoformat(),
        ],
        "valid_period": [
            valid_window["start_date"].isoformat(),
            (valid_window["end_date_exclusive"] - timedelta(days=1)).isoformat(),
        ],
        "seed": seed,
        "model_family": model_family,
        "model": type(fitted_model).__name__,
        "hyperparameters": fitted_model.get_params(deep=False),
        "baseline_metrics": {
            "canonical_train_naive_mae": float(canonical_naive_mae),
            "mase_scale": float(mase_scale),
            "oof_naive_mae": round(aggregate_naive_mae, 8),
        },
        "candidate_metrics": {
            **aggregate_metrics,
            "median_fold_skill": round(float(np.median(fold_skills)), 8),
            "positive_fold_count": int(sum(skill > 0 for skill in fold_skills)),
            "fold_count": len(fold_metrics),
        },
        "fold_metrics": fold_metrics,
        "cv_boundaries": [
            {
                key: value.isoformat() if isinstance(value, date) else value
                for key, value in fold.items()
            }
            for fold in FROZEN_FOLDS
        ],
        "fit_status": "FAILED_CONVERGENCE" if convergence_failed else "PASS",
        "fit_warnings": captured_warnings,
        "oof_predictions_sha256": None,
        "model_sha256": None,
        "limitations": (
            "Train rolling-origin evidence only; external validation and test values "
            "were not read. Phase 7 does not tune hyperparameters or approve a "
            "production model."
        ),
    }
    return record, oof, final_pipeline


def _write_parquet_new(path: Path, frame: pd.DataFrame) -> None:
    buffer = io.BytesIO()
    frame.to_parquet(buffer, index=False)
    write_new(path, buffer.getvalue())


def _write_model_new(path: Path, pipeline: Pipeline) -> None:
    buffer = io.BytesIO()
    joblib.dump(pipeline, buffer, compress=3)
    write_new(path, buffer.getvalue())


def _persist_trial(
    output_dir: Path,
    record: dict[str, Any],
    oof: pd.DataFrame,
    pipeline: Pipeline,
) -> tuple[str, str]:
    filename = record["trial_id"]
    oof_relative = f"{OOF_DIRECTORY}/{filename}.parquet"
    model_relative = f"{MODEL_DIRECTORY}/{filename}.joblib"
    oof_path = output_dir / oof_relative
    model_path = output_dir / model_relative
    _write_parquet_new(oof_path, oof)
    _write_model_new(model_path, pipeline)
    oof_sha = file_sha256(oof_path)
    model_sha = file_sha256(model_path)
    record["oof_predictions_path"] = oof_relative
    record["oof_predictions_sha256"] = oof_sha
    record["model_path"] = model_relative
    record["model_sha256"] = model_sha
    return oof_sha, model_sha


def _add_stability_summaries(records: list[dict[str, Any]]) -> None:
    grouped: dict[tuple[str, str, str, str], list[dict[str, Any]]] = {}
    for record in records:
        key = (
            record["symbol"],
            record["stage"],
            record["feature_bundle"],
            record["model_family"],
        )
        grouped.setdefault(key, []).append(record)
    for group in grouped.values():
        skills = [float(item["candidate_metrics"]["median_fold_skill"]) for item in group]
        summary = {
            "seed_count": len(group),
            "mean_median_fold_skill": round(float(np.mean(skills)), 8),
            "std_median_fold_skill": round(float(np.std(skills)), 8),
            "all_fits_converged": all(item["fit_status"] == "PASS" for item in group),
        }
        for item in group:
            item["stability"] = summary


def run_experiments(
    config: Task3Config,
    logger: logging.Logger,
    *,
    features_dir: Path | None = None,
    preprocess_dir: Path | None = None,
    baseline_dir: Path | None = None,
) -> int:
    """Run the frozen Phase 7 bundle screen and initial model comparison."""
    started = datetime.now(UTC)
    resolved_features = features_dir or _latest_phase_dir(
        config.paths.output_root,
        FEATURE_PHASE,
    )
    resolved_preprocess = preprocess_dir or _latest_phase_dir(
        config.paths.output_root,
        PREPROCESS_PHASE,
    )
    resolved_baseline = baseline_dir or _latest_phase_dir(
        config.paths.output_root,
        BASELINE_PHASE,
    )
    train, registry, bundles, evidence, inputs, _ = _load_training_inputs(
        config,
        features_dir=resolved_features,
        preprocess_dir=resolved_preprocess,
        baseline_dir=resolved_baseline,
    )

    output_dir = config.output_dir(EXPERIMENT_PHASE)
    output_dir.mkdir(parents=True, exist_ok=False)
    (output_dir / MODEL_DIRECTORY).mkdir(exist_ok=False)
    (output_dir / OOF_DIRECTORY).mkdir(exist_ok=False)

    records: list[dict[str, Any]] = []
    model_checksums: dict[str, str] = {}
    oof_checksums: dict[str, str] = {}
    selections: dict[str, dict[str, Any]] = {}
    sequence = 0

    for symbol in sorted(config.symbols):
        symbol_train = train.loc[train["symbol"] == symbol].copy().reset_index(drop=True)
        bundle_scores: dict[str, float] = {}
        screen_trial_by_bundle: dict[str, str] = {}
        for bundle in BUNDLE_ORDER:
            sequence += 1
            record, oof, pipeline = _run_trial(
                frame=symbol_train,
                registry=registry,
                features=bundles[bundle],
                bundle=bundle,
                symbol=symbol,
                stage="bundle_screen",
                model_family="ridge",
                seed=config.seed,
                sequence=sequence,
                parent_trial_id=None,
                mase_scale=float(evidence["mase_scale_by_symbol"][symbol]),
                canonical_naive_mae=float(
                    evidence["canonical_naive_train_mae_by_symbol"][symbol]
                ),
                config=config,
                feature_registry_sha256=evidence["feature_registry_sha256"],
                preprocessing_spec_sha256=evidence["preprocessing_spec_sha256"],
            )
            oof_sha, model_sha = _persist_trial(output_dir, record, oof, pipeline)
            records.append(record)
            oof_checksums[record["oof_predictions_path"]] = oof_sha
            model_checksums[record["model_path"]] = model_sha
            bundle_scores[bundle] = float(
                record["candidate_metrics"]["median_fold_skill"]
            )
            screen_trial_by_bundle[bundle] = record["trial_id"]

        selection = select_feature_bundle(bundle_scores)
        selected_bundle = selection["selected_bundle"]
        selection["selected_trial_id"] = screen_trial_by_bundle[selected_bundle]
        selections[symbol] = selection

        for model_family in MODEL_FAMILIES:
            for seed in candidate_seeds(model_family, config.seed):
                sequence += 1
                record, oof, pipeline = _run_trial(
                    frame=symbol_train,
                    registry=registry,
                    features=bundles[selected_bundle],
                    bundle=selected_bundle,
                    symbol=symbol,
                    stage="initial_model_comparison",
                    model_family=model_family,
                    seed=seed,
                    sequence=sequence,
                    parent_trial_id=selection["selected_trial_id"],
                    mase_scale=float(evidence["mase_scale_by_symbol"][symbol]),
                    canonical_naive_mae=float(
                        evidence["canonical_naive_train_mae_by_symbol"][symbol]
                    ),
                    config=config,
                    feature_registry_sha256=evidence["feature_registry_sha256"],
                    preprocessing_spec_sha256=evidence["preprocessing_spec_sha256"],
                )
                oof_sha, model_sha = _persist_trial(output_dir, record, oof, pipeline)
                records.append(record)
                oof_checksums[record["oof_predictions_path"]] = oof_sha
                model_checksums[record["model_path"]] = model_sha

    _add_stability_summaries(records)
    log_payload = "".join(
        json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n"
        for record in records
    ).encode("utf-8")
    log_path = output_dir / EXPERIMENT_LOG_FILENAME
    write_new(log_path, log_payload)
    checksums_payload = {
        "phase": PHASE_SLUG,
        "models": model_checksums,
        "oof_predictions": oof_checksums,
    }
    checksums_path = output_dir / MODEL_CHECKSUMS_FILENAME
    write_new(checksums_path, json_bytes(checksums_payload))

    output_checksums = {
        EXPERIMENT_LOG_FILENAME: file_sha256(log_path),
        MODEL_CHECKSUMS_FILENAME: file_sha256(checksums_path),
        **model_checksums,
        **oof_checksums,
    }
    convergence_failures = [
        record["trial_id"] for record in records if record["fit_status"] != "PASS"
    ]
    manifest_status = "PASS_WITH_WARNINGS" if convergence_failures else "PASS"
    manifest_warnings = (
        [f"Convergence failed for {len(convergence_failures)} trial(s)."]
        if convergence_failures
        else []
    )
    manifest = build_run_manifest(
        run_id=config.run_id,
        phase=PHASE_SLUG,
        code_version=config.code_version,
        config_sha256=config.config_sha256,
        inputs={
            str(config.paths.config_path): config.config_sha256,
            str(config.paths.symbols_path): config.symbols_sha256,
            **inputs,
        },
        outputs=output_checksums,
        seed=config.seed,
        status=manifest_status,
        warnings=manifest_warnings,
        extra={
            "symbols": sorted(config.symbols),
            "parameterization": "delta",
            "trial_count": len(records),
            "bundle_screen_trial_count": sum(
                record["stage"] == "bundle_screen" for record in records
            ),
            "initial_model_trial_count": sum(
                record["stage"] == "initial_model_comparison" for record in records
            ),
            "selected_feature_bundle_by_symbol": {
                symbol: value["selected_bundle"] for symbol, value in selections.items()
            },
            "bundle_selection_evidence": selections,
            "convergence_failure_trial_ids": convergence_failures,
            "validation_access_ledger": {
                "phase4_canonical_aggregated_baseline_metrics_read": True,
                "phase7_external_validation_values_read": False,
                "phase7_test_values_read": False,
            },
            "external_validation_values_used": False,
            "test_values_used": False,
            "test_features_materialized": False,
        },
    )
    manifest_path = write_run_manifest(output_dir, manifest)
    elapsed = (datetime.now(UTC) - started).total_seconds()
    logger.info(
        "workload=%s status=%s trials=%s selected_bundles=%s manifest=%s elapsed_seconds=%.3f",
        EXPERIMENT_PHASE,
        manifest_status,
        len(records),
        {symbol: value["selected_bundle"] for symbol, value in selections.items()},
        manifest_path,
        elapsed,
    )
    print(log_path)
    return 0


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    """Parse shared Task 3 arguments plus explicit upstream artifact directories."""
    parser = build_arg_parser(__doc__ or "Task 3 training")
    parser.add_argument("--features-dir", type=Path, default=None)
    parser.add_argument("--preprocess-dir", type=Path, default=None)
    parser.add_argument("--baseline-dir", type=Path, default=None)
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    """Run Phase 7 training and experiment tracking."""
    args = parse_args(argv)
    config = config_from_args(args)
    logger = configure_logging(run_id=config.run_id, level=config.log_level)
    return run_experiments(
        config,
        logger,
        features_dir=args.features_dir,
        preprocess_dir=args.preprocess_dir,
        baseline_dir=args.baseline_dir,
    )


if __name__ == "__main__":
    raise SystemExit(main())
