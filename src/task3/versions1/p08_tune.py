"""Phase 8: tune Task 3 candidates and select a validation-confirmed model.

The search reuses the Phase 7 default configuration, evaluates the remaining
frozen configurations on train rolling-origin folds, freezes at most one
finalist per selected family, and only then reads external validation once.
Historical test values and test features remain sealed.

Run from the repository root::

    python -m src.task3.versions1.p08_tune
"""

from __future__ import annotations

import argparse
import copy
import io
import json
import logging
import math
import warnings
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from functools import cmp_to_key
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
from .p04_baselines import BASELINE_METRICS_FILENAME, BASELINE_PHASE, regression_metrics
from .p05_features import (
    FEATURE_PHASE,
    FEATURE_REGISTRY_FILENAME,
    FEATURE_VALID_FILENAME,
)
from .p06_preprocess import PREPROCESS_PHASE, assert_no_nan, build_pipeline
from .p07_train import (
    DEFAULT_MODEL_PARAMETERS,
    EXPERIMENT_LOG_FILENAME,
    EXPERIMENT_PHASE,
    MODEL_FAMILIES,
    _load_training_inputs,
    _registry_for_features,
    candidate_seeds,
    fold_partitions,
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


SELECTION_PHASE = "selection"
PHASE_SLUG = "phase-8-tuning-and-model-selection"
TUNING_REPORT_FILENAME = "tuning_report.json"
STABILITY_REPORT_FILENAME = "stability_report.json"
VALIDATION_LEDGER_FILENAME = "validation_access_ledger.json"
FINALIST_MANIFEST_FILENAME = "finalist_manifest.json"
SLICE_SPEC_FILENAME = "slice_spec.json"
SELECTED_MODEL_FILENAME = "selected_model.json"
MODEL_DIRECTORY = "models"
VALIDATION_PREDICTION_DIRECTORY = "validation_predictions"

FAMILY_SIMPLICITY_ORDER = ("ridge", "gradient_boosting", "random_forest", "mlp")
FAMILY_SELECTION_MARGIN = 0.002
CONFIGURATIONS_PER_FAMILY = 6
MAX_FAMILIES_PER_SYMBOL = 2
MAX_CONFIGURATIONS_PER_SYMBOL = 12
MAX_FINALISTS_PER_SYMBOL = 2
BOOTSTRAP_SAMPLES = 2_000
BOOTSTRAP_BLOCK_LENGTH = 5
BOOTSTRAP_CONFIDENCE_LEVEL = 0.95
PRACTICAL_SKILL_THRESHOLD = 0.02
STABILITY_MEDIAN_SKILL_THRESHOLD = 0.02
STABILITY_POSITIVE_FOLDS_REQUIRED = 4
STABILITY_MAX_SEED_STD = 0.02

_SEARCH_OVERRIDES: dict[str, tuple[dict[str, Any], ...]] = {
    "ridge": tuple({"alpha": value} for value in (1.0, 0.01, 0.1, 10.0, 100.0, 1000.0)),
    "random_forest": tuple(
        {"max_depth": depth, "min_samples_leaf": leaf}
        for depth, leaf in ((8, 5), (None, 5), (4, 5), (8, 10), (4, 10), (None, 10))
    ),
    "gradient_boosting": tuple(
        {
            "n_estimators": estimators,
            "learning_rate": rate,
            "max_depth": depth,
            "min_samples_leaf": leaf,
        }
        for estimators, rate, depth, leaf in (
            (200, 0.05, 2, 5),
            (100, 0.05, 2, 5),
            (300, 0.03, 2, 5),
            (200, 0.05, 1, 5),
            (200, 0.05, 3, 5),
            (200, 0.05, 2, 10),
        )
    ),
    "mlp": tuple(
        {
            "hidden_layer_sizes": layers,
            "alpha": alpha,
            "learning_rate_init": rate,
        }
        for layers, alpha, rate in (
            ((32,), 1e-3, 1e-3),
            ((64,), 1e-3, 1e-3),
            ((32, 16), 1e-3, 1e-3),
            ((64, 32), 1e-3, 1e-3),
            ((32,), 1e-4, 1e-3),
            ((32,), 1e-3, 1e-4),
        )
    ),
}


class SelectionError(ValueError):
    """Raised when Phase 8 inputs or decisions violate the frozen protocol."""


def ordered_search_space(model_family: str) -> list[dict[str, Any]]:
    """Return the six full parameter mappings frozen for one model family."""
    if model_family not in MODEL_FAMILIES:
        raise SelectionError(f"Unknown model family: {model_family!r}")
    configurations = []
    for override in _SEARCH_OVERRIDES[model_family]:
        parameters = copy.deepcopy(DEFAULT_MODEL_PARAMETERS[model_family])
        parameters.update(copy.deepcopy(override))
        configurations.append(parameters)
    if len(configurations) != CONFIGURATIONS_PER_FAMILY:
        raise SelectionError(f"Frozen search space is incomplete for {model_family}")
    return configurations


def _family_rank(model_family: str) -> int:
    try:
        return FAMILY_SIMPLICITY_ORDER.index(model_family)
    except ValueError as error:
        raise SelectionError(f"No simplicity rank for {model_family!r}") from error


def select_top_families(default_skill_by_family: Mapping[str, float]) -> list[str]:
    """Select two Phase 8 families using score and the frozen simplicity tie-break."""
    if set(default_skill_by_family) != set(MODEL_FAMILIES):
        raise SelectionError("Default ranking must contain all four Phase 7 families")
    scores = {family: float(score) for family, score in default_skill_by_family.items()}
    if not all(np.isfinite(score) for score in scores.values()):
        raise SelectionError("Default family scores must be finite")

    def compare(left: str, right: str) -> int:
        difference = scores[left] - scores[right]
        if abs(difference) < FAMILY_SELECTION_MARGIN:
            return _family_rank(left) - _family_rank(right)
        return -1 if difference > 0 else 1

    return sorted(MODEL_FAMILIES, key=cmp_to_key(compare))[:MAX_FAMILIES_PER_SYMBOL]


def build_search_plan(selected_families: Sequence[str]) -> list[dict[str, Any]]:
    """Build the bounded ordered plan, counting Phase 7 defaults in the budget."""
    families = list(selected_families)
    if len(families) != MAX_FAMILIES_PER_SYMBOL or len(set(families)) != len(families):
        raise SelectionError("Phase 8 requires exactly two distinct selected families")
    plan = []
    for family in families:
        for order, parameters in enumerate(ordered_search_space(family), start=1):
            plan.append(
                {
                    "model_family": family,
                    "configuration_order": order,
                    "configuration_id": f"{family}-config-{order:02d}",
                    "parameters": parameters,
                    "reused_from_phase7": order == 1,
                }
            )
    if len(plan) > MAX_CONFIGURATIONS_PER_SYMBOL:
        raise SelectionError("Phase 8 search plan exceeds the frozen configuration budget")
    return plan


def circular_moving_block_bootstrap(
    differences: Sequence[float] | np.ndarray,
    *,
    samples: int,
    block_length: int,
    seed: int,
    return_indices: bool = False,
) -> dict[str, Any]:
    """Bootstrap ordered means using circular contiguous blocks."""
    values = np.asarray(differences, dtype="float64")
    if values.ndim != 1 or len(values) == 0:
        raise SelectionError("Moving-block bootstrap requires a non-empty 1D series")
    if not np.isfinite(values).all():
        raise SelectionError("Moving-block bootstrap series must be finite")
    if samples <= 0 or block_length <= 0:
        raise SelectionError("Bootstrap samples and block length must be positive")
    generator = np.random.default_rng(seed)
    block_count = math.ceil(len(values) / block_length)
    starts = generator.integers(0, len(values), size=(samples, block_count))
    offsets = np.arange(block_length, dtype="int64")
    indices = ((starts[..., None] + offsets) % len(values)).reshape(samples, -1)
    indices = indices[:, : len(values)]
    result: dict[str, Any] = {"means": values[indices].mean(axis=1)}
    if return_indices:
        result["indices"] = indices
    return result


def moving_block_bootstrap_ci(
    differences: Sequence[float] | np.ndarray,
    *,
    samples: int = BOOTSTRAP_SAMPLES,
    block_length: int = BOOTSTRAP_BLOCK_LENGTH,
    confidence_level: float = BOOTSTRAP_CONFIDENCE_LEVEL,
    seed: int,
) -> dict[str, float | int]:
    """Return the frozen percentile CI for mean absolute-error improvement."""
    if not 0.0 < confidence_level < 1.0:
        raise SelectionError("confidence_level must lie between zero and one")
    values = np.asarray(differences, dtype="float64")
    bootstrapped = circular_moving_block_bootstrap(
        values,
        samples=samples,
        block_length=block_length,
        seed=seed,
    )["means"]
    alpha = (1.0 - confidence_level) / 2.0
    lower, upper = np.quantile(bootstrapped, [alpha, 1.0 - alpha])
    return {
        "samples": int(samples),
        "block_length": int(block_length),
        "confidence_level": float(confidence_level),
        "seed": int(seed),
        "mean_improvement": round(float(values.mean()), 8),
        "lower": round(float(lower), 8),
        "upper": round(float(upper), 8),
    }


def stability_report(fold_skills_by_seed: Mapping[int, Sequence[float]]) -> dict[str, Any]:
    """Apply the frozen median, positive-fold, and seed-variance stability gates."""
    if not fold_skills_by_seed:
        raise SelectionError("Stability report requires at least one seed")
    normalized = {
        int(seed): [float(value) for value in skills]
        for seed, skills in fold_skills_by_seed.items()
    }
    lengths = {len(skills) for skills in normalized.values()}
    if lengths != {5}:
        raise SelectionError("Stability report requires exactly five folds per seed")
    matrix = np.asarray([normalized[seed] for seed in sorted(normalized)], dtype="float64")
    if not np.isfinite(matrix).all():
        raise SelectionError("Stability skills must be finite")
    median_skill = float(np.median(matrix))
    fold_medians = np.median(matrix, axis=0)
    per_seed_medians = np.median(matrix, axis=1)
    seed_std = float(np.std(per_seed_medians))
    positive_count = int(np.sum(fold_medians > 0.0))
    median_gate = median_skill >= STABILITY_MEDIAN_SKILL_THRESHOLD
    positive_gate = positive_count >= STABILITY_POSITIVE_FOLDS_REQUIRED
    seed_std_gate = seed_std <= STABILITY_MAX_SEED_STD
    return {
        "seeds": sorted(normalized),
        "fold_skills_by_seed": {str(seed): normalized[seed] for seed in sorted(normalized)},
        "median_skill_across_fold_seed": round(median_skill, 8),
        "fold_median_skill_across_seeds": [round(float(value), 8) for value in fold_medians],
        "positive_fold_count": positive_count,
        "per_seed_median_fold_skill": {
            str(seed): round(float(value), 8)
            for seed, value in zip(sorted(normalized), per_seed_medians, strict=True)
        },
        "per_seed_median_skill_std": round(seed_std, 8),
        "median_skill_threshold": STABILITY_MEDIAN_SKILL_THRESHOLD,
        "positive_folds_required": STABILITY_POSITIVE_FOLDS_REQUIRED,
        "max_seed_skill_std": STABILITY_MAX_SEED_STD,
        "median_skill_gate": bool(median_gate),
        "positive_folds_gate": bool(positive_gate),
        "seed_std_gate": bool(seed_std_gate),
        "passed": bool(median_gate and positive_gate and seed_std_gate),
    }


def select_model(finalists: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Select an accepted finalist, or the mandatory naive fallback."""
    passing = [item for item in finalists if item.get("acceptance", {}).get("passed_all") is True]
    if not passing:
        return {
            "selected_type": "naive",
            "selected_finalist_id": None,
            "reason": (
                "No ML finalist passed statistical, practical, and stability gates; "
                "use persistence close_(t-1) as the frozen fallback."
            ),
        }

    def compare(left: Mapping[str, Any], right: Mapping[str, Any]) -> int:
        left_score = float(left["validation_metrics"]["skill_score"])
        right_score = float(right["validation_metrics"]["skill_score"])
        difference = left_score - right_score
        if abs(difference) < FAMILY_SELECTION_MARGIN:
            family_difference = _family_rank(str(left["model_family"])) - _family_rank(
                str(right["model_family"])
            )
            if family_difference:
                return family_difference
            return int(left["configuration_order"]) - int(right["configuration_order"])
        return -1 if difference > 0 else 1

    selected = sorted(passing, key=cmp_to_key(compare))[0]
    return {
        "selected_type": "ml_model",
        "selected_finalist_id": selected["finalist_id"],
        "reason": (
            "Selected the passing finalist with the highest validation skill; "
            "differences below 0.002 use the frozen family simplicity order."
        ),
    }


def _latest_phase_dir(output_root: Path, phase: str) -> Path:
    candidates = sorted(
        directory
        for directory in (output_root / phase).glob("*")
        if (directory / MANIFEST_FILENAME).is_file()
    )
    if not candidates:
        raise FileNotFoundError(f"No {phase} run found under {output_root}")
    return candidates[-1]


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    records = []
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        try:
            record = json.loads(line)
        except json.JSONDecodeError as error:
            raise SelectionError(f"Invalid JSONL record at line {line_number}: {path}") from error
        if not isinstance(record, dict):
            raise SelectionError(f"JSONL record is not an object at line {line_number}: {path}")
        records.append(record)
    if not records:
        raise SelectionError(f"Experiment log is empty: {path}")
    return records


def _load_phase7_records(
    config: Task3Config,
    experiments_dir: Path,
    *,
    feature_registry_sha256: str,
    preprocessing_spec_sha256: str,
) -> tuple[list[dict[str, Any]], dict[str, Any], dict[str, str]]:
    manifest_path = experiments_dir / MANIFEST_FILENAME
    manifest = load_json(manifest_path)
    if manifest.get("status") not in {"PASS", "PASS_WITH_WARNINGS"}:
        raise SelectionError("Phase 8 requires a completed Phase 7 manifest")
    if (
        manifest.get("external_validation_values_used") is not False
        or manifest.get("test_values_used") is not False
        or manifest.get("test_features_materialized") is not False
    ):
        raise SelectionError("Phase 7 manifest does not preserve the validation/test seal")
    log_path = experiments_dir / EXPERIMENT_LOG_FILENAME
    log_sha = file_sha256(log_path)
    if manifest.get("outputs", {}).get(EXPERIMENT_LOG_FILENAME) != log_sha:
        raise SelectionError("Phase 7 experiment log checksum mismatch")
    records = _read_jsonl(log_path)
    initial = [item for item in records if item.get("stage") == "initial_model_comparison"]
    if len(initial) != 20:
        raise SelectionError("Phase 7 initial model comparison must contain 20 seed trials")
    for record in initial:
        if record.get("feature_registry_sha256") != feature_registry_sha256:
            raise SelectionError("Phase 7 trial uses a different feature registry")
        if record.get("preprocessing_spec_sha256") != preprocessing_spec_sha256:
            raise SelectionError("Phase 7 trial uses a different preprocessing spec")
    return records, manifest, {
        str(manifest_path): file_sha256(manifest_path),
        str(log_path): log_sha,
    }


def _normalize_parameter(value: Any) -> Any:
    if isinstance(value, (list, tuple)):
        return tuple(_normalize_parameter(item) for item in value)
    return value


def _phase7_default_record(
    *,
    symbol: str,
    family: str,
    records: Sequence[Mapping[str, Any]],
    parameters: Mapping[str, Any],
) -> dict[str, Any]:
    matches = [
        item
        for item in records
        if item.get("stage") == "initial_model_comparison"
        and item.get("symbol") == symbol
        and item.get("model_family") == family
    ]
    expected_seeds = candidate_seeds(family, 42)
    if sorted(int(item["seed"]) for item in matches) != expected_seeds:
        raise SelectionError(f"Phase 7 default seed evidence is incomplete for {symbol}/{family}")
    for record in matches:
        recorded = record.get("hyperparameters", {})
        for key, expected in parameters.items():
            if _normalize_parameter(recorded.get(key)) != _normalize_parameter(expected):
                raise SelectionError(
                    f"Phase 7 default differs from frozen grid for {symbol}/{family}/{key}"
                )
    skills_by_seed = {
        int(item["seed"]): [float(fold["skill_score"]) for fold in item["fold_metrics"]]
        for item in matches
    }
    stability = stability_report(skills_by_seed)
    return {
        "symbol": symbol,
        "configuration_id": f"{family}-config-01",
        "configuration_order": 1,
        "model_family": family,
        "parameters": dict(parameters),
        "reused_from_phase7": True,
        "phase7_trial_ids": [str(item["trial_id"]) for item in matches],
        "seed_runs": [
            {
                "seed": int(item["seed"]),
                "fit_status": item["fit_status"],
                "fit_warnings": item.get("fit_warnings", []),
                "fold_metrics": item["fold_metrics"],
            }
            for item in sorted(matches, key=lambda value: int(value["seed"]))
        ],
        "all_fits_converged": all(item.get("fit_status") == "PASS" for item in matches),
        "selection_score": stability["median_skill_across_fold_seed"],
        "stability": stability,
    }


def _build_estimator(
    model_family: str,
    parameters: Mapping[str, Any],
    *,
    seed: int,
) -> RegressorMixin:
    resolved = copy.deepcopy(dict(parameters))
    if model_family == "ridge":
        return Ridge(**resolved)
    resolved["random_state"] = seed
    if model_family == "random_forest":
        return RandomForestRegressor(**resolved)
    if model_family == "gradient_boosting":
        return GradientBoostingRegressor(**resolved)
    if model_family == "mlp":
        return MLPRegressor(**resolved)
    raise SelectionError(f"Unknown model family: {model_family!r}")


def _fit_pipeline_with_warnings(
    pipeline: Pipeline,
    features: pd.DataFrame,
    target: pd.Series,
) -> list[dict[str, str]]:
    with warnings.catch_warnings(record=True) as captured:
        warnings.simplefilter("always")
        pipeline.fit(features, target)
    return [
        {"category": item.category.__name__, "message": str(item.message)}
        for item in captured
    ]


def _run_train_cv_configuration(
    *,
    symbol: str,
    frame: pd.DataFrame,
    registry: Sequence[Mapping[str, Any]],
    features: Sequence[str],
    family: str,
    configuration_order: int,
    parameters: Mapping[str, Any],
    mase_scale: float,
    base_seed: int,
) -> dict[str, Any]:
    selected_registry = _registry_for_features(registry, features)
    seed_runs = []
    skills_by_seed: dict[int, list[float]] = {}
    for seed in candidate_seeds(family, base_seed):
        fold_metrics = []
        fit_warnings = []
        for fold, fold_train, fold_validation in fold_partitions(frame):
            pipeline = build_pipeline(
                family,
                _build_estimator(family, parameters, seed=seed),
                registry=selected_registry,
            )
            captured = _fit_pipeline_with_warnings(
                pipeline,
                fold_train[list(features)],
                fold_train["target_delta"],
            )
            fit_warnings.extend(
                {**item, "scope": f"fold-{fold['fold']}"} for item in captured
            )
            predicted_delta = np.asarray(
                pipeline.predict(fold_validation[list(features)]),
                dtype="float64",
            )
            predicted_close = fold_validation["close_prev"].to_numpy(dtype="float64") + predicted_delta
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
        convergence_failed = any(
            item["category"] == ConvergenceWarning.__name__ for item in fit_warnings
        )
        skills_by_seed[seed] = [float(item["skill_score"]) for item in fold_metrics]
        seed_runs.append(
            {
                "seed": seed,
                "fit_status": "FAILED_CONVERGENCE" if convergence_failed else "PASS",
                "fit_warnings": fit_warnings,
                "fold_metrics": fold_metrics,
            }
        )
    stability = stability_report(skills_by_seed)
    return {
        "symbol": symbol,
        "configuration_id": f"{family}-config-{configuration_order:02d}",
        "configuration_order": configuration_order,
        "model_family": family,
        "parameters": dict(parameters),
        "reused_from_phase7": False,
        "phase7_trial_ids": [],
        "seed_runs": seed_runs,
        "all_fits_converged": all(item["fit_status"] == "PASS" for item in seed_runs),
        "selection_score": stability["median_skill_across_fold_seed"],
        "stability": stability,
    }


def _configuration_compare(left: Mapping[str, Any], right: Mapping[str, Any]) -> int:
    difference = float(left["selection_score"]) - float(right["selection_score"])
    if difference == 0.0:
        return int(left["configuration_order"]) - int(right["configuration_order"])
    return -1 if difference > 0 else 1


def _rank_family_configurations(
    configurations: Sequence[Mapping[str, Any]],
) -> list[Mapping[str, Any]]:
    converged = [item for item in configurations if item.get("all_fits_converged") is True]
    return sorted(converged, key=cmp_to_key(_configuration_compare))


def _write_model_new(path: Path, pipeline: Pipeline) -> None:
    buffer = io.BytesIO()
    joblib.dump(pipeline, buffer, compress=3)
    write_new(path, buffer.getvalue())


def _write_parquet_new(path: Path, frame: pd.DataFrame) -> None:
    buffer = io.BytesIO()
    frame.to_parquet(buffer, index=False)
    write_new(path, buffer.getvalue())


def _fit_and_freeze_finalist(
    *,
    symbol: str,
    configuration: Mapping[str, Any],
    train: pd.DataFrame,
    registry: Sequence[Mapping[str, Any]],
    bundle: str,
    features: Sequence[str],
    output_dir: Path,
    seed: int,
    feature_registry_sha256: str,
    preprocessing_spec_sha256: str,
) -> tuple[dict[str, Any] | None, Pipeline | None, list[dict[str, str]]]:
    family = str(configuration["model_family"])
    order = int(configuration["configuration_order"])
    finalist_id = f"{symbol.lower()}-{family}-config-{order:02d}-seed-{seed}"
    selected_registry = _registry_for_features(registry, features)
    pipeline = build_pipeline(
        family,
        _build_estimator(family, configuration["parameters"], seed=seed),
        registry=selected_registry,
    )
    captured = _fit_pipeline_with_warnings(
        pipeline,
        train[list(features)],
        train["target_delta"],
    )
    convergence_failed = any(
        item["category"] == ConvergenceWarning.__name__ for item in captured
    )
    if convergence_failed:
        return None, None, captured
    relative_path = f"{MODEL_DIRECTORY}/{finalist_id}.joblib"
    model_path = output_dir / relative_path
    _write_model_new(model_path, pipeline)
    finalist = {
        "finalist_id": finalist_id,
        "symbol": symbol,
        "model_family": family,
        "configuration_id": configuration["configuration_id"],
        "configuration_order": order,
        "parameters": configuration["parameters"],
        "canonical_seed": seed,
        "stability_seeds": candidate_seeds(family, seed),
        "feature_bundle": bundle,
        "features": list(features),
        "feature_registry_sha256": feature_registry_sha256,
        "preprocessing_spec_sha256": preprocessing_spec_sha256,
        "model_path": relative_path,
        "model_sha256": file_sha256(model_path),
        "train_rows": int(len(train)),
        "train_start": train["trade_date"].min().isoformat(),
        "train_end": train["trade_date"].max().isoformat(),
        "train_cv_selection_score": configuration["selection_score"],
        "stability": configuration["stability"],
        "full_train_fit_status": "PASS",
        "full_train_fit_warnings": captured,
    }
    return finalist, pipeline, captured


def _build_slice_spec(train: pd.DataFrame) -> dict[str, Any]:
    by_symbol = {}
    for symbol, frame in train.groupby("symbol", sort=True, observed=True):
        volatility = frame["return_std_20"].astype("float64")
        by_symbol[str(symbol)] = {
            "source_split": "train",
            "feature": "return_std_20",
            "low_upper_inclusive": round(float(volatility.quantile(0.333)), 12),
            "mid_upper_inclusive": round(float(volatility.quantile(0.667)), 12),
            "train_rows": int(len(frame)),
        }
    return {
        "phase": PHASE_SLUG,
        "volatility_percentiles": [33.3, 66.7],
        "volatility_by_symbol": by_symbol,
        "prev_gap_days_bins": {
            "one_day": {"minimum": 1, "maximum": 1, "label": "1"},
            "two_to_three_days": {"minimum": 2, "maximum": 3, "label": "2-3"},
            "four_or_more_days": {"minimum": 4, "maximum": None, "label": ">=4"},
        },
        "test_values_used": False,
    }


def _load_validation_once(
    config: Task3Config,
    *,
    features_dir: Path,
    registry: Sequence[Mapping[str, Any]],
) -> tuple[pd.DataFrame, str]:
    manifest = load_json(features_dir / MANIFEST_FILENAME)
    declared_sha = manifest.get("outputs", {}).get(FEATURE_VALID_FILENAME)
    valid_path = features_dir / FEATURE_VALID_FILENAME
    actual_sha = file_sha256(valid_path)
    if declared_sha != actual_sha:
        raise SelectionError("Phase 5 validation artifact checksum mismatch")
    valid = pd.read_parquet(valid_path)
    valid["trade_date"] = pd.to_datetime(valid["trade_date"]).dt.date
    required = {"symbol", "trade_date", "target_level", "target_delta", "close_prev"}
    missing = sorted(required - set(valid.columns))
    if missing:
        raise SelectionError(f"Validation artifact is missing columns: {missing}")
    feature_names = [str(item["name"]) for item in registry]
    assert_no_nan(valid, feature_names)
    if valid.duplicated(["symbol", "trade_date"]).any():
        raise SelectionError("Validation artifact contains duplicate symbol/date rows")
    valid_window = config.evaluation_splits["valid"]
    if (
        valid["trade_date"].min() < valid_window["start_date"]
        or valid["trade_date"].max() >= valid_window["end_date_exclusive"]
    ):
        raise SelectionError("Validation artifact contains rows outside the approved window")
    if set(valid["symbol"].astype(str).unique()) != set(config.symbols):
        raise SelectionError("Validation artifact does not contain the configured symbols")
    return valid, actual_sha


def _evaluate_finalist(
    *,
    finalist: Mapping[str, Any],
    pipeline: Pipeline,
    valid: pd.DataFrame,
    mase_scale: float,
    frozen_naive_mae: float,
    output_dir: Path,
    bootstrap_seed: int,
) -> tuple[dict[str, Any], str]:
    symbol = str(finalist["symbol"])
    symbol_valid = valid.loc[valid["symbol"] == symbol].copy().reset_index(drop=True)
    features = list(finalist["features"])
    predicted_delta = np.asarray(pipeline.predict(symbol_valid[features]), dtype="float64")
    predicted_close = symbol_valid["close_prev"].to_numpy(dtype="float64") + predicted_delta
    actual_close = symbol_valid["target_level"].astype("float64")
    naive_close = symbol_valid["close_prev"].astype("float64")
    naive_error = np.abs(actual_close.to_numpy() - naive_close.to_numpy())
    model_error = np.abs(actual_close.to_numpy() - predicted_close)
    naive_mae = float(naive_error.mean())
    if not np.isclose(naive_mae, frozen_naive_mae, rtol=0.0, atol=1e-8):
        raise SelectionError(
            f"Validation naive MAE no longer matches frozen Phase 4 value for {symbol}"
        )
    metrics = regression_metrics(
        actual_close,
        pd.Series(predicted_close),
        scale=mase_scale,
        naive_mae=naive_mae,
    )
    bootstrap = moving_block_bootstrap_ci(
        naive_error - model_error,
        seed=bootstrap_seed,
    )
    statistical_gate = float(bootstrap["lower"]) > 0.0
    practical_gate = float(metrics["skill_score"]) >= PRACTICAL_SKILL_THRESHOLD
    stability_gate = bool(finalist["stability"]["passed"])
    evaluation = {
        **dict(finalist),
        "validation_rows": int(len(symbol_valid)),
        "validation_start": symbol_valid["trade_date"].min().isoformat(),
        "validation_end": symbol_valid["trade_date"].max().isoformat(),
        "validation_naive_mae": round(naive_mae, 8),
        "validation_metrics": metrics,
        "moving_block_bootstrap": bootstrap,
        "acceptance": {
            "evaluation_order": ["statistical", "practical", "stability"],
            "statistical_gate": statistical_gate,
            "practical_gate": practical_gate,
            "stability_gate": stability_gate,
            "passed_all": bool(statistical_gate and practical_gate and stability_gate),
        },
    }
    predictions = pd.DataFrame(
        {
            "finalist_id": finalist["finalist_id"],
            "symbol": symbol,
            "trade_date": symbol_valid["trade_date"].to_numpy(),
            "actual_close": actual_close.to_numpy(dtype="float64"),
            "close_prev": naive_close.to_numpy(dtype="float64"),
            "actual_delta": symbol_valid["target_delta"].to_numpy(dtype="float64"),
            "predicted_delta": predicted_delta,
            "predicted_close": predicted_close,
            "naive_close": naive_close.to_numpy(dtype="float64"),
            "absolute_error": model_error,
            "naive_absolute_error": naive_error,
        }
    )
    relative_path = f"{VALIDATION_PREDICTION_DIRECTORY}/{finalist['finalist_id']}.parquet"
    prediction_path = output_dir / relative_path
    _write_parquet_new(prediction_path, predictions)
    evaluation["validation_predictions_path"] = relative_path
    evaluation["validation_predictions_sha256"] = file_sha256(prediction_path)
    return evaluation, relative_path


def run_selection(
    config: Task3Config,
    logger: logging.Logger,
    *,
    features_dir: Path | None = None,
    preprocess_dir: Path | None = None,
    baseline_dir: Path | None = None,
    experiments_dir: Path | None = None,
) -> int:
    """Run the frozen Phase 8 search, validation batch, and model decision."""
    if config.seed != 42:
        raise SelectionError("Phase 8 protocol is frozen to base seed 42")
    started = datetime.now(UTC)
    resolved_features = features_dir or _latest_phase_dir(config.paths.output_root, FEATURE_PHASE)
    resolved_preprocess = preprocess_dir or _latest_phase_dir(
        config.paths.output_root, PREPROCESS_PHASE
    )
    resolved_baseline = baseline_dir or _latest_phase_dir(
        config.paths.output_root, BASELINE_PHASE
    )
    resolved_experiments = experiments_dir or _latest_phase_dir(
        config.paths.output_root, EXPERIMENT_PHASE
    )

    train, registry, bundles, evidence, inputs, _ = _load_training_inputs(
        config,
        features_dir=resolved_features,
        preprocess_dir=resolved_preprocess,
        baseline_dir=resolved_baseline,
    )
    phase7_records, phase7_manifest, phase7_inputs = _load_phase7_records(
        config,
        resolved_experiments,
        feature_registry_sha256=evidence["feature_registry_sha256"],
        preprocessing_spec_sha256=evidence["preprocessing_spec_sha256"],
    )
    inputs.update(phase7_inputs)
    baseline_metrics_path = resolved_baseline / BASELINE_METRICS_FILENAME
    baseline_metrics = load_json(baseline_metrics_path)
    frozen_valid_naive = baseline_metrics.get("naive_mae_by_symbol_split", {})

    output_dir = config.output_dir(SELECTION_PHASE)
    output_dir.mkdir(parents=True, exist_ok=False)
    (output_dir / MODEL_DIRECTORY).mkdir(exist_ok=False)
    (output_dir / VALIDATION_PREDICTION_DIRECTORY).mkdir(exist_ok=False)

    all_configurations: dict[str, list[dict[str, Any]]] = {}
    selected_families_by_symbol: dict[str, list[str]] = {}
    family_default_scores_by_symbol: dict[str, dict[str, float]] = {}
    selected_bundle_by_symbol = phase7_manifest.get("selected_feature_bundle_by_symbol", {})
    if set(selected_bundle_by_symbol) != set(config.symbols):
        raise SelectionError("Phase 7 selected bundle evidence is incomplete")

    for symbol in sorted(config.symbols):
        default_scores = {}
        for family in MODEL_FAMILIES:
            matches = [
                item
                for item in phase7_records
                if item.get("stage") == "initial_model_comparison"
                and item.get("symbol") == symbol
                and item.get("model_family") == family
            ]
            if not matches:
                raise SelectionError(f"Missing Phase 7 default evidence for {symbol}/{family}")
            default_scores[family] = float(
                np.mean(
                    [float(item["candidate_metrics"]["median_fold_skill"]) for item in matches]
                )
            )
        selected_families = select_top_families(default_scores)
        selected_families_by_symbol[symbol] = selected_families
        family_default_scores_by_symbol[symbol] = {
            family: round(score, 8) for family, score in default_scores.items()
        }
        search_plan = build_search_plan(selected_families)
        if len(search_plan) != MAX_CONFIGURATIONS_PER_SYMBOL:
            raise SelectionError(f"Search plan does not consume exactly 12 configurations for {symbol}")
        symbol_train = train.loc[train["symbol"] == symbol].copy().reset_index(drop=True)
        bundle = str(selected_bundle_by_symbol[symbol])
        features = bundles[bundle]
        configurations = []
        for item in search_plan:
            if item["reused_from_phase7"]:
                record = _phase7_default_record(
                    symbol=symbol,
                    family=item["model_family"],
                    records=phase7_records,
                    parameters=item["parameters"],
                )
            else:
                record = _run_train_cv_configuration(
                    symbol=symbol,
                    frame=symbol_train,
                    registry=registry,
                    features=features,
                    family=item["model_family"],
                    configuration_order=item["configuration_order"],
                    parameters=item["parameters"],
                    mase_scale=float(evidence["mase_scale_by_symbol"][symbol]),
                    base_seed=config.seed,
                )
            configurations.append(record)
        all_configurations[symbol] = configurations

    finalists = []
    finalist_pipelines: dict[str, Pipeline] = {}
    full_train_convergence_failures = []
    for symbol in sorted(config.symbols):
        symbol_train = train.loc[train["symbol"] == symbol].copy().reset_index(drop=True)
        bundle = str(selected_bundle_by_symbol[symbol])
        features = bundles[bundle]
        for family in selected_families_by_symbol[symbol]:
            family_configurations = [
                item for item in all_configurations[symbol] if item["model_family"] == family
            ]
            ranked = _rank_family_configurations(family_configurations)
            finalist = None
            pipeline = None
            for configuration in ranked:
                finalist, pipeline, captured = _fit_and_freeze_finalist(
                    symbol=symbol,
                    configuration=configuration,
                    train=symbol_train,
                    registry=registry,
                    bundle=bundle,
                    features=features,
                    output_dir=output_dir,
                    seed=config.seed,
                    feature_registry_sha256=evidence["feature_registry_sha256"],
                    preprocessing_spec_sha256=evidence["preprocessing_spec_sha256"],
                )
                if finalist is not None and pipeline is not None:
                    break
                full_train_convergence_failures.append(
                    {
                        "symbol": symbol,
                        "model_family": family,
                        "configuration_id": configuration["configuration_id"],
                        "warnings": captured,
                    }
                )
            if finalist is not None and pipeline is not None:
                finalists.append(finalist)
                finalist_pipelines[finalist["finalist_id"]] = pipeline
        symbol_finalist_count = sum(item["symbol"] == symbol for item in finalists)
        if symbol_finalist_count == 0 or symbol_finalist_count > MAX_FINALISTS_PER_SYMBOL:
            raise SelectionError(f"Invalid finalist count for {symbol}: {symbol_finalist_count}")

    slice_spec = _build_slice_spec(train)
    slice_path = output_dir / SLICE_SPEC_FILENAME
    write_new(slice_path, json_bytes(slice_spec))
    finalist_manifest = {
        "phase": PHASE_SLUG,
        "run_id": config.run_id,
        "frozen_at": datetime.now(UTC).isoformat(),
        "freeze_precedes_validation_access": True,
        "canonical_stochastic_seed_policy": (
            "Seeds 42/43/44 measure train-fold stability; configured seed 42 is frozen "
            "for external validation and the serialized finalist. No seed ensemble is used."
        ),
        "finalist_count_by_symbol": {
            symbol: sum(item["symbol"] == symbol for item in finalists)
            for symbol in sorted(config.symbols)
        },
        "finalists": finalists,
        "slice_spec_sha256": file_sha256(slice_path),
        "external_validation_values_used": False,
        "test_values_used": False,
    }
    finalist_path = output_dir / FINALIST_MANIFEST_FILENAME
    write_new(finalist_path, json_bytes(finalist_manifest))
    finalist_sha = file_sha256(finalist_path)

    validation_opened_at = datetime.now(UTC).isoformat()
    valid, valid_sha = _load_validation_once(
        config,
        features_dir=resolved_features,
        registry=registry,
    )
    inputs[str(resolved_features / FEATURE_VALID_FILENAME)] = valid_sha
    evaluated_finalists = []
    validation_prediction_outputs: dict[str, str] = {}
    for finalist in finalists:
        symbol = str(finalist["symbol"])
        frozen_symbol_metrics = frozen_valid_naive.get(symbol, {})
        if "valid" not in frozen_symbol_metrics:
            raise SelectionError(f"Missing frozen Phase 4 valid naive MAE for {symbol}")
        evaluation, prediction_relative = _evaluate_finalist(
            finalist=finalist,
            pipeline=finalist_pipelines[finalist["finalist_id"]],
            valid=valid,
            mase_scale=float(evidence["mase_scale_by_symbol"][symbol]),
            frozen_naive_mae=float(frozen_symbol_metrics["valid"]),
            output_dir=output_dir,
            bootstrap_seed=config.seed,
        )
        evaluated_finalists.append(evaluation)
        validation_prediction_outputs[prediction_relative] = evaluation[
            "validation_predictions_sha256"
        ]

    decisions = {}
    for symbol in sorted(config.symbols):
        symbol_evaluations = [item for item in evaluated_finalists if item["symbol"] == symbol]
        decision = select_model(symbol_evaluations)
        if decision["selected_type"] == "naive":
            naive_mae = float(frozen_valid_naive[symbol]["valid"])
            decision.update(
                {
                    "model_name": "NaivePersistence",
                    "prediction_rule": "prediction = close_prev",
                    "validation_metrics": {
                        "mae": round(naive_mae, 8),
                        "mase": round(
                            naive_mae / float(evidence["mase_scale_by_symbol"][symbol]), 8
                        ),
                        "skill_score": 0.0,
                    },
                    "model_path": None,
                    "model_sha256": None,
                }
            )
        else:
            selected = next(
                item
                for item in symbol_evaluations
                if item["finalist_id"] == decision["selected_finalist_id"]
            )
            decision.update(
                {
                    "model_name": selected["model_family"],
                    "prediction_rule": "prediction = close_prev + predicted_delta",
                    "validation_metrics": selected["validation_metrics"],
                    "model_path": selected["model_path"],
                    "model_sha256": selected["model_sha256"],
                }
            )
        decisions[symbol] = decision

    tuning_report = {
        "phase": PHASE_SLUG,
        "run_id": config.run_id,
        "parameterization": "delta",
        "selected_feature_bundle_by_symbol": selected_bundle_by_symbol,
        "family_default_scores_by_symbol": family_default_scores_by_symbol,
        "selected_families_by_symbol": selected_families_by_symbol,
        "configuration_budget_per_symbol": MAX_CONFIGURATIONS_PER_SYMBOL,
        "configuration_count_by_symbol": {
            symbol: len(records) for symbol, records in all_configurations.items()
        },
        "configurations_by_symbol": all_configurations,
        "external_validation_values_used_for_search": False,
        "test_values_used": False,
    }
    stability_payload = {
        "phase": PHASE_SLUG,
        "thresholds": {
            "median_skill": STABILITY_MEDIAN_SKILL_THRESHOLD,
            "positive_folds_required": STABILITY_POSITIVE_FOLDS_REQUIRED,
            "max_seed_skill_std": STABILITY_MAX_SEED_STD,
        },
        "by_symbol": {
            symbol: [
                {
                    "configuration_id": item["configuration_id"],
                    "model_family": item["model_family"],
                    "all_fits_converged": item["all_fits_converged"],
                    "stability": item["stability"],
                }
                for item in records
            ]
            for symbol, records in all_configurations.items()
        },
        "test_values_used": False,
    }
    selected_payload = {
        "phase": PHASE_SLUG,
        "run_id": config.run_id,
        "selection_by_symbol": decisions,
        "finalist_evaluations": evaluated_finalists,
        "acceptance_order": ["statistical", "practical", "stability"],
        "practical_skill_threshold": PRACTICAL_SKILL_THRESHOLD,
        "external_validation_values_used": True,
        "test_values_used": False,
    }
    validation_ledger = {
        "phase": PHASE_SLUG,
        "canonical_phase4_validation_access": {
            "run_id": load_json(resolved_baseline / MANIFEST_FILENAME)["run_id"],
            "access_count": 1,
            "purpose": "baseline and delta parameterization decision",
        },
        "phase7_external_validation_values_read": False,
        "phase8": {
            "finalist_manifest_path": FINALIST_MANIFEST_FILENAME,
            "finalist_manifest_sha256": finalist_sha,
            "finalists_frozen_at": finalist_manifest["frozen_at"],
            "validation_opened_at": validation_opened_at,
            "freeze_precedes_validation_access": (
                finalist_manifest["frozen_at"] <= validation_opened_at
            ),
            "validation_read_batches": 1,
            "validation_rows_by_symbol": {
                symbol: int((valid["symbol"] == symbol).sum()) for symbol in sorted(config.symbols)
            },
            "protocol_deviation": False,
        },
        "test_values_used": False,
        "test_features_materialized": False,
    }

    json_outputs = {
        TUNING_REPORT_FILENAME: tuning_report,
        STABILITY_REPORT_FILENAME: stability_payload,
        VALIDATION_LEDGER_FILENAME: validation_ledger,
        SELECTED_MODEL_FILENAME: selected_payload,
    }
    output_checksums = {
        FINALIST_MANIFEST_FILENAME: finalist_sha,
        SLICE_SPEC_FILENAME: file_sha256(slice_path),
        **validation_prediction_outputs,
    }
    for filename, payload in json_outputs.items():
        path = output_dir / filename
        write_new(path, json_bytes(payload))
        output_checksums[filename] = file_sha256(path)
    for finalist in finalists:
        output_checksums[finalist["model_path"]] = finalist["model_sha256"]

    convergence_failures = [
        {
            "symbol": symbol,
            "configuration_id": item["configuration_id"],
            "model_family": item["model_family"],
        }
        for symbol, records in all_configurations.items()
        for item in records
        if item["all_fits_converged"] is not True
    ]
    manifest_warnings = []
    if convergence_failures or full_train_convergence_failures:
        manifest_warnings.append(
            "One or more MLP configurations failed convergence and were excluded from finalist selection."
        )
    status = "PASS_WITH_WARNINGS" if manifest_warnings else "PASS"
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
        status=status,
        warnings=manifest_warnings,
        extra={
            "symbols": sorted(config.symbols),
            "parameterization": "delta",
            "selected_families_by_symbol": selected_families_by_symbol,
            "configuration_count_by_symbol": {
                symbol: len(records) for symbol, records in all_configurations.items()
            },
            "finalist_count_by_symbol": finalist_manifest["finalist_count_by_symbol"],
            "selected_type_by_symbol": {
                symbol: decision["selected_type"] for symbol, decision in decisions.items()
            },
            "external_validation_values_used": True,
            "validation_read_batches": 1,
            "test_values_used": False,
            "test_features_materialized": False,
            "convergence_failures": convergence_failures,
            "full_train_convergence_failures": full_train_convergence_failures,
        },
    )
    manifest_path = write_run_manifest(output_dir, manifest)
    elapsed = (datetime.now(UTC) - started).total_seconds()
    logger.info(
        "workload=%s status=%s configurations=%s finalists=%s selected=%s manifest=%s elapsed_seconds=%.3f",
        SELECTION_PHASE,
        status,
        {symbol: len(records) for symbol, records in all_configurations.items()},
        finalist_manifest["finalist_count_by_symbol"],
        {symbol: decision["selected_type"] for symbol, decision in decisions.items()},
        manifest_path,
        elapsed,
    )
    print(output_dir / SELECTED_MODEL_FILENAME)
    return 0


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    """Parse shared Task 3 arguments plus explicit upstream artifact directories."""
    parser = build_arg_parser(__doc__ or "Task 3 tuning and model selection")
    parser.add_argument("--features-dir", type=Path, default=None)
    parser.add_argument("--preprocess-dir", type=Path, default=None)
    parser.add_argument("--baseline-dir", type=Path, default=None)
    parser.add_argument("--experiments-dir", type=Path, default=None)
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    """Run the Phase 8 tuning and model-selection workload."""
    args = parse_args(argv)
    config = config_from_args(args)
    logger = configure_logging(run_id=config.run_id, level=config.log_level)
    return run_selection(
        config,
        logger,
        features_dir=args.features_dir,
        preprocess_dir=args.preprocess_dir,
        baseline_dir=args.baseline_dir,
        experiments_dir=args.experiments_dir,
    )


if __name__ == "__main__":
    raise SystemExit(main())
