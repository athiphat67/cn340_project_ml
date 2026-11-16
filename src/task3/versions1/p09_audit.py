"""Phase 9: leakage and behavioral audit for the frozen Task 3 selection.

The workload replays causal feature checks, retrains frozen finalists against
permuted train targets, and audits only train/validation evidence. Historical
test values and test features remain sealed.
"""

from __future__ import annotations

import argparse
import logging
import warnings
from collections.abc import Mapping, Sequence
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any, Callable

import joblib
import numpy as np
import pandas as pd
from sklearn.exceptions import ConvergenceWarning

from .p00_config import (
    DEFAULT_ACCEPTANCE_ROOT,
    FIELDS_MATRIX_FILENAME,
    Task3Config,
    build_arg_parser,
    config_from_args,
    configure_logging,
    latest_acceptance_dir,
)
from .p04_baselines import BASELINE_METRICS_FILENAME, BASELINE_PHASE, regression_metrics
from .p05_features import (
    FEATURE_PHASE,
    FEATURE_REGISTRY_FILENAME,
    FEATURE_TRAIN_FILENAME,
    FEATURE_VALID_FILENAME,
    FORBIDDEN_FEATURE_SOURCES,
    _read_pretest_history,
    build_features,
    drop_warmup,
    feature_names,
)
from .p06_preprocess import build_pipeline
from .p07_train import EXPERIMENT_PHASE, _registry_for_features
from .p08_tune import (
    FINALIST_MANIFEST_FILENAME,
    SELECTED_MODEL_FILENAME,
    SELECTION_PHASE,
    _build_estimator,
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


AUDIT_PHASE = "audit"
PHASE_SLUG = "phase-9-leakage-and-behavioral-audit"
LEAKAGE_AUDIT_FILENAME = "leakage_audit.json"
SHUFFLED_TARGET_FILENAME = "shuffled_target_report.json"
LAG_COPY_FILENAME = "lag_copy_report.json"
BEHAVIORAL_FILENAME = "behavioral_tests.json"
ABLATION_FILENAME = "ablation_report.json"
TEST_ATTESTATION_FILENAME = "test_untouched_attestation.json"

DELTA_CORRELATION_TOLERANCE = 0.10
LAG_COPY_TOLERANCE = 1e-8
CONSTANT_PRICE_TOLERANCE = 0.50
COHERENT_SHIFT = 10.0
DIRECTIONAL_FAIL_THRESHOLD = 0.50
DIRECTIONAL_NORMAL_THRESHOLD = 0.90
TARGET_FIELDS = frozenset({"target", "target_level", "target_delta", "close_t"})
ALLOWED_MARKET_MATRIX = ("APPROVED", "next_prediction_day")
ALLOWED_CALENDAR_MATRIX = ("APPROVED", "calendar_date")


class AuditError(ValueError):
    """Raised when Phase 9 inputs do not match the frozen upstream contract."""


def _round(value: float) -> float:
    return round(float(value), 8)


def _safe_correlation(left: Sequence[float], right: Sequence[float]) -> float:
    left_array = np.asarray(left, dtype="float64")
    right_array = np.asarray(right, dtype="float64")
    if len(left_array) != len(right_array) or len(left_array) == 0:
        raise AuditError("Correlation inputs must be non-empty and equal length")
    if np.isclose(left_array.std(), 0.0) or np.isclose(right_array.std(), 0.0):
        return 0.0
    return float(np.corrcoef(left_array, right_array)[0, 1])


def _latest_phase_dir(output_root: Path, phase: str) -> Path:
    candidates = sorted(
        directory
        for directory in (output_root / phase).glob("*")
        if (directory / MANIFEST_FILENAME).is_file()
    )
    if not candidates:
        raise FileNotFoundError(f"No {phase} run found under {output_root}")
    return candidates[-1]


def _configured_blind_test_start(config: Task3Config) -> date:
    """Resolve the blind boundary already carried by the approved config object."""
    try:
        return date.fromisoformat(str(config.prediction["blind_test"]["start_date"]))
    except (KeyError, TypeError, ValueError) as error:
        raise AuditError("Approved prediction.blind_test.start_date is missing or invalid") from error


def _verified_json(directory: Path, filename: str) -> tuple[Any, str]:
    manifest = load_json(directory / MANIFEST_FILENAME)
    if manifest.get("status") not in {"PASS", "PASS_WITH_WARNINGS"}:
        raise AuditError(f"Upstream phase is not complete: {directory}")
    path = directory / filename
    actual = file_sha256(path)
    if manifest.get("outputs", {}).get(filename) != actual:
        raise AuditError(f"Checksum mismatch for {path}")
    return load_json(path), actual


def _verified_parquet(directory: Path, filename: str) -> tuple[pd.DataFrame, str]:
    manifest = load_json(directory / MANIFEST_FILENAME)
    path = directory / filename
    actual = file_sha256(path)
    if manifest.get("outputs", {}).get(filename) != actual:
        raise AuditError(f"Checksum mismatch for {path}")
    frame = pd.read_parquet(path)
    frame["trade_date"] = pd.to_datetime(frame["trade_date"]).dt.date
    return frame, actual


def registry_entries(payload: Any) -> list[dict[str, Any]]:
    """Extract the ordered entries from the Phase 5 registry artifact."""
    values = payload.get("features") if isinstance(payload, Mapping) else payload
    if not isinstance(values, list) or not values or not all(isinstance(item, dict) for item in values):
        raise AuditError("Phase 5 feature registry has an invalid structure")
    return [dict(item) for item in values]


def audit_features(
    registry: Sequence[Mapping[str, Any]],
    fields_matrix: Mapping[str, Mapping[str, Any]],
) -> dict[str, Any]:
    """Map every registered feature to approved cutoff fields and source lags."""
    checks = []
    for item in registry:
        name = str(item.get("name", ""))
        feature_class = str(item.get("feature_class", ""))
        sources = [str(value) for value in item.get("source_fields", [])]
        lag = int(item.get("min_source_lag", -1))
        unmapped = sorted(source for source in sources if source not in fields_matrix)
        source_evidence = {
            source: dict(fields_matrix[source])
            for source in sources
            if source in fields_matrix
        }
        expected = (
            ALLOWED_MARKET_MATRIX
            if feature_class == "market_data"
            else ALLOWED_CALENDAR_MATRIX
        )
        matrix_approved = bool(sources) and all(
            (evidence.get("status"), evidence.get("available_when")) == expected
            for evidence in source_evidence.values()
        )
        lag_approved = (
            feature_class == "market_data" and lag >= 1
        ) or (feature_class == "calendar" and lag >= 0)
        forbidden = sorted((set(sources) & FORBIDDEN_FEATURE_SOURCES) | (set(sources) & TARGET_FIELDS))
        passed = bool(
            name
            and feature_class in {"market_data", "calendar"}
            and item.get("available_at_cutoff") is True
            and not unmapped
            and not forbidden
            and matrix_approved
            and lag_approved
        )
        checks.append(
            {
                "name": name,
                "feature_class": feature_class,
                "min_source_lag": lag,
                "source_fields": sources,
                "source_matrix_evidence": source_evidence,
                "unmapped_source_fields": unmapped,
                "forbidden_source_fields": forbidden,
                "matrix_approved": matrix_approved,
                "lag_approved": lag_approved,
                "passed": passed,
            }
        )
    all_passed = bool(checks) and all(item["passed"] for item in checks)
    return {
        "status": "PASS" if all_passed else "FAIL",
        "mapped_feature_count": sum(item["passed"] for item in checks),
        "registered_feature_count": len(checks),
        "features": checks,
    }


def evaluate_shuffled_result(
    *,
    shuffled_skill: float,
    delta_correlation: float,
    shuffled_mae: float,
    unshuffled_mae: float,
) -> dict[str, Any]:
    """Apply the approved Phase 9 shuffled-target thresholds."""
    gates = {
        "no_positive_skill": float(shuffled_skill) <= 0.0,
        "near_zero_delta_correlation": abs(float(delta_correlation)) <= DELTA_CORRELATION_TOLERANCE,
        "not_better_than_unshuffled": float(shuffled_mae) >= float(unshuffled_mae),
    }
    return {
        "thresholds": {
            "maximum_skill": 0.0,
            "maximum_absolute_delta_correlation": DELTA_CORRELATION_TOLERANCE,
            "minimum_mae_relative_to_unshuffled": "shuffled_mae >= unshuffled_mae",
        },
        "gates": gates,
        "passed": all(gates.values()),
    }


def shuffled_target_test(
    train: pd.DataFrame,
    valid: pd.DataFrame,
    registry: Sequence[Mapping[str, Any]],
    finalists: Sequence[Mapping[str, Any]],
    evaluations: Mapping[str, Mapping[str, Any]],
    baseline_metrics: Mapping[str, Any],
    *,
    seed: int = 42,
) -> dict[str, Any]:
    """Retrain each frozen finalist after within-symbol target permutation."""
    records = []
    for finalist in finalists:
        symbol = str(finalist["symbol"])
        features = [str(value) for value in finalist["features"]]
        symbol_train = train.loc[train["symbol"] == symbol].copy().reset_index(drop=True)
        symbol_valid = valid.loc[valid["symbol"] == symbol].copy().reset_index(drop=True)
        shuffled_target = symbol_train["target_delta"].to_numpy(dtype="float64").copy()
        np.random.default_rng(seed).shuffle(shuffled_target)
        family = str(finalist["model_family"])
        pipeline = build_pipeline(
            family,
            _build_estimator(family, finalist["parameters"], seed=seed),
            registry=_registry_for_features(registry, features),
        )
        with warnings.catch_warnings(record=True) as captured:
            warnings.simplefilter("always")
            pipeline.fit(symbol_train[features], shuffled_target)
        convergence_warnings = [
            str(item.message) for item in captured if item.category is ConvergenceWarning
        ]
        predicted_delta = np.asarray(pipeline.predict(symbol_valid[features]), dtype="float64")
        predicted_close = symbol_valid["close_prev"].to_numpy(dtype="float64") + predicted_delta
        naive_mae = float(
            baseline_metrics["naive_mae_by_symbol_split"][symbol]["valid"]
        )
        metrics = regression_metrics(
            symbol_valid["target_level"],
            pd.Series(predicted_close),
            scale=float(baseline_metrics["mase_scale_by_symbol"][symbol]),
            naive_mae=naive_mae,
        )
        delta_correlation = _safe_correlation(
            predicted_delta,
            symbol_valid["target_delta"].to_numpy(dtype="float64"),
        )
        unshuffled = evaluations[str(finalist["finalist_id"])]
        decision = evaluate_shuffled_result(
            shuffled_skill=float(metrics["skill_score"]),
            delta_correlation=delta_correlation,
            shuffled_mae=float(metrics["mae"]),
            unshuffled_mae=float(unshuffled["validation_metrics"]["mae"]),
        )
        records.append(
            {
                "finalist_id": finalist["finalist_id"],
                "symbol": symbol,
                "model_family": family,
                "feature_bundle": finalist["feature_bundle"],
                "permutation_scope": "train target_delta within symbol",
                "permutation_seed": seed,
                "train_rows": int(len(symbol_train)),
                "validation_rows": int(len(symbol_valid)),
                "shuffled_validation_metrics": metrics,
                "predicted_delta_actual_delta_correlation": _round(delta_correlation),
                "unshuffled_validation_mae": float(unshuffled["validation_metrics"]["mae"]),
                "convergence_warnings": convergence_warnings,
                "decision": decision,
            }
        )
    return {
        "phase": PHASE_SLUG,
        "status": "PASS" if records and all(item["decision"]["passed"] for item in records) else "FAIL",
        "scope": "Frozen Ridge/MLP finalists; this audit cannot change the Phase 8 selection.",
        "finalists": records,
        "test_values_used": False,
    }


def lag1_copy_test(
    predictions: pd.DataFrame,
    *,
    tolerance: float = LAG_COPY_TOLERANCE,
) -> dict[str, Any]:
    """Calculate raw-price and delta diagnostics against persistence."""
    required = {"actual_close", "close_prev", "actual_delta", "predicted_delta", "predicted_close"}
    missing = sorted(required - set(predictions))
    if missing or predictions.empty:
        raise AuditError(f"Lag-copy input is incomplete: missing={missing}")
    actual = predictions["actual_close"].to_numpy(dtype="float64")
    previous = predictions["close_prev"].to_numpy(dtype="float64")
    predicted = predictions["predicted_close"].to_numpy(dtype="float64")
    actual_delta = predictions["actual_delta"].to_numpy(dtype="float64")
    predicted_delta = predictions["predicted_delta"].to_numpy(dtype="float64")
    equal_proportion = float(np.mean(np.abs(predicted - previous) <= tolerance))
    naive_mae = float(np.mean(np.abs(actual - previous)))
    model_mae = float(np.mean(np.abs(actual - predicted)))
    delta_nonzero = actual_delta != 0.0
    sign_accuracy = float(
        np.mean(np.sign(predicted_delta[delta_nonzero]) == np.sign(actual_delta[delta_nonzero]))
    ) if delta_nonzero.any() else 0.0
    mean_abs_delta = float(np.mean(np.abs(predicted_delta)))
    return {
        "rows": int(len(predictions)),
        "tolerance": tolerance,
        "price_prediction_close_prev_correlation": _round(_safe_correlation(predicted, previous)),
        "mae_to_naive": _round(np.mean(np.abs(predicted - previous))),
        "mean_absolute_predicted_delta": _round(mean_abs_delta),
        "predicted_actual_delta_correlation": _round(_safe_correlation(predicted_delta, actual_delta)),
        "delta_sign_accuracy": _round(sign_accuracy),
        "equal_to_naive_proportion": _round(equal_proportion),
        "model_mae": _round(model_mae),
        "naive_mae": _round(naive_mae),
        "skill_score": _round(1.0 - model_mae / naive_mae),
        "behavior": "lag_copy" if equal_proportion >= 1.0 - tolerance and mean_abs_delta <= tolerance else "distinct_from_naive",
    }


def evaluate_behavioral_predictions(
    *,
    original: Sequence[float],
    reordered_restored: Sequence[float],
    constant_predictions: Sequence[float],
    constant_price: float,
    shifted: Sequence[float],
    shift: float = COHERENT_SHIFT,
) -> dict[str, Any]:
    """Evaluate invariance, minimum functionality, and coherent-shift behavior."""
    original_array = np.asarray(original, dtype="float64")
    reordered_array = np.asarray(reordered_restored, dtype="float64")
    constant_array = np.asarray(constant_predictions, dtype="float64")
    shifted_array = np.asarray(shifted, dtype="float64")
    if len(original_array) == 0 or len(original_array) != len(reordered_array) or len(original_array) != len(shifted_array):
        raise AuditError("Behavioral prediction arrays are empty or misaligned")
    invariance_error = np.abs(original_array - reordered_array)
    constant_error = np.abs(constant_array - float(constant_price))
    movement = shifted_array - original_array
    equivariance = movement - float(shift)
    directional_proportion = float(np.mean(movement > 0.0))
    if directional_proportion >= DIRECTIONAL_NORMAL_THRESHOLD:
        classification = "normal"
    elif directional_proportion >= DIRECTIONAL_FAIL_THRESHOLD:
        classification = "observation"
    else:
        classification = "fail"
    invariance_passed = bool(np.all(invariance_error <= LAG_COPY_TOLERANCE))
    constant_passed = bool(np.all(constant_error <= CONSTANT_PRICE_TOLERANCE))
    directional_passed = classification != "fail"
    status = "PASS" if invariance_passed and constant_passed and directional_passed else "FAIL"
    return {
        "status": status,
        "invariance": {
            "tolerance": LAG_COPY_TOLERANCE,
            "max_absolute_error": _round(invariance_error.max()),
            "passed": invariance_passed,
        },
        "minimum_functionality": {
            "constant_price": float(constant_price),
            "tolerance_thb": CONSTANT_PRICE_TOLERANCE,
            "max_absolute_error_thb": _round(constant_error.max()),
            "passed": constant_passed,
        },
        "directional": {
            "coherent_shift_thb": float(shift),
            "prediction_increase_proportion": _round(directional_proportion),
            "classification": classification,
            "passed": directional_passed,
            "equivariance_error": {
                "mean": _round(equivariance.mean()),
                "median": _round(np.median(equivariance)),
                "mae": _round(np.mean(np.abs(equivariance))),
                "p95_absolute": _round(np.percentile(np.abs(equivariance), 95)),
            },
        },
    }


def behavioral_tests(
    valid: pd.DataFrame,
    shifted_valid: pd.DataFrame,
    finalists: Sequence[Mapping[str, Any]],
    model_loader: Callable[[Mapping[str, Any]], Any],
    selected_by_symbol: Mapping[str, Mapping[str, Any]],
    *,
    seed: int = 42,
) -> dict[str, Any]:
    """Run primary selected-model gates and diagnostic finalist behavior tests."""
    selected_results = []
    finalist_results = []
    generator = np.random.default_rng(seed)
    for symbol, decision in sorted(selected_by_symbol.items()):
        symbol_valid = valid.loc[valid["symbol"] == symbol].copy().reset_index(drop=True)
        symbol_shifted = shifted_valid.loc[shifted_valid["symbol"] == symbol].copy().reset_index(drop=True)
        if not symbol_valid[["symbol", "trade_date"]].equals(symbol_shifted[["symbol", "trade_date"]]):
            raise AuditError(f"Coherent-shift keys no longer align for {symbol}")
        if decision.get("selected_type") != "naive":
            raise AuditError("Phase 9 primary gate currently expects the frozen naive selection")
        original = symbol_valid["close_prev"].to_numpy(dtype="float64")
        order = generator.permutation(len(symbol_valid))
        reordered = original[order][np.argsort(order)]
        constant_price = float(symbol_valid["close_prev"].median())
        shifted = symbol_shifted["close_prev"].to_numpy(dtype="float64")
        result = evaluate_behavioral_predictions(
            original=original,
            reordered_restored=reordered,
            constant_predictions=np.full(8, constant_price),
            constant_price=constant_price,
            shifted=shifted,
        )
        selected_results.append({"symbol": symbol, "selected_type": "naive", **result})

    for finalist in finalists:
        symbol = str(finalist["symbol"])
        features = [str(value) for value in finalist["features"]]
        symbol_valid = valid.loc[valid["symbol"] == symbol].copy().reset_index(drop=True)
        symbol_shifted = shifted_valid.loc[shifted_valid["symbol"] == symbol].copy().reset_index(drop=True)
        pipeline = model_loader(finalist)
        original_delta = np.asarray(pipeline.predict(symbol_valid[features]), dtype="float64")
        original = symbol_valid["close_prev"].to_numpy(dtype="float64") + original_delta
        order = generator.permutation(len(symbol_valid))
        reordered_delta = np.asarray(pipeline.predict(symbol_valid.iloc[order][features]), dtype="float64")
        reordered = (
            symbol_valid.iloc[order]["close_prev"].to_numpy(dtype="float64") + reordered_delta
        )[np.argsort(order)]
        constant_price = float(symbol_valid["close_prev"].median())
        constant_frame = pd.DataFrame(
            {feature: np.full(8, constant_price) for feature in features}
        )
        constant_predictions = constant_price + np.asarray(
            pipeline.predict(constant_frame), dtype="float64"
        )
        shifted_delta = np.asarray(pipeline.predict(symbol_shifted[features]), dtype="float64")
        shifted = symbol_shifted["close_prev"].to_numpy(dtype="float64") + shifted_delta
        result = evaluate_behavioral_predictions(
            original=original,
            reordered_restored=reordered,
            constant_predictions=constant_predictions,
            constant_price=constant_price,
            shifted=shifted,
        )
        finalist_results.append(
            {
                "finalist_id": finalist["finalist_id"],
                "symbol": symbol,
                "scope": "diagnostic_only",
                **result,
            }
        )
    primary_passed = bool(selected_results) and all(item["status"] == "PASS" for item in selected_results)
    return {
        "phase": PHASE_SLUG,
        "status": "PASS" if primary_passed else "FAIL",
        "primary_gate": "Phase 8 selected naive persistence per symbol",
        "selected_models": selected_results,
        "frozen_finalists_diagnostic_only": finalist_results,
        "test_values_used": False,
    }


def ablation(finalists: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Explain why the selected F0 bundle has no valid non-empty ablation."""
    bundles = sorted({str(item["feature_bundle"]) for item in finalists})
    feature_sets = sorted({tuple(str(value) for value in item["features"]) for item in finalists})
    applicable = not (bundles == ["F0"] and feature_sets == [("close_lag_1",)])
    return {
        "phase": PHASE_SLUG,
        "status": "NOT_APPLICABLE" if not applicable else "REQUIRES_UPSTREAM_REVIEW",
        "applicable": applicable,
        "selected_bundles": bundles,
        "selected_feature_sets": [list(values) for values in feature_sets],
        "reason": (
            "F0 contains only close_lag_1; removing it leaves an empty model input. "
            "Phase 9 ablation is explanatory and cannot alter the frozen selection."
            if not applicable
            else "A non-empty ablation exists and must be defined before changing selection."
        ),
        "test_values_used": False,
    }


def audit_boundaries(
    train: pd.DataFrame,
    valid: pd.DataFrame,
    *,
    test_start: date,
    blind_test_start: date,
) -> dict[str, Any]:
    """Check train/validation chronology without opening sealed split values."""
    train_dates = pd.to_datetime(train["trade_date"]).dt.date
    valid_dates = pd.to_datetime(valid["trade_date"]).dt.date
    all_dates = pd.concat([pd.Series(train_dates), pd.Series(valid_dates)], ignore_index=True)
    checks = {
        "train_valid_dates_disjoint": set(train_dates).isdisjoint(set(valid_dates)),
        "train_precedes_validation": train_dates.max() < valid_dates.min(),
        "no_historical_test_rows": bool((all_dates < test_start).all()),
        "no_blind_test_rows": bool((all_dates < blind_test_start).all()),
    }
    return {
        "status": "PASS" if all(checks.values()) else "FAIL",
        "configured_test_start": test_start.isoformat(),
        "configured_blind_test_start": blind_test_start.isoformat(),
        "max_date_checked": all_dates.max().isoformat(),
        "rows_checked": int(len(all_dates)),
        "checks": checks,
    }


def audit_parquet_artifact_dates(
    directories: Sequence[Path],
    *,
    test_start: date,
    blind_test_start: date,
) -> dict[str, Any]:
    """Verify dates in every declared pre-test Parquet output from prior phases."""
    forbidden_split_name = "test" + ".parquet"
    records = []
    for directory in directories:
        manifest = load_json(directory / MANIFEST_FILENAME)
        for relative, declared_sha in manifest.get("outputs", {}).items():
            if not str(relative).endswith(".parquet"):
                continue
            if forbidden_split_name in str(relative):
                raise AuditError(f"Sealed split path declared by upstream manifest: {relative}")
            path = directory / str(relative)
            actual_sha = file_sha256(path)
            if actual_sha != declared_sha:
                raise AuditError(f"Parquet artifact checksum mismatch: {path}")
            dates = pd.to_datetime(pd.read_parquet(path, columns=["trade_date"])["trade_date"]).dt.date
            if dates.empty:
                raise AuditError(f"Parquet artifact has no rows: {path}")
            records.append(
                {
                    "phase": manifest.get("phase"),
                    "path": str(path),
                    "sha256": actual_sha,
                    "rows": int(len(dates)),
                    "min_trade_date": dates.min().isoformat(),
                    "max_trade_date": dates.max().isoformat(),
                    "no_historical_test_rows": bool((dates < test_start).all()),
                    "no_blind_test_rows": bool((dates < blind_test_start).all()),
                }
            )
    passed = bool(records) and all(
        item["no_historical_test_rows"] and item["no_blind_test_rows"]
        for item in records
    )
    return {
        "status": "PASS" if passed else "FAIL",
        "parquet_artifact_count": len(records),
        "artifacts": records,
    }


def _aligned_feature_values(frame: pd.DataFrame) -> pd.DataFrame:
    columns = ["symbol", "trade_date", *feature_names()]
    return frame[columns].sort_values(["symbol", "trade_date"], kind="stable").reset_index(drop=True)


def _feature_frames_equal(left: pd.DataFrame, right: pd.DataFrame, *, tolerance: float = 1e-12) -> bool:
    left_ordered = _aligned_feature_values(left)
    right_ordered = _aligned_feature_values(right)
    if not left_ordered[["symbol", "trade_date"]].equals(right_ordered[["symbol", "trade_date"]]):
        return False
    return bool(
        np.allclose(
            left_ordered[list(feature_names())].to_numpy(dtype="float64"),
            right_ordered[list(feature_names())].to_numpy(dtype="float64"),
            rtol=0.0,
            atol=tolerance,
            equal_nan=True,
        )
    )


def replay_causal_suite(
    history: pd.DataFrame,
    registry: Sequence[Mapping[str, Any]],
    *,
    registry_sha256: str,
    expected_registry_sha256: str,
) -> tuple[dict[str, Any], pd.DataFrame]:
    """Replay the frozen eight-test causal suite against the actual feature code."""
    baseline = build_features(history)
    usable, _ = drop_warmup(baseline)
    symbols = sorted(history["symbol"].astype(str).unique())
    primary = symbols[0]
    primary_rows = history.loc[history["symbol"] == primary].sort_values("trade_date").reset_index(drop=True)
    anchor = max(30, len(primary_rows) // 2)
    prefix = primary_rows.iloc[: anchor + 1].copy()
    full_prefix = baseline.loc[
        (baseline["symbol"] == primary) & (baseline["trade_date"] <= prefix["trade_date"].max())
    ]
    prefix_built = build_features(prefix)

    future_mutated = history.copy()
    future_mask = (future_mutated["symbol"] == primary) & (
        pd.to_datetime(future_mutated["trade_date"]).dt.date > prefix["trade_date"].max()
    )
    future_mutated.loc[future_mask, ["open", "high", "low", "close"]] += 1000.0
    future_built = build_features(future_mutated)
    future_before = future_built.loc[
        (future_built["symbol"] == primary) & (future_built["trade_date"] <= prefix["trade_date"].max())
    ]

    current_mutated = history.copy()
    current_date = prefix.iloc[-1]["trade_date"]
    current_mask = (current_mutated["symbol"] == primary) & (
        pd.to_datetime(current_mutated["trade_date"]).dt.date == current_date
    )
    current_mutated.loc[current_mask, ["open", "high", "low", "close", "volume"]] *= 1.5
    current_built = build_features(current_mutated)
    baseline_current = baseline.loc[(baseline["symbol"] == primary) & (baseline["trade_date"] == current_date)]
    mutated_current = current_built.loc[(current_built["symbol"] == primary) & (current_built["trade_date"] == current_date)]

    isolated_mutated = history.copy()
    isolated_mutated.loc[isolated_mutated["symbol"] == primary, "close"] *= 1.25
    isolated_built = build_features(isolated_mutated)
    other_symbols = [symbol for symbol in symbols if symbol != primary]
    baseline_other = baseline.loc[baseline["symbol"].isin(other_symbols)]
    isolated_other = isolated_built.loc[isolated_built["symbol"].isin(other_symbols)]

    shuffled_input = history.sample(frac=1.0, random_state=42).reset_index(drop=True)
    shuffled_built = build_features(shuffled_input)
    first_valid_date = usable["trade_date"].min()
    carryover_reference = baseline.loc[baseline["trade_date"] == first_valid_date]
    carryover_replay = build_features(history.loc[pd.to_datetime(history["trade_date"]).dt.date <= first_valid_date])
    carryover_candidate = carryover_replay.loc[carryover_replay["trade_date"] == first_valid_date]
    checks = {
        "prefix_equivalence": _feature_frames_equal(full_prefix, prefix_built),
        "future_mutation_invariance": _feature_frames_equal(full_prefix, future_before),
        "current_row_mutation_invariance": _feature_frames_equal(baseline_current, mutated_current),
        "cross_symbol_isolation": _feature_frames_equal(baseline_other, isolated_other),
        "input_order_invariance": _feature_frames_equal(baseline, shuffled_built),
        "train_valid_carryover": _feature_frames_equal(carryover_reference, carryover_candidate),
        "finite_output_after_warmup": bool(np.isfinite(usable[list(feature_names())].to_numpy(dtype="float64")).all()),
        "registry_checksum_matches_selected_bundle": registry_sha256 == expected_registry_sha256,
    }
    return (
        {
            "status": "PASS" if all(checks.values()) else "FAIL",
            "checks": checks,
            "registered_feature_count": len(registry),
            "selected_bundle_registry_sha256": expected_registry_sha256,
            "actual_registry_sha256": registry_sha256,
            "test_values_used": False,
        },
        usable,
    )


def _coherent_shift_features(history: pd.DataFrame, *, shift: float) -> pd.DataFrame:
    shifted = history.copy()
    shifted[["open", "high", "low", "close"]] = (
        shifted[["open", "high", "low", "close"]].astype("float64") + float(shift)
    )
    built = build_features(shifted)
    usable, _ = drop_warmup(built)
    return usable


def _model_loader(selection_dir: Path) -> Callable[[Mapping[str, Any]], Any]:
    def load(finalist: Mapping[str, Any]) -> Any:
        path = selection_dir / str(finalist["model_path"])
        actual = file_sha256(path)
        if actual != finalist["model_sha256"]:
            raise AuditError(f"Frozen finalist checksum mismatch: {path}")
        return joblib.load(path)

    return load


def _lag_copy_report(
    selection_dir: Path,
    selected: Mapping[str, Any],
) -> dict[str, Any]:
    manifest = load_json(selection_dir / MANIFEST_FILENAME)
    reports = []
    for evaluation in selected["finalist_evaluations"]:
        relative = str(evaluation["validation_predictions_path"])
        path = selection_dir / relative
        if file_sha256(path) != manifest.get("outputs", {}).get(relative):
            raise AuditError(f"Validation prediction checksum mismatch: {path}")
        frame = pd.read_parquet(path)
        reports.append(
            {
                "id": evaluation["finalist_id"],
                "symbol": evaluation["symbol"],
                "selected": False,
                **lag1_copy_test(frame),
            }
        )
    for symbol, decision in sorted(selected["selection_by_symbol"].items()):
        evaluation = next(item for item in selected["finalist_evaluations"] if item["symbol"] == symbol)
        source = pd.read_parquet(selection_dir / evaluation["validation_predictions_path"])
        source["predicted_delta"] = 0.0
        source["predicted_close"] = source["close_prev"]
        reports.append(
            {
                "id": f"{symbol.lower()}-selected-naive",
                "symbol": symbol,
                "selected": True,
                **lag1_copy_test(source),
            }
        )
    return {
        "phase": PHASE_SLUG,
        "status": "PASS",
        "interpretation": "Price correlation with close_prev is descriptive; delta diagnostics and MAE skill determine behavior.",
        "models": reports,
        "test_values_used": False,
    }


def _manifest_seal_audit(directories: Sequence[Path]) -> tuple[dict[str, Any], dict[str, str]]:
    records = []
    inputs = {}
    passed = True
    forbidden_split_name = "test" + ".parquet"
    for directory in directories:
        path = directory / MANIFEST_FILENAME
        manifest = load_json(path)
        inputs[str(path)] = file_sha256(path)
        paths = [*manifest.get("inputs", {}).keys(), *manifest.get("outputs", {}).keys()]
        flags = {
            key: manifest.get(key)
            for key in ("test_values_used", "test_features_materialized", "external_validation_values_used")
            if key in manifest
        }
        no_forbidden_path = all(forbidden_split_name not in str(value) for value in paths)
        seal_flags_pass = all(
            value is False
            for key, value in flags.items()
            if key in {"test_values_used", "test_features_materialized"}
        )
        record_passed = no_forbidden_path and seal_flags_pass and manifest.get("status") in {"PASS", "PASS_WITH_WARNINGS"}
        passed &= record_passed
        records.append(
            {
                "phase": manifest.get("phase"),
                "run_id": manifest.get("run_id"),
                "manifest_path": str(path),
                "manifest_sha256": inputs[str(path)],
                "seal_flags": flags,
                "sealed_split_path_absent": no_forbidden_path,
                "passed": record_passed,
            }
        )
    return (
        {
            "status": "PASS" if passed else "FAIL",
            "evidence_scope": "Manifest/checksum/access-attestation evidence; not an OS-level historical file-access audit.",
            "manifests": records,
            "test_values_used_by_phase9": False,
            "test_features_materialized_by_phase9": False,
        },
        inputs,
    )


def run_audit(
    config: Task3Config,
    logger: logging.Logger,
    *,
    features_dir: Path | None = None,
    baseline_dir: Path | None = None,
    experiments_dir: Path | None = None,
    selection_dir: Path | None = None,
    fields_matrix: Path | None = None,
) -> int:
    """Run the complete Phase 9 gate and write immutable audit evidence."""
    started = datetime.now(UTC)
    if config.seed != 42:
        raise AuditError("Phase 9 protocol is frozen to seed 42")
    resolved_features = features_dir or _latest_phase_dir(config.paths.output_root, FEATURE_PHASE)
    resolved_baseline = baseline_dir or _latest_phase_dir(config.paths.output_root, BASELINE_PHASE)
    resolved_experiments = experiments_dir or _latest_phase_dir(config.paths.output_root, EXPERIMENT_PHASE)
    resolved_selection = selection_dir or _latest_phase_dir(config.paths.output_root, SELECTION_PHASE)
    matrix_path = fields_matrix or latest_acceptance_dir(DEFAULT_ACCEPTANCE_ROOT) / FIELDS_MATRIX_FILENAME
    output_dir = config.output_dir(AUDIT_PHASE)
    output_dir.mkdir(parents=True, exist_ok=False)

    registry_payload, registry_sha = _verified_json(resolved_features, FEATURE_REGISTRY_FILENAME)
    registry = registry_entries(registry_payload)
    train, train_sha = _verified_parquet(resolved_features, FEATURE_TRAIN_FILENAME)
    valid, valid_sha = _verified_parquet(resolved_features, FEATURE_VALID_FILENAME)
    baseline, baseline_sha = _verified_json(resolved_baseline, BASELINE_METRICS_FILENAME)
    finalists_payload, finalists_sha = _verified_json(resolved_selection, FINALIST_MANIFEST_FILENAME)
    selected, selected_sha = _verified_json(resolved_selection, SELECTED_MODEL_FILENAME)
    matrix = load_json(matrix_path)
    matrix_sha = file_sha256(matrix_path)
    finalists = finalists_payload["finalists"]
    evaluations = {
        str(item["finalist_id"]): item for item in selected["finalist_evaluations"]
    }
    expected_registry_hashes = {str(item["feature_registry_sha256"]) for item in finalists}
    if len(expected_registry_hashes) != 1:
        raise AuditError("Frozen finalists do not share one feature registry checksum")

    history, loading = _read_pretest_history(config)
    feature_audit = audit_features(registry, matrix)
    causal, recomputed = replay_causal_suite(
        history,
        registry,
        registry_sha256=registry_sha,
        expected_registry_sha256=next(iter(expected_registry_hashes)),
    )
    shifted = _coherent_shift_features(history, shift=COHERENT_SHIFT)
    valid_window = config.evaluation_splits["valid"]
    recomputed_valid = recomputed.loc[
        (recomputed["trade_date"] >= valid_window["start_date"])
        & (recomputed["trade_date"] < valid_window["end_date_exclusive"])
    ].reset_index(drop=True)
    shifted_valid = shifted.loc[
        (shifted["trade_date"] >= valid_window["start_date"])
        & (shifted["trade_date"] < valid_window["end_date_exclusive"])
    ].reset_index(drop=True)
    causal["checks"]["phase5_valid_replay_matches"] = _feature_frames_equal(valid, recomputed_valid)
    causal["status"] = "PASS" if all(causal["checks"].values()) else "FAIL"

    shuffled_report = shuffled_target_test(
        train,
        valid,
        registry,
        finalists,
        evaluations,
        baseline,
        seed=config.seed,
    )
    lag_report = _lag_copy_report(resolved_selection, selected)
    behavior_report = behavioral_tests(
        valid,
        shifted_valid,
        finalists,
        _model_loader(resolved_selection),
        selected["selection_by_symbol"],
        seed=config.seed,
    )
    ablation_report = ablation(finalists)
    test_start = config.evaluation_splits["test"]["start_date"]
    blind_test_start = _configured_blind_test_start(config)
    boundary = audit_boundaries(
        train,
        valid,
        test_start=test_start,
        blind_test_start=blind_test_start,
    )
    artifact_dates = audit_parquet_artifact_dates(
        [resolved_features, resolved_experiments, resolved_selection],
        test_start=test_start,
        blind_test_start=blind_test_start,
    )
    boundary["declared_parquet_artifacts"] = artifact_dates
    boundary["status"] = (
        "PASS"
        if boundary["status"] == "PASS" and artifact_dates["status"] == "PASS"
        else "FAIL"
    )
    attestation, manifest_inputs = _manifest_seal_audit(
        [resolved_features, resolved_baseline, resolved_experiments, resolved_selection]
    )
    attestation.update(
        {
            "phase": PHASE_SLUG,
            "pretest_master_loading": loading,
            "test_access_claim": "No sealed split values were requested or materialized by Phase 9.",
        }
    )
    gate_statuses = {
        "feature_level_audit": feature_audit["status"],
        "causal_suite": causal["status"],
        "shuffled_target": shuffled_report["status"],
        "selected_model_behavior": behavior_report["status"],
        "boundary_recheck": boundary["status"],
        "test_seal_attestation": attestation["status"],
    }
    overall_status = "PASS" if set(gate_statuses.values()) == {"PASS"} else "FAIL"
    leakage_report = {
        "phase": PHASE_SLUG,
        "run_id": config.run_id,
        "status": overall_status,
        "gate_statuses": gate_statuses,
        "feature_level_audit": feature_audit,
        "causal_suite": causal,
        "boundary_recheck": boundary,
        "selected_bundle_by_symbol": {
            symbol: next(
                item["feature_bundle"] for item in finalists if item["symbol"] == symbol
            )
            for symbol in sorted(config.symbols)
        },
        "limitations": [
            "V1 uses raw, not adjusted, prices because adjusted_close is not approved.",
            "Volume and corporate-action ambiguity remains documented upstream.",
            "Access history is evidenced by manifests and checksums, not an OS-level audit log.",
        ],
        "test_values_used": False,
        "test_features_materialized": False,
    }
    payloads = {
        LEAKAGE_AUDIT_FILENAME: leakage_report,
        SHUFFLED_TARGET_FILENAME: shuffled_report,
        LAG_COPY_FILENAME: lag_report,
        BEHAVIORAL_FILENAME: behavior_report,
        ABLATION_FILENAME: ablation_report,
        TEST_ATTESTATION_FILENAME: attestation,
    }
    output_checksums = {}
    for filename, payload in payloads.items():
        path = output_dir / filename
        write_new(path, json_bytes(payload))
        output_checksums[filename] = file_sha256(path)
    inputs = {
        str(config.paths.config_path): config.config_sha256,
        str(config.paths.symbols_path): config.symbols_sha256,
        str(matrix_path): matrix_sha,
        str(resolved_features / FEATURE_REGISTRY_FILENAME): registry_sha,
        str(resolved_features / FEATURE_TRAIN_FILENAME): train_sha,
        str(resolved_features / FEATURE_VALID_FILENAME): valid_sha,
        str(resolved_baseline / BASELINE_METRICS_FILENAME): baseline_sha,
        str(resolved_selection / FINALIST_MANIFEST_FILENAME): finalists_sha,
        str(resolved_selection / SELECTED_MODEL_FILENAME): selected_sha,
        **manifest_inputs,
    }
    manifest = build_run_manifest(
        run_id=config.run_id,
        phase=PHASE_SLUG,
        code_version=config.code_version,
        config_sha256=config.config_sha256,
        inputs=inputs,
        outputs=output_checksums,
        seed=config.seed,
        status=overall_status,
        extra={
            "test_values_used": False,
            "test_features_materialized": False,
            "selected_model_type_by_symbol": {
                symbol: decision["selected_type"]
                for symbol, decision in selected["selection_by_symbol"].items()
            },
        },
    )
    manifest_path = write_run_manifest(output_dir, manifest)
    elapsed = (datetime.now(UTC) - started).total_seconds()
    logger.info(
        "workload=%s status=%s gates=%s manifest=%s elapsed_seconds=%.3f",
        AUDIT_PHASE,
        overall_status,
        gate_statuses,
        manifest_path,
        elapsed,
    )
    print(output_dir / LEAKAGE_AUDIT_FILENAME)
    return 0


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    """Parse shared Task 3 arguments plus explicit upstream artifact paths."""
    parser = build_arg_parser(__doc__ or "Task 3 leakage audit")
    parser.add_argument("--features-dir", type=Path, default=None)
    parser.add_argument("--baseline-dir", type=Path, default=None)
    parser.add_argument("--experiments-dir", type=Path, default=None)
    parser.add_argument("--selection-dir", type=Path, default=None)
    parser.add_argument("--fields-matrix", type=Path, default=None)
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    """Run the Phase 9 leakage and behavioral audit workload."""
    args = parse_args(argv)
    config = config_from_args(args)
    logger = configure_logging(run_id=config.run_id, level=config.log_level)
    return run_audit(
        config,
        logger,
        features_dir=args.features_dir,
        baseline_dir=args.baseline_dir,
        experiments_dir=args.experiments_dir,
        selection_dir=args.selection_dir,
        fields_matrix=args.fields_matrix,
    )


if __name__ == "__main__":
    raise SystemExit(main())
