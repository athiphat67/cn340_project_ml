"""Phase 4: freeze price baselines and select Level versus Delta targets.

Only rows before the configured test boundary are read from Master V1.  Baseline
parameters, MASE scales and reference models are fitted on train per symbol;
validation is used only for comparison and target-parameterization selection.

Run from the repository root::

    python -m src.task3.versions1.p04_baselines
"""

from __future__ import annotations

import argparse
import logging
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pyarrow.parquet as parquet
from sklearn.ensemble import GradientBoostingRegressor, RandomForestRegressor
from sklearn.linear_model import LinearRegression

from .p00_config import (
    Task3Config,
    build_arg_parser,
    config_from_args,
    configure_logging,
)
from .p03_targets import (
    EXPECTED_SPLIT_COUNTS,
    FINAL_MASTER_FILENAME,
    MASTER_CHECKSUMS_FILENAME,
    MASTER_MANIFEST_FILENAME,
    add_targets,
    default_master_dir,
    reconstruct_from_delta,
    verify_master_checksum,
)
from .utils import (
    build_run_manifest,
    file_sha256,
    json_bytes,
    write_new,
    write_run_manifest,
)


BASELINE_PHASE = "baseline"
PHASE_SLUG = "phase-4-baseline-and-parameterization"
BASELINE_METRICS_FILENAME = "baseline_metrics.json"
PARAMETERIZATION_FILENAME = "parameterization_comparison.json"
INSPECTED_SPLITS = ("train", "valid")
REFERENCE_FEATURES = ("close_prev",)
REFERENCE_MODELS = ("linear_regression", "random_forest", "gradient_boosting")
PARAMETERIZATIONS = ("level", "delta")

BOOTSTRAP_SAMPLES = 2000
CONFIDENCE_LEVEL = 0.95
PRACTICAL_SKILL_THRESHOLD = 0.02
TIMESERIES_SPLITS = 5
STABILITY_SEED_COUNT = 3
POSITIVE_FOLDS_REQUIRED = 4
MAX_SEED_SKILL_STD = 0.02
PARAMETERIZATION_MAE_MARGIN = 0.02
FLOAT_TOLERANCE = 1e-12

REFERENCE_MODEL_PARAMETERS: dict[str, dict[str, Any]] = {
    "linear_regression": {},
    "random_forest": {
        "n_estimators": 300,
        "min_samples_leaf": 5,
        "max_features": 1.0,
        "n_jobs": 1,
    },
    "gradient_boosting": {
        "n_estimators": 150,
        "learning_rate": 0.05,
        "max_depth": 2,
        "loss": "squared_error",
    },
}


class BaselineError(ValueError):
    """Raised when Phase 4 data or metric inputs violate the frozen protocol."""


def naive(close_prev: pd.Series) -> pd.Series:
    """Return the persistence prediction ``y_hat_t = close_(t-1)``."""
    return close_prev.astype("float64").rename("prediction")


def drift(
    close_prev: pd.Series,
    prev_gap_days: pd.Series,
    drift_per_calendar_day: float,
) -> pd.Series:
    """Apply train-fitted calendar-day drift across each observed row gap."""
    prediction = close_prev.astype("float64") + (
        prev_gap_days.astype("float64") * float(drift_per_calendar_day)
    )
    return prediction.rename("prediction")


def mean_delta(close_prev: pd.Series, train_mean_delta: float) -> pd.Series:
    """Add the mean train trading-row delta to the previous close."""
    return (close_prev.astype("float64") + float(train_mean_delta)).rename("prediction")


def train_scale(train_delta: pd.Series) -> float:
    """Return the per-symbol MASE denominator from absolute train deltas only."""
    clean = train_delta.dropna().astype("float64")
    if clean.empty:
        raise BaselineError("Cannot calculate MASE scale from an empty train delta")
    scale = float(clean.abs().mean())
    if scale <= 0:
        raise BaselineError("MASE train scale must be positive")
    return scale


def mase(mae_value: float, scale: float) -> float:
    """Scale an MAE by the frozen train-only naive scale."""
    if scale <= 0:
        raise BaselineError("MASE scale must be positive")
    return float(mae_value) / float(scale)


def skill_score(model_mae: float, naive_mae: float) -> float:
    """Return same-split MAE skill relative to the naive baseline."""
    if naive_mae <= 0:
        raise BaselineError("Naive MAE must be positive for skill score")
    return 1.0 - (float(model_mae) / float(naive_mae))


def paired_bootstrap_ci(
    actual: Sequence[float] | pd.Series | np.ndarray,
    model_prediction: Sequence[float] | pd.Series | np.ndarray,
    naive_prediction: Sequence[float] | pd.Series | np.ndarray,
    *,
    samples: int = BOOTSTRAP_SAMPLES,
    confidence_level: float = CONFIDENCE_LEVEL,
    seed: int,
) -> dict[str, float | int]:
    """Bootstrap paired absolute-error improvement over naive on validation rows."""
    actual_array = np.asarray(actual, dtype="float64")
    model_array = np.asarray(model_prediction, dtype="float64")
    naive_array = np.asarray(naive_prediction, dtype="float64")
    if not (len(actual_array) == len(model_array) == len(naive_array)):
        raise BaselineError("Paired bootstrap arrays must have equal lengths")
    if len(actual_array) == 0:
        raise BaselineError("Paired bootstrap requires at least one row")
    if samples <= 0:
        raise BaselineError("Bootstrap samples must be positive")
    if not 0 < confidence_level < 1:
        raise BaselineError("confidence_level must lie between zero and one")
    paired_difference = np.abs(actual_array - naive_array) - np.abs(
        actual_array - model_array
    )
    generator = np.random.default_rng(seed)
    indices = generator.integers(0, len(paired_difference), size=(samples, len(paired_difference)))
    bootstrapped_means = paired_difference[indices].mean(axis=1)
    alpha = (1.0 - confidence_level) / 2.0
    lower, upper = np.quantile(bootstrapped_means, [alpha, 1.0 - alpha])
    return {
        "samples": int(samples),
        "confidence_level": float(confidence_level),
        "seed": int(seed),
        "mean_improvement": round(float(paired_difference.mean()), 8),
        "lower": round(float(lower), 8),
        "upper": round(float(upper), 8),
    }


def stability_seeds(base_seed: int) -> list[int]:
    """Derive the frozen three-seed Phase 8 protocol from the configured base seed."""
    return [base_seed + offset for offset in range(STABILITY_SEED_COUNT)]


def regression_metrics(
    actual: pd.Series,
    prediction: pd.Series,
    *,
    scale: float,
    naive_mae: float,
) -> dict[str, float]:
    """Calculate reporting metrics on reconstructed raw-close predictions."""
    actual_array = actual.to_numpy(dtype="float64")
    prediction_array = prediction.to_numpy(dtype="float64")
    if len(actual_array) != len(prediction_array) or len(actual_array) == 0:
        raise BaselineError("Metric inputs must be non-empty and have equal lengths")
    error = prediction_array - actual_array
    absolute_error = np.abs(error)
    mae_value = float(absolute_error.mean())
    rmse_value = float(np.sqrt(np.mean(np.square(error))))
    if np.any(actual_array == 0):
        raise BaselineError("MAPE is undefined when actual close is zero")
    mape_value = float(np.mean(absolute_error / np.abs(actual_array)) * 100.0)
    return {
        "mae": round(mae_value, 8),
        "rmse": round(rmse_value, 8),
        "mape_pct": round(mape_value, 8),
        "mase": round(mase(mae_value, scale), 8),
        "skill_score": round(skill_score(mae_value, naive_mae), 8),
    }


def _split_counts(frame: pd.DataFrame) -> dict[str, int]:
    """Return symbol row counts using plain JSON-safe integers."""
    counts = frame.groupby("symbol", observed=True).size()
    return {str(symbol): int(count) for symbol, count in counts.items()}


def load_modeling_history(
    config: Task3Config,
    *,
    master_dir: Path | None = None,
    master_manifest: Path | None = None,
    master_checksums: Path | None = None,
) -> tuple[dict[str, pd.DataFrame], dict[str, Any]]:
    """Load only train/valid values and build lagged targets before splitting.

    The Parquet filter is applied by PyArrow before conversion to pandas.  Rows at
    or after the configured test start are never materialized in Phase 4.
    """
    resolved_master_dir = master_dir or default_master_dir(config.paths.split_dir)
    master_path = resolved_master_dir / FINAL_MASTER_FILENAME
    manifest_path = master_manifest or resolved_master_dir / MASTER_MANIFEST_FILENAME
    checksums_path = master_checksums or resolved_master_dir / MASTER_CHECKSUMS_FILENAME
    checksum_report = verify_master_checksum(master_path, manifest_path, checksums_path)
    test_start = config.evaluation_splits["test"]["start_date"]
    table = parquet.read_table(
        master_path,
        columns=["symbol", "trade_date", "close"],
        filters=[("trade_date", "<", test_start)],
    )
    history = table.to_pandas()
    history["close"] = history["close"].astype("float64")
    history["trade_date"] = pd.to_datetime(history["trade_date"]).dt.date
    history = history.sort_values(["symbol", "trade_date"], kind="stable").reset_index(drop=True)
    if history.empty or history["trade_date"].max() >= test_start:
        raise BaselineError("Phase 4 loader materialized test rows")
    targets = add_targets(history)
    previous_dates = targets.groupby("symbol", observed=True)["trade_date"].shift(1)
    targets["prev_gap_days"] = [
        (current - previous).days if pd.notna(previous) else np.nan
        for current, previous in zip(targets["trade_date"], previous_dates, strict=True)
    ]
    split_frames: dict[str, pd.DataFrame] = {}
    source_counts: dict[str, dict[str, int]] = {}
    for split in INSPECTED_SPLITS:
        window = config.evaluation_splits[split]
        mask = (targets["trade_date"] >= window["start_date"]) & (
            targets["trade_date"] < window["end_date_exclusive"]
        )
        source = targets.loc[mask].copy().reset_index(drop=True)
        source_counts[split] = _split_counts(source)
        if source_counts[split] != EXPECTED_SPLIT_COUNTS[split]:
            raise BaselineError(
                f"{split} counts differ from release: {source_counts[split]}"
            )
        usable = source.dropna(
            subset=["close_prev", "target_level", "target_delta", "prev_gap_days"]
        ).reset_index(drop=True)
        split_frames[split] = usable
    evidence = {
        "master_path": str(master_path),
        "master_sha256": checksum_report["actual_sha256"],
        "test_start": test_start.isoformat(),
        "row_filter": f"trade_date < {test_start.isoformat()}",
        "max_trade_date_loaded": str(targets["trade_date"].max()),
        "source_counts": source_counts,
        "usable_counts": {
            split: _split_counts(frame) for split, frame in split_frames.items()
        },
        "test_values_materialized": False,
    }
    return split_frames, evidence


def _fit_baseline_parameters(train: pd.DataFrame) -> dict[str, float]:
    """Fit drift and mean-delta constants from one symbol's train rows only."""
    ordered = train.sort_values("trade_date", kind="stable")
    elapsed_days = (ordered["trade_date"].iloc[-1] - ordered["trade_date"].iloc[0]).days
    if elapsed_days <= 0:
        raise BaselineError("Drift requires a positive train calendar span")
    return {
        "drift_per_calendar_day": float(
            (ordered["target_level"].iloc[-1] - ordered["target_level"].iloc[0])
            / elapsed_days
        ),
        "mean_delta_per_trading_row": float(ordered["target_delta"].mean()),
    }


def _baseline_predictions(
    frame: pd.DataFrame,
    parameters: Mapping[str, float],
) -> dict[str, pd.Series]:
    """Generate all frozen baseline predictions for one symbol and split."""
    return {
        "naive": naive(frame["close_prev"]),
        "drift": drift(
            frame["close_prev"],
            frame["prev_gap_days"],
            parameters["drift_per_calendar_day"],
        ),
        "mean_delta": mean_delta(
            frame["close_prev"], parameters["mean_delta_per_trading_row"]
        ),
    }


def build_baseline_metrics(
    split_frames: Mapping[str, pd.DataFrame],
    *,
    seed: int,
) -> dict[str, Any]:
    """Evaluate naive, drift and mean-delta on train/valid per symbol."""
    by_symbol: dict[str, Any] = {}
    scales: dict[str, float] = {}
    naive_mae_by_symbol_split: dict[str, dict[str, float]] = {}
    symbols = sorted(set(split_frames["train"]["symbol"]))
    for symbol in symbols:
        symbol_frames = {
            split: split_frames[split].loc[
                split_frames[split]["symbol"] == symbol
            ].reset_index(drop=True)
            for split in INSPECTED_SPLITS
        }
        scale = train_scale(symbol_frames["train"]["target_delta"])
        scales[str(symbol)] = scale
        parameters = _fit_baseline_parameters(symbol_frames["train"])
        naive_mae_by_split = {
            split: float(
                np.abs(
                    symbol_frames[split]["target_level"].to_numpy(dtype="float64")
                    - symbol_frames[split]["close_prev"].to_numpy(dtype="float64")
                ).mean()
            )
            for split in INSPECTED_SPLITS
        }
        naive_mae_by_symbol_split[str(symbol)] = naive_mae_by_split
        split_results: dict[str, Any] = {}
        for split, frame in symbol_frames.items():
            predictions = _baseline_predictions(frame, parameters)
            metrics = {
                name: regression_metrics(
                    frame["target_level"],
                    prediction,
                    scale=scale,
                    naive_mae=naive_mae_by_split[split],
                )
                for name, prediction in predictions.items()
            }
            split_results[split] = {
                "rows": int(len(frame)),
                "actual_close_max": round(float(frame["target_level"].max()), 8),
                "metrics": metrics,
            }
        by_symbol[str(symbol)] = {
            "train_fit_only": True,
            "fit_parameters": {
                name: round(value, 10) for name, value in parameters.items()
            },
            "mase_train_scale": round(scale, 10),
            "splits": split_results,
        }
    return {
        "phase": PHASE_SLUG,
        "evaluated_splits": list(INSPECTED_SPLITS),
        "test_policy": "Test values are not loaded or reported in Phase 4.",
        "definitions": {
            "naive": "close_prev",
            "drift": "close_prev + train calendar-day drift * prev_gap_days",
            "mean_delta": "close_prev + mean train delta",
            "mase": "MAE split / mean(abs(train target_delta)) per symbol",
            "skill_score": "1 - MAE model split / MAE naive same split",
        },
        "seed": int(seed),
        "mase_scale_by_symbol": {
            symbol: round(value, 10) for symbol, value in scales.items()
        },
        "naive_mae_by_symbol_split": {
            symbol: {split: round(value, 10) for split, value in splits.items()}
            for symbol, splits in naive_mae_by_symbol_split.items()
        },
        "by_symbol": by_symbol,
    }


def _reference_model(name: str, seed: int) -> Any:
    """Create one untuned reference estimator with recorded deterministic parameters."""
    parameters = REFERENCE_MODEL_PARAMETERS[name]
    if name == "linear_regression":
        return LinearRegression(**parameters)
    if name == "random_forest":
        return RandomForestRegressor(random_state=seed, **parameters)
    if name == "gradient_boosting":
        return GradientBoostingRegressor(random_state=seed, **parameters)
    raise BaselineError(f"Unknown reference model: {name}")


def _model_run(
    *,
    model_name: str,
    parameterization: str,
    train: pd.DataFrame,
    valid: pd.DataFrame,
    scale: float,
    naive_mae: Mapping[str, float],
    seed: int,
) -> dict[str, Any]:
    """Fit one reference model and report reconstructed-close metrics."""
    estimator = _reference_model(model_name, seed)
    train_features = train[list(REFERENCE_FEATURES)].to_numpy(dtype="float64")
    valid_features = valid[list(REFERENCE_FEATURES)].to_numpy(dtype="float64")
    target_column = "target_level" if parameterization == "level" else "target_delta"
    estimator.fit(train_features, train[target_column].to_numpy(dtype="float64"))
    raw_train_prediction = pd.Series(estimator.predict(train_features), index=train.index)
    raw_valid_prediction = pd.Series(estimator.predict(valid_features), index=valid.index)
    if parameterization == "delta":
        train_prediction = reconstruct_from_delta(train["close_prev"], raw_train_prediction)
        valid_prediction = reconstruct_from_delta(valid["close_prev"], raw_valid_prediction)
    else:
        train_prediction = raw_train_prediction.rename("prediction")
        valid_prediction = raw_valid_prediction.rename("prediction")
    split_results: dict[str, Any] = {}
    for split, frame, prediction in (
        ("train", train, train_prediction),
        ("valid", valid, valid_prediction),
    ):
        split_results[split] = {
            "metrics": regression_metrics(
                frame["target_level"],
                prediction,
                scale=scale,
                naive_mae=naive_mae[split],
            ),
            "predicted_close_max": round(float(prediction.max()), 8),
            "actual_close_max": round(float(frame["target_level"].max()), 8),
            "target_train_max": round(float(train[target_column].max()), 8),
        }
    naive_valid = naive(valid["close_prev"])
    split_results["valid"]["paired_bootstrap_vs_naive"] = paired_bootstrap_ci(
        valid["target_level"],
        valid_prediction,
        naive_valid,
        seed=seed,
    )
    return {
        "model": model_name,
        "parameterization": parameterization,
        "features": list(REFERENCE_FEATURES),
        "model_parameters": {
            **REFERENCE_MODEL_PARAMETERS[model_name],
            **({"random_state": seed} if model_name != "linear_regression" else {}),
        },
        "splits": split_results,
    }


def _choose_parameterization(model_results: Mapping[str, Mapping[str, Any]]) -> dict[str, Any]:
    """Apply the predeclared validation-only Level/Delta selection rule."""
    valid_mae = {
        parameterization: [
            model_results[model][parameterization]["splits"]["valid"]["metrics"]["mae"]
            for model in REFERENCE_MODELS
        ]
        for parameterization in PARAMETERIZATIONS
    }
    median_mae = {
        parameterization: float(np.median(values))
        for parameterization, values in valid_mae.items()
    }
    delta_relative_gain = 1.0 - (median_mae["delta"] / median_mae["level"])
    delta_wins = sum(
        model_results[model]["delta"]["splits"]["valid"]["metrics"]["mae"]
        < model_results[model]["level"]["splits"]["valid"]["metrics"]["mae"]
        - FLOAT_TOLERANCE
        for model in REFERENCE_MODELS
    )
    forest_level = model_results["random_forest"]["level"]["splits"]["valid"]
    forest_level_capped = bool(
        forest_level["actual_close_max"] > forest_level["target_train_max"]
        and forest_level["predicted_close_max"] <= forest_level["target_train_max"] + 1e-8
    )
    if delta_relative_gain >= PARAMETERIZATION_MAE_MARGIN:
        selected = "delta"
        reason = "Delta median validation MAE is at least 2% lower than Level."
    elif delta_relative_gain <= -PARAMETERIZATION_MAE_MARGIN:
        selected = "level"
        reason = "Level median validation MAE is at least 2% lower than Delta."
    elif delta_wins >= 2 and forest_level_capped and median_mae["delta"] <= median_mae["level"]:
        selected = "delta"
        reason = (
            "Results are within 2%, but Delta wins a majority of reference models and"
            " avoids the observed Random Forest Level ceiling."
        )
    else:
        selected = "level"
        reason = "Results are within 2%; Level is selected as the simpler reporting-scale target."
    return {
        "selected": selected,
        "reason": reason,
        "selection_split": "valid",
        "median_valid_mae": {
            name: round(value, 8) for name, value in median_mae.items()
        },
        "delta_relative_mae_gain": round(delta_relative_gain, 8),
        "delta_pairwise_model_wins": int(delta_wins),
        "reference_model_count": len(REFERENCE_MODELS),
        "random_forest_level_capped": forest_level_capped,
        "close_result_margin": PARAMETERIZATION_MAE_MARGIN,
    }


def compare_parameterization(
    split_frames: Mapping[str, pd.DataFrame],
    baseline_metrics: Mapping[str, Any],
    *,
    seed: int,
) -> dict[str, Any]:
    """Compare Level and Delta under identical models, features, splits and seed."""
    by_symbol: dict[str, Any] = {}
    selected: dict[str, str] = {}
    symbols = sorted(set(split_frames["train"]["symbol"]))
    for symbol in symbols:
        train = split_frames["train"].loc[
            split_frames["train"]["symbol"] == symbol
        ].reset_index(drop=True)
        valid = split_frames["valid"].loc[
            split_frames["valid"]["symbol"] == symbol
        ].reset_index(drop=True)
        scale = float(baseline_metrics["mase_scale_by_symbol"][str(symbol)])
        naive_mae = baseline_metrics["naive_mae_by_symbol_split"][str(symbol)]
        model_results: dict[str, Any] = {}
        for model_name in REFERENCE_MODELS:
            model_results[model_name] = {
                parameterization: _model_run(
                    model_name=model_name,
                    parameterization=parameterization,
                    train=train,
                    valid=valid,
                    scale=scale,
                    naive_mae=naive_mae,
                    seed=seed,
                )
                for parameterization in PARAMETERIZATIONS
            }
        decision = _choose_parameterization(model_results)
        selected[str(symbol)] = decision["selected"]
        by_symbol[str(symbol)] = {
            "decision": decision,
            "models": model_results,
        }
    return {
        "phase": PHASE_SLUG,
        "comparison_protocol": {
            "features": list(REFERENCE_FEATURES),
            "models": list(REFERENCE_MODELS),
            "parameterizations": list(PARAMETERIZATIONS),
            "same_seed": int(seed),
            "reporting_scale": "reconstructed raw close in THB",
            "selection_split": "valid",
            "test_values_used": False,
        },
        "selection_rule": {
            "material_mae_margin": PARAMETERIZATION_MAE_MARGIN,
            "close_results_default": "level",
            "delta_close_result_exception": (
                "Delta wins at least two reference models, Random Forest Level is capped,"
                " and Delta median MAE is no worse."
            ),
        },
        "selected_parameterization_by_symbol": selected,
        "by_symbol": by_symbol,
    }


def run_baselines(
    config: Task3Config,
    logger: logging.Logger,
    *,
    master_dir: Path | None = None,
    master_manifest: Path | None = None,
    master_checksums: Path | None = None,
) -> int:
    """Run Phase 4, write immutable metrics/comparison artifacts and a manifest."""
    started = datetime.now(UTC)
    output_dir = config.output_dir(BASELINE_PHASE)
    output_dir.mkdir(parents=True, exist_ok=False)
    resolved_master_dir = master_dir or default_master_dir(config.paths.split_dir)
    logger.info(
        "workload=%s master=%s output=%s",
        BASELINE_PHASE,
        resolved_master_dir / FINAL_MASTER_FILENAME,
        output_dir,
    )
    split_frames, loading_evidence = load_modeling_history(
        config,
        master_dir=resolved_master_dir,
        master_manifest=master_manifest,
        master_checksums=master_checksums,
    )
    baseline_metrics = build_baseline_metrics(split_frames, seed=config.seed)
    baseline_metrics["loading_evidence"] = loading_evidence
    comparison = compare_parameterization(
        split_frames,
        baseline_metrics,
        seed=config.seed,
    )
    baseline_path = output_dir / BASELINE_METRICS_FILENAME
    comparison_path = output_dir / PARAMETERIZATION_FILENAME
    write_new(baseline_path, json_bytes(baseline_metrics))
    write_new(comparison_path, json_bytes(comparison))
    outputs = {
        BASELINE_METRICS_FILENAME: file_sha256(baseline_path),
        PARAMETERIZATION_FILENAME: file_sha256(comparison_path),
    }
    master_path = resolved_master_dir / FINAL_MASTER_FILENAME
    manifest_path = master_manifest or resolved_master_dir / MASTER_MANIFEST_FILENAME
    checksums_path = master_checksums or resolved_master_dir / MASTER_CHECKSUMS_FILENAME
    manifest = build_run_manifest(
        run_id=config.run_id,
        phase=PHASE_SLUG,
        code_version=config.code_version,
        config_sha256=config.config_sha256,
        inputs={
            str(config.paths.config_path): config.config_sha256,
            str(config.paths.symbols_path): config.symbols_sha256,
            str(master_path): loading_evidence["master_sha256"],
            str(manifest_path): file_sha256(manifest_path),
            str(checksums_path): file_sha256(checksums_path),
        },
        outputs=outputs,
        seed=config.seed,
        status="PASS",
        extra={
            "evaluated_splits": list(INSPECTED_SPLITS),
            "test_values_used": False,
            "reference_features": list(REFERENCE_FEATURES),
            "reference_models": list(REFERENCE_MODELS),
            "selected_parameterization_by_symbol": comparison[
                "selected_parameterization_by_symbol"
            ],
            "mase_scale_by_symbol": baseline_metrics["mase_scale_by_symbol"],
            "acceptance_protocol": {
                "bootstrap_samples": BOOTSTRAP_SAMPLES,
                "confidence_level": CONFIDENCE_LEVEL,
                "skill_threshold": PRACTICAL_SKILL_THRESHOLD,
                "timeseries_splits": TIMESERIES_SPLITS,
                "stability_seeds": stability_seeds(config.seed),
                "positive_folds_required": POSITIVE_FOLDS_REQUIRED,
                "max_seed_skill_std": MAX_SEED_SKILL_STD,
            },
        },
    )
    run_manifest_path = write_run_manifest(output_dir, manifest)
    elapsed = (datetime.now(UTC) - started).total_seconds()
    logger.info(
        "workload=%s status=PASS selected=%s manifest=%s elapsed_seconds=%.3f",
        BASELINE_PHASE,
        comparison["selected_parameterization_by_symbol"],
        run_manifest_path,
        elapsed,
    )
    print(baseline_path)
    return 0


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    """Parse shared Task 3 arguments plus Final Master V1 path overrides."""
    parser = build_arg_parser(__doc__ or "Task 3 baselines")
    parser.add_argument("--master-dir", type=Path, default=None)
    parser.add_argument("--master-manifest", type=Path, default=None)
    parser.add_argument("--master-checksums", type=Path, default=None)
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    """Run the Phase 4 baseline and target-parameterization workload."""
    args = parse_args(argv)
    config = config_from_args(args)
    logger = configure_logging(run_id=config.run_id, level=config.log_level)
    return run_baselines(
        config,
        logger,
        master_dir=args.master_dir,
        master_manifest=args.master_manifest,
        master_checksums=args.master_checksums,
    )


if __name__ == "__main__":
    raise SystemExit(main())
