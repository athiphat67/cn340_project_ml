"""Reusable training and model-selection logic for Task 1."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from time import perf_counter
from typing import Any
from warnings import catch_warnings, simplefilter

import numpy as np
import pandas as pd
from sklearn.base import clone
from sklearn.exceptions import ConvergenceWarning
from sklearn.metrics import f1_score, make_scorer
from sklearn.model_selection import GridSearchCV, TimeSeriesSplit
from sklearn.pipeline import Pipeline

from .contracts import ExperimentSettings, ModelSpec, SelectionSettings
from .evaluate import classification_metrics, model_selection_key
from .features import FeatureSet, build_daily_features
from .models import (
    build_estimator,
    prefixed_parameter_grid,
    unprefix_parameters,
)
from .split import assign_splits, load_split_windows, split_symbol_frame
from .target import add_close_tick_parity


MODEL_SIMPLICITY_ORDER = {
    "majority": 0,
    "logistic_regression": 1,
    "gradient_boosting": 2,
    "random_forest": 3,
    "mlp": 4,
}


@dataclass
class CandidateResult:
    """One fitted candidate evaluated only against validation data."""

    model_name: str
    estimator: Pipeline
    best_parameters: dict[str, Any]
    best_cv_score: float | None
    training_metrics: dict[str, Any]
    validation_metrics: dict[str, Any]
    validation_predictions: np.ndarray
    validation_probability_odd: np.ndarray
    cv_results: pd.DataFrame
    fit_seconds: float
    validation_predict_seconds: float
    converged: bool | None
    convergence_by_cv_fold: tuple[bool, ...] | None


@dataclass
class PreparedTask1Data:
    """Validated target/features with approved split labels."""

    frame: pd.DataFrame
    feature_columns: tuple[str, ...]
    dropped_warmup_rows: int


def prepare_task1_data(
    master_frame: pd.DataFrame,
    settings: ExperimentSettings,
    *,
    shared_config_path: Path,
) -> PreparedTask1Data:
    """Build target before split and features from prior completed rows only."""

    labeled = add_close_tick_parity(master_frame)
    feature_set: FeatureSet = build_daily_features(labeled, settings.features)
    windows = load_split_windows(shared_config_path)
    split_frame = assign_splits(feature_set.frame, windows)
    return PreparedTask1Data(
        frame=split_frame,
        feature_columns=feature_set.feature_columns,
        dropped_warmup_rows=feature_set.dropped_warmup_rows,
    )


def _scoring() -> dict[str, Any]:
    return {
        "accuracy": "accuracy",
        "balanced_accuracy": "balanced_accuracy",
        "f1": make_scorer(f1_score, pos_label=1, zero_division=0),
    }


def probability_odd(estimator: Pipeline, features: pd.DataFrame) -> np.ndarray:
    """Return class-1 probabilities with explicit class-order validation."""

    if not hasattr(estimator, "predict_proba"):
        raise TypeError("Task 1 estimators must implement predict_proba")
    classes = np.asarray(estimator.classes_, dtype=int)
    matches = np.flatnonzero(classes == 1)
    if len(matches) != 1:
        raise ValueError(f"Fitted estimator has unexpected classes: {classes.tolist()}")
    probabilities = np.asarray(estimator.predict_proba(features), dtype=float)
    return probabilities[:, int(matches[0])]


def _convergence_status(estimator: Pipeline) -> bool | None:
    """Report iterative-estimator convergence when sklearn exposes it."""

    model = estimator.named_steps["model"]
    if not hasattr(model, "n_iter_") or not hasattr(model, "max_iter"):
        return None
    iterations = np.asarray(model.n_iter_, dtype=int)
    return bool(iterations.max() < int(model.max_iter))


def _audit_cv_convergence(
    estimator: Pipeline,
    features: pd.DataFrame,
    target: pd.Series,
    splitter: TimeSeriesSplit,
) -> tuple[bool, ...] | None:
    """Refit the best iterative configuration on every train fold for auditing."""

    if _convergence_status(estimator) is None:
        return None
    statuses: list[bool] = []
    for train_indices, _ in splitter.split(features):
        fold_estimator = clone(estimator)
        with catch_warnings():
            simplefilter("ignore", category=ConvergenceWarning)
            fold_estimator.fit(
                features.iloc[train_indices], target.iloc[train_indices]
            )
        status = _convergence_status(fold_estimator)
        if status is None:
            raise RuntimeError("Iterative estimator lost convergence metadata")
        statuses.append(status)
    return tuple(statuses)


def _fit_candidate(
    spec: ModelSpec,
    *,
    train: pd.DataFrame,
    valid: pd.DataFrame,
    feature_columns: tuple[str, ...],
    settings: ExperimentSettings,
) -> CandidateResult:
    training = settings.training
    estimator = build_estimator(spec.name, random_seed=training.random_seed)
    x_train = train.loc[:, feature_columns]
    y_train = train["target"].astype(int)
    x_valid = valid.loc[:, feature_columns]
    y_valid = valid["target"].astype(int)

    fit_started = perf_counter()
    splitter = TimeSeriesSplit(n_splits=training.cv_splits)
    search = GridSearchCV(
        estimator=estimator,
        param_grid=prefixed_parameter_grid(spec.parameters),
        scoring=_scoring(),
        refit=training.selection_metric,
        cv=splitter,
        n_jobs=training.n_jobs,
        verbose=training.search_verbose,
        error_score="raise",
        return_train_score=True,
    )
    search.fit(x_train, y_train)
    fitted = search.best_estimator_
    best_parameters = unprefix_parameters(search.best_params_)
    best_cv_score = float(search.best_score_)
    cv_results = pd.DataFrame(search.cv_results_)
    cv_results.insert(0, "model", spec.name)
    full_training_converged = _convergence_status(fitted)
    convergence_by_cv_fold = _audit_cv_convergence(
        fitted, x_train, y_train, splitter
    )
    converged = (
        None
        if full_training_converged is None
        else bool(
            full_training_converged
            and convergence_by_cv_fold is not None
            and all(convergence_by_cv_fold)
        )
    )
    fit_seconds = perf_counter() - fit_started

    training_predictions = np.asarray(fitted.predict(x_train), dtype=int)
    predict_started = perf_counter()
    predictions = np.asarray(fitted.predict(x_valid), dtype=int)
    probabilities = probability_odd(fitted, x_valid)
    validation_predict_seconds = perf_counter() - predict_started
    metrics = classification_metrics(y_valid, predictions)
    return CandidateResult(
        model_name=spec.name,
        estimator=fitted,
        best_parameters=best_parameters,
        best_cv_score=best_cv_score,
        training_metrics=classification_metrics(y_train, training_predictions),
        validation_metrics=metrics,
        validation_predictions=predictions,
        validation_probability_odd=probabilities,
        cv_results=cv_results,
        fit_seconds=fit_seconds,
        validation_predict_seconds=validation_predict_seconds,
        converged=converged,
        convergence_by_cv_fold=convergence_by_cv_fold,
    )


def train_symbol_candidates(
    modeling_frame: pd.DataFrame,
    symbol: str,
    feature_columns: tuple[str, ...],
    settings: ExperimentSettings,
) -> tuple[dict[str, pd.DataFrame], list[CandidateResult]]:
    """Tune every candidate on train CV and evaluate it once on validation."""

    splits = split_symbol_frame(modeling_frame, symbol)
    candidates = [
        _fit_candidate(
            spec,
            train=splits["train"],
            valid=splits["valid"],
            feature_columns=feature_columns,
            settings=settings,
        )
        for spec in settings.models
    ]
    return splits, candidates


def candidate_selection_review(
    candidate: CandidateResult,
    baseline: CandidateResult,
    *,
    primary_metric: str,
    settings: SelectionSettings,
) -> dict[str, Any]:
    """Explain whether a candidate passes the predeclared robustness gates."""

    training_score = float(candidate.training_metrics[primary_metric])
    validation_score = float(candidate.validation_metrics[primary_metric])
    baseline_validation = float(baseline.validation_metrics[primary_metric])
    gap = training_score - validation_score
    cv_improvement = (
        None
        if candidate.best_cv_score is None or baseline.best_cv_score is None
        else float(candidate.best_cv_score - baseline.best_cv_score)
    )
    validation_improvement = validation_score - baseline_validation

    if candidate is baseline:
        return {
            "eligible": True,
            "reasons": ["baseline_reference"],
            "cv_improvement_over_baseline": 0.0,
            "validation_improvement_over_baseline": 0.0,
            "primary_train_validation_gap": gap,
            "converged": candidate.converged,
        }

    reasons: list[str] = []
    tolerance = 1e-12
    if cv_improvement is None or (
        cv_improvement + tolerance
        < settings.minimum_cv_improvement_over_baseline
    ):
        reasons.append("cv_below_required_baseline_improvement")
    if (
        validation_improvement + tolerance
        < settings.minimum_validation_improvement_over_baseline
    ):
        reasons.append("validation_below_required_baseline_improvement")
    if gap - tolerance > settings.max_primary_train_validation_gap:
        reasons.append("train_validation_gap_exceeded")
    if candidate.converged is False:
        reasons.append("optimizer_not_converged")
    return {
        "eligible": not reasons,
        "reasons": reasons or ["passed_all_selection_gates"],
        "cv_improvement_over_baseline": cv_improvement,
        "validation_improvement_over_baseline": validation_improvement,
        "primary_train_validation_gap": gap,
        "converged": candidate.converged,
    }


def select_candidate(
    candidates: list[CandidateResult],
    *,
    primary_metric: str,
    settings: SelectionSettings,
) -> CandidateResult:
    """Select only robust candidates; the test set is never consulted."""

    if not candidates:
        raise ValueError("No model candidates were trained")
    baselines = [item for item in candidates if item.model_name == "majority"]
    if len(baselines) != 1:
        raise ValueError("Exactly one majority baseline is required for selection")
    baseline = baselines[0]
    eligible = [
        item
        for item in candidates
        if candidate_selection_review(
            item,
            baseline,
            primary_metric=primary_metric,
            settings=settings,
        )["eligible"]
    ]
    return max(
        eligible,
        key=lambda item: (
            model_selection_key(item.validation_metrics, primary_metric),
            item.best_cv_score if item.best_cv_score is not None else float("-inf"),
            -max(
                0.0,
                float(item.training_metrics[primary_metric])
                - float(item.validation_metrics[primary_metric]),
            ),
            -MODEL_SIMPLICITY_ORDER.get(item.model_name, 10_000),
        ),
    )


def refit_for_final_test(
    selected: CandidateResult,
    *,
    train: pd.DataFrame,
    valid: pd.DataFrame,
    feature_columns: tuple[str, ...],
) -> Pipeline:
    """After selection is frozen, refit the selected pipeline on train+valid."""

    combined = pd.concat([train, valid], ignore_index=True).sort_values(
        "trade_date", kind="stable"
    )
    estimator = clone(selected.estimator)
    estimator.fit(combined.loc[:, feature_columns], combined["target"].astype(int))
    return estimator
