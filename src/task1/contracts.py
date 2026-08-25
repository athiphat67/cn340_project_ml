"""Task-specific configuration contracts.

Shared target, symbol, cutoff, and split decisions remain in
``configs/default.yaml``.  This module only loads experiment choices that are
safe to vary within Task 1.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml


ALLOWED_SELECTION_METRICS = frozenset({"accuracy", "balanced_accuracy", "f1"})


@dataclass(frozen=True)
class FeatureSettings:
    """Leakage-safe daily feature-window settings."""

    return_lags: tuple[int, ...]
    rolling_windows: tuple[int, ...]

    @property
    def maximum_lookback(self) -> int:
        return max((*self.return_lags, *self.rolling_windows), default=1) + 1


@dataclass(frozen=True)
class TrainingSettings:
    """Reproducible model-search settings."""

    random_seed: int
    cv_splits: int
    n_jobs: int
    search_verbose: int
    selection_metric: str


@dataclass(frozen=True)
class SelectionSettings:
    """Guardrails applied after candidate validation metrics are available."""

    max_primary_train_validation_gap: float
    minimum_cv_improvement_over_baseline: float
    minimum_validation_improvement_over_baseline: float


@dataclass(frozen=True)
class ModelSpec:
    """One enabled model and its configurable search grid."""

    name: str
    parameters: dict[str, list[Any]]


@dataclass(frozen=True)
class ExperimentSettings:
    """Complete Task 1 experiment settings."""

    features: FeatureSettings
    training: TrainingSettings
    selection: SelectionSettings
    models: tuple[ModelSpec, ...]


def _positive_int_tuple(value: Any, *, field: str) -> tuple[int, ...]:
    if not isinstance(value, list) or not value:
        raise ValueError(f"{field} must be a non-empty list")
    result = tuple(int(item) for item in value)
    if any(item <= 0 for item in result):
        raise ValueError(f"{field} values must be positive")
    if len(set(result)) != len(result):
        raise ValueError(f"{field} must not contain duplicates")
    return tuple(sorted(result))


def load_experiment_settings(path: Path) -> ExperimentSettings:
    """Load and validate Task 1-only experiment settings from YAML."""

    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    task = raw.get("task1")
    if not isinstance(task, dict):
        raise ValueError("Experiment config must contain a task1 mapping")

    feature_raw = task.get("features", {})
    features = FeatureSettings(
        return_lags=_positive_int_tuple(
            feature_raw.get("return_lags"), field="task1.features.return_lags"
        ),
        rolling_windows=_positive_int_tuple(
            feature_raw.get("rolling_windows"),
            field="task1.features.rolling_windows",
        ),
    )
    if any(window < 2 for window in features.rolling_windows):
        raise ValueError(
            "task1.features.rolling_windows values must be at least 2"
        )

    training_raw = task.get("training", {})
    metric = str(training_raw.get("selection_metric", ""))
    if metric not in ALLOWED_SELECTION_METRICS:
        raise ValueError(
            "task1.training.selection_metric must be one of "
            f"{sorted(ALLOWED_SELECTION_METRICS)}"
        )
    training = TrainingSettings(
        random_seed=int(training_raw["random_seed"]),
        cv_splits=int(training_raw["cv_splits"]),
        n_jobs=int(training_raw["n_jobs"]),
        search_verbose=int(training_raw.get("search_verbose", 1)),
        selection_metric=metric,
    )
    if training.cv_splits < 2:
        raise ValueError("task1.training.cv_splits must be at least 2")
    if training.search_verbose < 0:
        raise ValueError("task1.training.search_verbose cannot be negative")

    selection_raw = task.get("selection", {})
    selection = SelectionSettings(
        max_primary_train_validation_gap=float(
            selection_raw.get("max_primary_train_validation_gap", 0.15)
        ),
        minimum_cv_improvement_over_baseline=float(
            selection_raw.get("minimum_cv_improvement_over_baseline", 0.0)
        ),
        minimum_validation_improvement_over_baseline=float(
            selection_raw.get("minimum_validation_improvement_over_baseline", 0.0)
        ),
    )
    if selection.max_primary_train_validation_gap < 0:
        raise ValueError(
            "task1.selection.max_primary_train_validation_gap cannot be negative"
        )
    if selection.minimum_cv_improvement_over_baseline < 0:
        raise ValueError(
            "task1.selection.minimum_cv_improvement_over_baseline cannot be negative"
        )
    if selection.minimum_validation_improvement_over_baseline < 0:
        raise ValueError(
            "task1.selection.minimum_validation_improvement_over_baseline cannot "
            "be negative"
        )

    model_raw = task.get("models")
    if not isinstance(model_raw, dict) or not model_raw:
        raise ValueError("task1.models must contain at least one model")

    models: list[ModelSpec] = []
    for name, item in model_raw.items():
        if not isinstance(item, dict):
            raise ValueError(f"task1.models.{name} must be a mapping")
        if not bool(item.get("enabled", False)):
            continue
        parameters = item.get("parameters", {})
        if not isinstance(parameters, dict):
            raise ValueError(f"task1.models.{name}.parameters must be a mapping")
        normalized: dict[str, list[Any]] = {}
        for parameter, values in parameters.items():
            if not isinstance(values, list) or not values:
                raise ValueError(
                    f"task1.models.{name}.parameters.{parameter} must be a non-empty list"
                )
            normalized[str(parameter)] = values
        models.append(ModelSpec(name=str(name), parameters=normalized))

    if not models:
        raise ValueError("At least one Task 1 model must be enabled")
    if "majority" not in {model.name for model in models}:
        raise ValueError("The majority baseline must remain enabled")

    return ExperimentSettings(
        features=features,
        training=training,
        selection=selection,
        models=tuple(models),
    )
