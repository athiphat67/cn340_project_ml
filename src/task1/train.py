"""Command-line training entry point for Task 1.

The default run tunes on chronological folds inside ``train``, compares frozen
candidates on ``valid``, and leaves ``test`` untouched.  Supplying
``--evaluate-test`` is an explicit, auditable Phase 7 action.
"""

from __future__ import annotations

import argparse
import json
import platform
import re
import subprocess
from dataclasses import asdict
from datetime import date, datetime, timezone
from pathlib import Path
from time import perf_counter
from typing import Any, Sequence

import joblib
import numpy as np
import pandas as pd
import pyarrow
import sklearn

from .contracts import ExperimentSettings, load_experiment_settings
from .data import load_master_dataset, sha256_file
from .evaluate import METRIC_NAMES, classification_metrics
from .intraday import load_intraday_dataset, load_prediction_cutoff
from .market_context import load_market_context_dataset
from .pipeline import (
    CandidateResult,
    candidate_selection_review,
    prepare_task1_data,
    probability_odd,
    predict_with_threshold,
    refit_for_final_test,
    select_candidate,
    train_symbol_candidates,
    training_lookback_for_symbol,
    ThresholdedModel,
)
from .target import TICK_RULE_EFFECTIVE_FROM, TICK_RULE_SOURCE


REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_SHARED_CONFIG = REPOSITORY_ROOT / "configs" / "default.yaml"
DEFAULT_EXPERIMENT_CONFIG = Path(__file__).with_name("experiment.yaml")
DEFAULT_OUTPUT_ROOT = REPOSITORY_ROOT / "result" / "task1"
RUN_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _json_default(value: Any) -> Any:
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, (datetime, date, pd.Timestamp)):
        return value.isoformat()
    if isinstance(value, np.generic):
        return value.item()
    if isinstance(value, np.ndarray):
        return value.tolist()
    if isinstance(value, (set, frozenset, tuple)):
        return list(value)
    raise TypeError(f"Cannot serialize {type(value).__name__} to JSON")


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.write_text(
        json.dumps(
            payload,
            ensure_ascii=False,
            indent=2,
            sort_keys=True,
            default=_json_default,
        )
        + "\n",
        encoding="utf-8",
    )


def _git_metadata(repository_root: Path) -> dict[str, Any]:
    def run(*arguments: str) -> str | None:
        try:
            completed = subprocess.run(
                ["git", *arguments],
                cwd=repository_root,
                check=False,
                capture_output=True,
                text=True,
            )
        except OSError:
            return None
        if completed.returncode != 0:
            return None
        return completed.stdout.strip()

    revision = run("rev-parse", "HEAD")
    status = run("status", "--porcelain")
    task1_source_root = repository_root / "src" / "task1"
    source_checksums = {
        path.relative_to(repository_root).as_posix(): sha256_file(path)
        for path in sorted(task1_source_root.glob("*.py"))
    }
    return {
        "revision": revision,
        "working_tree_dirty": None if status is None else bool(status),
        "task1_source_sha256": source_checksums,
    }


def _make_run_id(
    dataset_sha256: str,
    intraday_sha256: str | None = None,
    context_sha256: str | None = None,
) -> str:
    timestamp = _utc_now().strftime("%Y%m%dT%H%M%S%fZ")
    checksum_suffix = dataset_sha256[:8]
    if intraday_sha256 is not None:
        checksum_suffix = f"{checksum_suffix}-{intraday_sha256[:8]}"
    if context_sha256 is not None:
        checksum_suffix = f"{checksum_suffix}-{context_sha256[:8]}"
    return f"task1-{timestamp}-{checksum_suffix}"


def _validate_run_id(run_id: str) -> str:
    if not RUN_ID_PATTERN.fullmatch(run_id):
        raise ValueError(
            "run_id must start with an alphanumeric character and contain only "
            "letters, numbers, dots, underscores, or hyphens (max 128 characters)"
        )
    return run_id


def _class_name(class_id: int) -> str:
    if class_id == 0:
        return "Even"
    if class_id == 1:
        return "Odd"
    raise ValueError(f"Unexpected Task 1 class: {class_id}")


def _prediction_records(
    frame: pd.DataFrame,
    predictions: np.ndarray,
    probabilities_odd: np.ndarray,
    *,
    model_name: str,
    split_name: str,
    selected_model: bool,
    decision_threshold: float = 0.5,
) -> pd.DataFrame:
    actual = frame["target"].to_numpy(dtype=int)
    predicted = np.asarray(predictions, dtype=int)
    probabilities = np.asarray(probabilities_odd, dtype=float)
    if not (len(frame) == len(predicted) == len(probabilities)):
        raise ValueError("Prediction output lengths do not match the evaluation frame")
    if not np.isfinite(probabilities).all() or (
        (probabilities < 0.0) | (probabilities > 1.0)
    ).any():
        raise ValueError("Predicted probabilities must be finite values in [0, 1]")

    return pd.DataFrame(
        {
            "symbol": frame["symbol"].astype(str).to_numpy(),
            "trade_date": pd.to_datetime(frame["trade_date"])
            .dt.strftime("%Y-%m-%d")
            .to_numpy(),
            "split": split_name,
            "model": model_name,
            "selected_model": selected_model,
            "decision_threshold": decision_threshold,
            "actual_class_id": actual,
            "actual_class": [_class_name(value) for value in actual],
            "predicted_class_id": predicted,
            "predicted_class": [_class_name(value) for value in predicted],
            "probability_even": 1.0 - probabilities,
            "probability_odd": probabilities,
            "is_correct": actual == predicted,
        }
    )


def _metric_row(
    symbol: str,
    candidate: CandidateResult,
    *,
    selected: bool,
    primary_metric: str,
    selection_review: dict[str, Any],
) -> dict[str, Any]:
    validation = candidate.validation_metrics
    training = candidate.training_metrics
    matrix = validation["confusion_matrix"]["values"]
    return {
        "symbol": symbol,
        "model": candidate.model_name,
        "selected": selected,
        "selection_eligible": selection_review["eligible"],
        "selection_reasons": "|".join(selection_review["reasons"]),
        "converged": candidate.converged,
        "convergence_by_cv_fold": json.dumps(candidate.convergence_by_cv_fold),
        "best_cv_score": candidate.best_cv_score,
        "decision_threshold": candidate.decision_threshold,
        "threshold_oof_score": candidate.threshold_oof_score,
        "fit_seconds": candidate.fit_seconds,
        "validation_predict_seconds": candidate.validation_predict_seconds,
        "best_parameters": json.dumps(
            candidate.best_parameters,
            ensure_ascii=False,
            sort_keys=True,
            default=_json_default,
        ),
        **{f"train_{name}": training[name] for name in METRIC_NAMES},
        **{f"validation_{name}": validation[name] for name in METRIC_NAMES},
        "primary_train_validation_gap": (
            float(training[primary_metric]) - float(validation[primary_metric])
        ),
        "true_even_pred_even": matrix[0][0],
        "true_even_pred_odd": matrix[0][1],
        "true_odd_pred_even": matrix[1][0],
        "true_odd_pred_odd": matrix[1][1],
    }


def _candidate_manifest(
    candidate: CandidateResult,
    *,
    selected: bool,
    primary_metric: str,
    selection_review: dict[str, Any],
) -> dict[str, Any]:
    return {
        "model": candidate.model_name,
        "selected": selected,
        "selection_review": selection_review,
        "converged": candidate.converged,
        "convergence_by_cv_fold": candidate.convergence_by_cv_fold,
        "best_parameters": candidate.best_parameters,
        "best_cv_score": candidate.best_cv_score,
        "decision_threshold": candidate.decision_threshold,
        "threshold_oof_score": candidate.threshold_oof_score,
        "cv_configurations": int(len(candidate.cv_results)),
        "training_metrics": candidate.training_metrics,
        "validation_metrics": candidate.validation_metrics,
        "primary_train_validation_gap": (
            float(candidate.training_metrics[primary_metric])
            - float(candidate.validation_metrics[primary_metric])
        ),
        "timing_seconds": {
            "fit": candidate.fit_seconds,
            "validation_predict": candidate.validation_predict_seconds,
        },
    }


def _split_summary(splits: dict[str, pd.DataFrame]) -> dict[str, Any]:
    summary: dict[str, Any] = {}
    for name, frame in splits.items():
        targets = frame["target"].to_numpy(dtype=int)
        summary[name] = {
            "rows": int(len(frame)),
            "start_date": pd.Timestamp(frame["trade_date"].min()).date().isoformat(),
            "end_date": pd.Timestamp(frame["trade_date"].max()).date().isoformat(),
            "class_counts": {
                "Even": int((targets == 0).sum()),
                "Odd": int((targets == 1).sum()),
            },
        }
    return summary


def _test_metric_row(
    symbol: str,
    model_name: str,
    metrics: dict[str, Any],
    *,
    selected_model: bool,
) -> dict[str, Any]:
    matrix = metrics["confusion_matrix"]["values"]
    return {
        "symbol": symbol,
        "model": model_name,
        "selected_model": selected_model,
        **{name: metrics[name] for name in METRIC_NAMES},
        "true_even_pred_even": matrix[0][0],
        "true_even_pred_odd": matrix[0][1],
        "true_odd_pred_even": matrix[1][0],
        "true_odd_pred_odd": matrix[1][1],
    }


def _validation_error_and_regime_records(
    splits: dict[str, pd.DataFrame],
    selected: CandidateResult,
    feature_columns: tuple[str, ...],
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Build diagnostic-only Validation errors using Train-derived regimes."""

    valid = splits["valid"]
    details = valid[["symbol", "trade_date", "target"]].copy()
    details["model"] = selected.model_name
    details["prediction"] = selected.validation_predictions
    details["probability_odd"] = selected.validation_probability_odd
    details["decision_threshold"] = selected.decision_threshold
    details["confidence_from_threshold"] = np.abs(
        details["probability_odd"] - selected.decision_threshold
    )
    details["is_correct"] = details["target"] == details["prediction"]
    for column in feature_columns:
        details[column] = valid[column].to_numpy()

    summaries: list[dict[str, Any]] = []
    train = splits["train"]
    for feature in feature_columns:
        lower = float(train[feature].quantile(1 / 3))
        upper = float(train[feature].quantile(2 / 3))
        if np.isclose(lower, upper):
            continue
        regimes = pd.cut(
            valid[feature],
            bins=[-np.inf, lower, upper, np.inf],
            labels=["low", "mid", "high"],
            include_lowest=True,
        )
        for regime in ("low", "mid", "high"):
            mask = regimes.astype(str) == regime
            if not mask.any():
                continue
            actual = valid.loc[mask, "target"].to_numpy(dtype=int)
            prediction = selected.validation_predictions[mask.to_numpy()]
            metrics = classification_metrics(actual, prediction)
            summaries.append(
                {
                    "symbol": str(valid["symbol"].iloc[0]),
                    "model": selected.model_name,
                    "feature": feature,
                    "regime": regime,
                    "train_lower_boundary": lower,
                    "train_upper_boundary": upper,
                    "rows": len(actual),
                    "errors": int((actual != prediction).sum()),
                    "accuracy": metrics["accuracy"],
                    "balanced_accuracy": metrics["balanced_accuracy"],
                    "mean_feature_value": float(valid.loc[mask, feature].mean()),
                }
            )
    return details, pd.DataFrame(summaries)


def run_training(
    master_data_path: Path,
    *,
    intraday_data_path: Path | None = None,
    market_context_data_path: Path | None = None,
    shared_config_path: Path = DEFAULT_SHARED_CONFIG,
    experiment_config_path: Path = DEFAULT_EXPERIMENT_CONFIG,
    output_root: Path = DEFAULT_OUTPUT_ROOT,
    expected_sha256: str | None = None,
    expected_intraday_sha256: str | None = None,
    expected_context_sha256: str | None = None,
    run_id: str | None = None,
    evaluate_test: bool = False,
) -> Path:
    """Run the reproducible Task 1 training protocol and return its artifact path."""

    started_at = _utc_now()
    total_started = perf_counter()
    shared_config_path = shared_config_path.resolve()
    experiment_config_path = experiment_config_path.resolve()
    output_root = output_root.resolve()

    settings: ExperimentSettings = load_experiment_settings(experiment_config_path)
    if settings.intraday.enabled != (intraday_data_path is not None):
        if settings.intraday.enabled:
            raise ValueError(
                "task1.intraday.enabled=true requires --intraday-data"
            )
        raise ValueError(
            "--intraday-data requires task1.intraday.enabled=true in the "
            "experiment config"
        )
    if expected_intraday_sha256 is not None and intraday_data_path is None:
        raise ValueError("expected_intraday_sha256 requires intraday_data_path")
    if settings.market_context.enabled != (market_context_data_path is not None):
        if settings.market_context.enabled:
            raise ValueError(
                "task1.market_context.enabled=true requires --market-context-data"
            )
        raise ValueError(
            "--market-context-data requires task1.market_context.enabled=true"
        )
    if expected_context_sha256 is not None and market_context_data_path is None:
        raise ValueError("expected_context_sha256 requires market_context_data_path")

    master_frame, data_summary = load_master_dataset(
        master_data_path, expected_sha256=expected_sha256
    )
    intraday_frame: pd.DataFrame | None = None
    intraday_summary = None
    market_context_frame: pd.DataFrame | None = None
    market_context_summary = None
    if intraday_data_path is not None:
        if not settings.intraday.availability_approved:
            raise ValueError(
                "Intraday availability is not approved in the experiment config"
            )
        cutoff = load_prediction_cutoff(shared_config_path)
        intraday_frame, intraday_summary = load_intraday_dataset(
            intraday_data_path,
            timezone=cutoff.timezone,
            expected_sha256=expected_intraday_sha256,
        )
    if market_context_data_path is not None:
        if not settings.market_context.availability_approved:
            raise ValueError(
                "Market-context availability is not approved in the experiment config"
            )
        cutoff = load_prediction_cutoff(shared_config_path)
        market_context_frame, market_context_summary = load_market_context_dataset(
            market_context_data_path,
            timezone=cutoff.timezone,
            expected_sha256=expected_context_sha256,
        )
    prepared = prepare_task1_data(
        master_frame,
        settings,
        shared_config_path=shared_config_path,
        intraday_frame=intraday_frame,
        market_context_frame=market_context_frame,
    )

    resolved_run_id = _validate_run_id(
        run_id
        or _make_run_id(
            data_summary.sha256,
            None if intraday_summary is None else intraday_summary.sha256,
            None if market_context_summary is None else market_context_summary.sha256,
        )
    )
    run_directory = output_root / resolved_run_id
    run_directory.mkdir(parents=True, exist_ok=False)
    model_directory = run_directory / "models"
    model_directory.mkdir()

    validation_prediction_frames: list[pd.DataFrame] = []
    validation_metric_rows: list[dict[str, Any]] = []
    test_prediction_frames: list[pd.DataFrame] = []
    test_metric_rows: list[dict[str, Any]] = []
    cv_frames: list[pd.DataFrame] = []
    validation_error_frames: list[pd.DataFrame] = []
    validation_regime_frames: list[pd.DataFrame] = []
    symbol_results: dict[str, Any] = {}

    primary_metric = settings.training.selection_metric
    symbols = sorted(prepared.frame["symbol"].astype(str).unique())
    for symbol in symbols:
        symbol_feature_columns = prepared.columns_for_symbol(symbol)
        symbol_lookback_rows = training_lookback_for_symbol(settings, symbol)
        print(
            f"[Task 1] {symbol}: tuning {len(settings.models)} candidate models "
            f"with {settings.training.cv_splits} chronological folds...",
            flush=True,
        )
        splits, candidates = train_symbol_candidates(
            prepared.frame,
            symbol,
            symbol_feature_columns,
            settings,
        )
        baseline = next(
            candidate for candidate in candidates if candidate.model_name == "majority"
        )
        selected = select_candidate(
            candidates,
            primary_metric=primary_metric,
            settings=settings.selection,
        )
        selection_reviews = {
            candidate.model_name: candidate_selection_review(
                candidate,
                baseline,
                primary_metric=primary_metric,
                settings=settings.selection,
            )
            for candidate in candidates
        }
        error_details, regime_summary = _validation_error_and_regime_records(
            splits, selected, symbol_feature_columns
        )
        validation_error_frames.append(error_details)
        validation_regime_frames.append(regime_summary)

        for candidate in candidates:
            validation_prediction_frames.append(
                _prediction_records(
                    splits["valid"],
                    candidate.validation_predictions,
                    candidate.validation_probability_odd,
                    model_name=candidate.model_name,
                    split_name="valid",
                    selected_model=candidate is selected,
                    decision_threshold=candidate.decision_threshold,
                )
            )
            validation_metric_rows.append(
                _metric_row(
                    symbol,
                    candidate,
                    selected=candidate is selected,
                    primary_metric=primary_metric,
                    selection_review=selection_reviews[candidate.model_name],
                )
            )
            if not candidate.cv_results.empty:
                cv_result = candidate.cv_results.copy()
                cv_result.insert(0, "symbol", symbol)
                cv_frames.append(cv_result)

        model_to_save: Any = ThresholdedModel(
            selected.estimator,
            selected.decision_threshold,
            symbol_feature_columns,
        )
        model_training_scope = "train"
        test_metrics: dict[str, Any] | None = None
        baseline_test_metrics: dict[str, Any] | None = None
        if evaluate_test:
            model_training_scope = "train+valid"
            test_features = splits["test"].loc[:, symbol_feature_columns]
            final_test_candidates = [baseline]
            if selected is not baseline:
                final_test_candidates.append(selected)
            for test_candidate in final_test_candidates:
                fitted_for_test = refit_for_final_test(
                    test_candidate,
                    train=splits["train"],
                    valid=splits["valid"],
                    feature_columns=symbol_feature_columns,
                    train_lookback_rows=symbol_lookback_rows,
                )
                test_predictions = predict_with_threshold(
                    fitted_for_test,
                    test_features,
                    test_candidate.decision_threshold,
                )
                test_probabilities = probability_odd(fitted_for_test, test_features)
                candidate_test_metrics = classification_metrics(
                    splits["test"]["target"].to_numpy(dtype=int), test_predictions
                )
                is_selected = test_candidate is selected
                test_prediction_frames.append(
                    _prediction_records(
                        splits["test"],
                        test_predictions,
                        test_probabilities,
                        model_name=test_candidate.model_name,
                        split_name="test",
                        selected_model=is_selected,
                        decision_threshold=test_candidate.decision_threshold,
                    )
                )
                test_metric_rows.append(
                    _test_metric_row(
                        symbol,
                        test_candidate.model_name,
                        candidate_test_metrics,
                        selected_model=is_selected,
                    )
                )
                if test_candidate is baseline:
                    baseline_test_metrics = candidate_test_metrics
                if is_selected:
                    model_to_save = ThresholdedModel(
                        fitted_for_test,
                        test_candidate.decision_threshold,
                        symbol_feature_columns,
                    )
                    test_metrics = candidate_test_metrics

        model_path = model_directory / f"{symbol.lower()}_selected.joblib"
        joblib.dump(model_to_save, model_path)
        symbol_results[symbol] = {
            "splits": _split_summary(splits),
            "feature_columns": symbol_feature_columns,
            "feature_count": len(symbol_feature_columns),
            "train_lookback_rows": symbol_lookback_rows,
            "candidates": [
                _candidate_manifest(
                    candidate,
                    selected=candidate is selected,
                    primary_metric=primary_metric,
                    selection_review=selection_reviews[candidate.model_name],
                )
                for candidate in candidates
            ],
            "selected_model": selected.model_name,
            "selected_decision_threshold": selected.decision_threshold,
            "selected_validation_metric": float(
                selected.validation_metrics[primary_metric]
            ),
            "baseline_validation_metric": float(
                baseline.validation_metrics[primary_metric]
            ),
            "selected_minus_baseline": float(
                selected.validation_metrics[primary_metric]
                - baseline.validation_metrics[primary_metric]
            ),
            "saved_model_training_scope": model_training_scope,
            "model_artifact": model_path.relative_to(run_directory).as_posix(),
            "model_sha256": sha256_file(model_path),
            "test_metrics": test_metrics,
            "baseline_test_metrics": baseline_test_metrics,
        }
        print(
            f"[Task 1] {symbol}: selected {selected.model_name} "
            f"({primary_metric}={selected.validation_metrics[primary_metric]:.4f}).",
            flush=True,
        )

    validation_predictions_path = run_directory / "validation_predictions.csv"
    validation_metrics_path = run_directory / "validation_metrics.csv"
    cv_results_path = run_directory / "cv_results.csv"
    pd.concat(validation_prediction_frames, ignore_index=True).to_csv(
        validation_predictions_path, index=False
    )
    pd.DataFrame(validation_metric_rows).sort_values(
        ["symbol", f"validation_{primary_metric}", "model"],
        ascending=[True, False, True],
        kind="stable",
    ).to_csv(validation_metrics_path, index=False)
    if cv_frames:
        pd.concat(cv_frames, ignore_index=True).to_csv(cv_results_path, index=False)
    else:
        pd.DataFrame(columns=["symbol", "model"]).to_csv(cv_results_path, index=False)

    artifact_paths: dict[str, str] = {
        "validation_predictions": validation_predictions_path.name,
        "validation_metrics": validation_metrics_path.name,
        "cross_validation_results": cv_results_path.name,
        "models": "models/",
    }
    validation_error_path = run_directory / "validation_error_analysis.csv"
    validation_regime_path = run_directory / "validation_regime_summary.csv"
    pd.concat(validation_error_frames, ignore_index=True).to_csv(
        validation_error_path, index=False
    )
    pd.concat(validation_regime_frames, ignore_index=True).to_csv(
        validation_regime_path, index=False
    )
    artifact_paths["validation_error_analysis"] = validation_error_path.name
    artifact_paths["validation_regime_summary"] = validation_regime_path.name
    if prepared.intraday_audit is not None:
        intraday_audit_path = run_directory / "intraday_cutoff_audit.csv"
        prepared.intraday_audit.to_csv(intraday_audit_path, index=False)
        artifact_paths["intraday_cutoff_audit"] = intraday_audit_path.name
    if prepared.market_context_audit is not None:
        context_audit_path = run_directory / "market_context_cutoff_audit.csv"
        prepared.market_context_audit.to_csv(context_audit_path, index=False)
        artifact_paths["market_context_cutoff_audit"] = context_audit_path.name
    if evaluate_test:
        test_predictions_path = run_directory / "test_predictions.csv"
        test_metrics_path = run_directory / "test_metrics.csv"
        pd.concat(test_prediction_frames, ignore_index=True).to_csv(
            test_predictions_path, index=False
        )
        pd.DataFrame(test_metric_rows).to_csv(test_metrics_path, index=False)
        artifact_paths["test_predictions"] = test_predictions_path.name
        artifact_paths["test_metrics"] = test_metrics_path.name

    completed_at = _utc_now()
    manifest = {
        "schema_version": "1.0",
        "status": "PASS",
        "task": "task1_close_tick_parity",
        "run_id": resolved_run_id,
        "started_at_utc": started_at,
        "completed_at_utc": completed_at,
        "duration_seconds": perf_counter() - total_started,
        "protocol": {
            "selection_metric": primary_metric,
            "selection_data": "validation",
            "cross_validation": "expanding-window TimeSeriesSplit on train only",
            "train_lookback_rows": settings.training.train_lookback_rows,
            "train_lookback_rows_by_symbol": (
                settings.training.train_lookback_rows_by_symbol
            ),
            "test_evaluated": evaluate_test,
            "test_used_for_selection": False,
            "decision_threshold_selection": (
                "chronological out-of-fold predictions on train only"
                if settings.training.tune_decision_threshold
                else "fixed at 0.5"
            ),
            "validation_error_analysis": (
                "diagnostic only; regimes use Train tercile boundaries and are "
                "not used for model selection"
            ),
            "prediction_cutoff_status": (
                "approved complete 30m bars with computed bar_end at or before cutoff"
                if settings.intraday.enabled
                else "historical experiment: features use prior completed daily rows only"
            ),
        },
        "input": {
            "master_data_path": str(master_data_path.resolve()),
            "summary": data_summary.to_dict(),
            "expected_sha256_supplied": expected_sha256 is not None,
            "shared_config_path": str(shared_config_path),
            "shared_config_sha256": sha256_file(shared_config_path),
            "experiment_config_path": str(experiment_config_path),
            "experiment_config_sha256": sha256_file(experiment_config_path),
            "intraday": (
                None
                if intraday_summary is None or intraday_data_path is None
                else {
                    "path": str(intraday_data_path.resolve()),
                    "summary": intraday_summary.to_dict(),
                    "expected_sha256_supplied": (
                        expected_intraday_sha256 is not None
                    ),
                }
            ),
            "market_context": (
                None
                if market_context_summary is None or market_context_data_path is None
                else {
                    "path": str(market_context_data_path.resolve()),
                    "summary": market_context_summary.to_dict(),
                    "expected_sha256_supplied": expected_context_sha256 is not None,
                }
            ),
        },
        "target": {
            "name": "close_tick_parity",
            "class_mapping": {"Even": 0, "Odd": 1},
            "tick_rule_effective_from": TICK_RULE_EFFECTIVE_FROM,
            "tick_rule_source": TICK_RULE_SOURCE,
        },
        "features": {
            "columns": prepared.feature_columns,
            "count": len(prepared.feature_columns),
            "columns_by_symbol": (
                None
                if prepared.feature_columns_by_symbol is None
                else prepared.feature_columns_by_symbol
            ),
            "count_by_symbol": {
                symbol: len(prepared.columns_for_symbol(symbol))
                for symbol in symbols
            },
            "dropped_warmup_rows": prepared.dropped_warmup_rows,
            "dropped_missing_intraday_rows": (
                prepared.dropped_missing_intraday_rows
            ),
            "dropped_missing_context_rows": prepared.dropped_missing_context_rows,
            "mode": (
                "daily+30m+market-context"
                if settings.market_context.enabled
                else "daily+30m" if settings.intraday.enabled else "daily-only"
            ),
            "availability_rule": (
                "prior completed daily rows plus complete 30m bars whose computed "
                "bar_end is at or before the shared prediction cutoff"
                if settings.intraday.enabled
                else "at least one completed daily row before target date"
            ),
        },
        "settings": asdict(settings),
        "environment": {
            "python": platform.python_version(),
            "numpy": np.__version__,
            "pandas": pd.__version__,
            "pyarrow": pyarrow.__version__,
            "scikit_learn": sklearn.__version__,
            "joblib": joblib.__version__,
        },
        "code": _git_metadata(REPOSITORY_ROOT),
        "symbols": symbol_results,
        "artifacts": artifact_paths,
    }
    manifest_path = run_directory / "run_manifest.json"
    artifact_paths["manifest"] = manifest_path.name
    _write_json(manifest_path, manifest)
    return run_directory


def build_argument_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Train and select Task 1 Even/Odd models without consuming the test "
            "set unless explicitly requested."
        )
    )
    parser.add_argument(
        "--master-data",
        type=Path,
        required=True,
        help="Path to the approved Master Dataset Parquet (suffix is not trusted).",
    )
    parser.add_argument(
        "--intraday-data",
        type=Path,
        help=(
            "Optional approved canonical 30m Parquet. Requires "
            "task1.intraday.enabled=true and availability_approved=true."
        ),
    )
    parser.add_argument(
        "--market-context-data",
        type=Path,
        help="Optional provisional SET/SET50/BANK/ICT canonical 30m Parquet.",
    )
    parser.add_argument(
        "--shared-config",
        type=Path,
        default=DEFAULT_SHARED_CONFIG,
        help="Approved shared data contract and split boundaries.",
    )
    parser.add_argument(
        "--experiment-config",
        type=Path,
        default=DEFAULT_EXPERIMENT_CONFIG,
        help="Task 1 feature and model-search configuration.",
    )
    parser.add_argument(
        "--output-root",
        type=Path,
        default=DEFAULT_OUTPUT_ROOT,
        help=(
            "Directory for immutable per-run artifacts. Defaults to "
            "result/task1 under the repository root."
        ),
    )
    parser.add_argument(
        "--expected-sha256",
        help="Optional approved SHA-256; training stops if the input differs.",
    )
    parser.add_argument(
        "--expected-intraday-sha256",
        help="Optional approved 30m SHA-256; training stops if the input differs.",
    )
    parser.add_argument(
        "--expected-context-sha256",
        help="Optional market-context SHA-256; training stops if it differs.",
    )
    parser.add_argument(
        "--run-id",
        help="Optional run identifier; must not already exist.",
    )
    parser.add_argument(
        "--evaluate-test",
        action="store_true",
        help=(
            "Explicit Phase 7 action: refit selected models on train+valid and "
            "evaluate the reserved test set once."
        ),
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_argument_parser().parse_args(argv)
    run_directory = run_training(
        args.master_data,
        intraday_data_path=args.intraday_data,
        market_context_data_path=args.market_context_data,
        shared_config_path=args.shared_config,
        experiment_config_path=args.experiment_config,
        output_root=args.output_root,
        expected_sha256=args.expected_sha256,
        expected_intraday_sha256=args.expected_intraday_sha256,
        expected_context_sha256=args.expected_context_sha256,
        run_id=args.run_id,
        evaluate_test=args.evaluate_test,
    )
    print(f"[Task 1] Artifacts written to: {run_directory}", flush=True)
    if not args.evaluate_test:
        print(
            "[Task 1] Test set remains untouched. Review validation artifacts before "
            "the one-time --evaluate-test run.",
            flush=True,
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
