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
TASK1_SYMBOLS = frozenset({"ADVANC", "KBANK"})


@dataclass(frozen=True)
class FeatureSettings:
    """Leakage-safe daily feature-window settings."""

    return_lags: tuple[int, ...]
    rolling_windows: tuple[int, ...]
    parity_windows: tuple[int, ...] = ()
    selected_columns: tuple[str, ...] | None = None
    selected_columns_by_symbol: dict[str, tuple[str, ...]] | None = None

    @property
    def maximum_lookback(self) -> int:
        return max(
            (*self.return_lags, *self.rolling_windows, *self.parity_windows),
            default=1,
        ) + 1


@dataclass(frozen=True)
class IntradaySettings:
    """Task 1 controls for an optional approved canonical 30-minute release."""

    enabled: bool = False
    availability_approved: bool = False
    bar_minutes: int = 30
    timestamp_semantics: str = "start"
    minimum_bars_per_day: int = 1
    include_sequence_features: bool = False
    include_overnight_gap_feature: bool = False


@dataclass(frozen=True)
class MarketContextSettings:
    """Controls for optional SET/SET50/sector features available by cutoff."""

    enabled: bool = False
    availability_approved: bool = False
    bar_minutes: int = 30
    timestamp_semantics: str = "start"


@dataclass(frozen=True)
class TrainingSettings:
    """Reproducible model-search settings."""

    random_seed: int
    cv_splits: int
    n_jobs: int
    search_verbose: int
    selection_metric: str
    train_lookback_rows: int | None = None
    train_lookback_rows_by_symbol: dict[str, int | None] | None = None
    tune_decision_threshold: bool = False
    decision_threshold_grid: tuple[float, ...] = (0.5,)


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
    intraday: IntradaySettings = IntradaySettings()
    market_context: MarketContextSettings = MarketContextSettings()


def _positive_int_tuple(value: Any, *, field: str) -> tuple[int, ...]:
    if not isinstance(value, list) or not value:
        raise ValueError(f"{field} must be a non-empty list")
    result = tuple(int(item) for item in value)
    if any(item <= 0 for item in result):
        raise ValueError(f"{field} values must be positive")
    if len(set(result)) != len(result):
        raise ValueError(f"{field} must not contain duplicates")
    return tuple(sorted(result))


def _optional_positive_int_tuple(value: Any, *, field: str) -> tuple[int, ...]:
    if value is None or value == []:
        return ()
    return _positive_int_tuple(value, field=field)


def _optional_feature_columns(value: Any) -> tuple[str, ...] | None:
    if value is None:
        return None
    if not isinstance(value, list) or not value:
        raise ValueError(
            "task1.features.selected_columns must be null or a non-empty list"
        )
    if any(not isinstance(item, str) for item in value):
        raise ValueError(
            "task1.features.selected_columns values must be strings"
        )
    columns = tuple(item.strip() for item in value)
    if any(not column for column in columns):
        raise ValueError(
            "task1.features.selected_columns cannot contain empty names"
        )
    if len(set(columns)) != len(columns):
        raise ValueError(
            "task1.features.selected_columns must not contain duplicates"
        )
    forbidden = {"symbol", "trade_date", "target", "split"} & set(columns)
    if forbidden:
        raise ValueError(
            "task1.features.selected_columns contains metadata/target columns: "
            f"{sorted(forbidden)}"
        )
    return columns


def _optional_feature_columns_by_symbol(
    value: Any,
) -> dict[str, tuple[str, ...]] | None:
    if value is None:
        return None
    if not isinstance(value, dict) or set(value) != TASK1_SYMBOLS:
        raise ValueError(
            "task1.features.selected_columns_by_symbol must contain exactly "
            f"{sorted(TASK1_SYMBOLS)}"
        )
    normalized: dict[str, tuple[str, ...]] = {}
    for symbol, columns in sorted(value.items()):
        selected = _optional_feature_columns(columns)
        if selected is None:
            raise ValueError(
                "task1.features.selected_columns_by_symbol values must be "
                "non-empty lists"
            )
        normalized[symbol] = selected
    return normalized


def _optional_lookback_by_symbol(
    value: Any,
    *,
    cv_splits: int,
) -> dict[str, int | None] | None:
    if value is None:
        return None
    if not isinstance(value, dict) or set(value) != TASK1_SYMBOLS:
        raise ValueError(
            "task1.training.train_lookback_rows_by_symbol must contain exactly "
            f"{sorted(TASK1_SYMBOLS)}"
        )
    normalized: dict[str, int | None] = {}
    for symbol, lookback in sorted(value.items()):
        normalized_value = None if lookback is None else int(lookback)
        if normalized_value is not None and normalized_value <= cv_splits + 1:
            raise ValueError(
                "task1.training.train_lookback_rows_by_symbol values must "
                "exceed cv_splits + 1"
            )
        normalized[symbol] = normalized_value
    return normalized


def load_experiment_settings(path: Path) -> ExperimentSettings:
    """Load and validate Task 1-only experiment settings from YAML."""

    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    task = raw.get("task1")
    if not isinstance(task, dict):
        raise ValueError("Experiment config must contain a task1 mapping")

    feature_raw = task.get("features", {})
    selected_columns = _optional_feature_columns(
        feature_raw.get("selected_columns")
    )
    selected_columns_by_symbol = _optional_feature_columns_by_symbol(
        feature_raw.get("selected_columns_by_symbol")
    )
    if selected_columns is not None and selected_columns_by_symbol is not None:
        raise ValueError(
            "Use either task1.features.selected_columns or "
            "selected_columns_by_symbol, not both"
        )
    features = FeatureSettings(
        return_lags=_positive_int_tuple(
            feature_raw.get("return_lags"), field="task1.features.return_lags"
        ),
        rolling_windows=_positive_int_tuple(
            feature_raw.get("rolling_windows"),
            field="task1.features.rolling_windows",
        ),
        parity_windows=_optional_positive_int_tuple(
            feature_raw.get("parity_windows", []),
            field="task1.features.parity_windows",
        ),
        selected_columns=selected_columns,
        selected_columns_by_symbol=selected_columns_by_symbol,
    )
    if any(window < 2 for window in features.rolling_windows):
        raise ValueError(
            "task1.features.rolling_windows values must be at least 2"
        )

    intraday_raw = task.get("intraday", {})
    if not isinstance(intraday_raw, dict):
        raise ValueError("task1.intraday must be a mapping")
    intraday = IntradaySettings(
        enabled=bool(intraday_raw.get("enabled", False)),
        availability_approved=bool(
            intraday_raw.get("availability_approved", False)
        ),
        bar_minutes=int(intraday_raw.get("bar_minutes", 30)),
        timestamp_semantics=str(
            intraday_raw.get("timestamp_semantics", "start")
        ),
        minimum_bars_per_day=int(
            intraday_raw.get("minimum_bars_per_day", 1)
        ),
        include_sequence_features=bool(
            intraday_raw.get("include_sequence_features", False)
        ),
        include_overnight_gap_feature=bool(
            intraday_raw.get("include_overnight_gap_feature", False)
        ),
    )
    if intraday.bar_minutes != 30:
        raise ValueError(
            "task1.intraday.bar_minutes must remain 30 under the approved contract"
        )
    if intraday.timestamp_semantics != "start":
        raise ValueError(
            "task1.intraday.timestamp_semantics must be 'start' for canonical data"
        )
    if intraday.minimum_bars_per_day < 1:
        raise ValueError(
            "task1.intraday.minimum_bars_per_day must be at least 1"
        )

    context_raw = task.get("market_context", {})
    if not isinstance(context_raw, dict):
        raise ValueError("task1.market_context must be a mapping")
    market_context = MarketContextSettings(
        enabled=bool(context_raw.get("enabled", False)),
        availability_approved=bool(
            context_raw.get("availability_approved", False)
        ),
        bar_minutes=int(context_raw.get("bar_minutes", 30)),
        timestamp_semantics=str(
            context_raw.get("timestamp_semantics", "start")
        ),
    )
    if market_context.enabled and not intraday.enabled:
        raise ValueError(
            "task1.market_context.enabled=true requires task1.intraday.enabled=true"
        )
    if market_context.bar_minutes != 30:
        raise ValueError("task1.market_context.bar_minutes must remain 30")
    if market_context.timestamp_semantics != "start":
        raise ValueError(
            "task1.market_context.timestamp_semantics must be 'start'"
        )

    training_raw = task.get("training", {})
    metric = str(training_raw.get("selection_metric", ""))
    if metric not in ALLOWED_SELECTION_METRICS:
        raise ValueError(
            "task1.training.selection_metric must be one of "
            f"{sorted(ALLOWED_SELECTION_METRICS)}"
        )
    train_lookback_rows = (
        None
        if training_raw.get("train_lookback_rows") is None
        else int(training_raw["train_lookback_rows"])
    )
    train_lookback_rows_by_symbol = _optional_lookback_by_symbol(
        training_raw.get("train_lookback_rows_by_symbol"),
        cv_splits=int(training_raw["cv_splits"]),
    )
    if (
        train_lookback_rows is not None
        and train_lookback_rows_by_symbol is not None
    ):
        raise ValueError(
            "Use either task1.training.train_lookback_rows or "
            "train_lookback_rows_by_symbol, not both"
        )
    training = TrainingSettings(
        random_seed=int(training_raw["random_seed"]),
        cv_splits=int(training_raw["cv_splits"]),
        n_jobs=int(training_raw["n_jobs"]),
        search_verbose=int(training_raw.get("search_verbose", 1)),
        selection_metric=metric,
        train_lookback_rows=train_lookback_rows,
        train_lookback_rows_by_symbol=train_lookback_rows_by_symbol,
        tune_decision_threshold=bool(
            training_raw.get("tune_decision_threshold", False)
        ),
        decision_threshold_grid=tuple(
            float(value)
            for value in training_raw.get("decision_threshold_grid", [0.5])
        ),
    )
    if training.cv_splits < 2:
        raise ValueError("task1.training.cv_splits must be at least 2")
    if training.search_verbose < 0:
        raise ValueError("task1.training.search_verbose cannot be negative")
    if (
        training.train_lookback_rows is not None
        and training.train_lookback_rows <= training.cv_splits + 1
    ):
        raise ValueError(
            "task1.training.train_lookback_rows must exceed cv_splits + 1"
        )
    if not training.decision_threshold_grid:
        raise ValueError("task1.training.decision_threshold_grid cannot be empty")
    if any(
        threshold <= 0.0 or threshold >= 1.0
        for threshold in training.decision_threshold_grid
    ):
        raise ValueError(
            "task1.training.decision_threshold_grid values must be inside (0, 1)"
        )
    if len(set(training.decision_threshold_grid)) != len(
        training.decision_threshold_grid
    ):
        raise ValueError(
            "task1.training.decision_threshold_grid must not contain duplicates"
        )
    if not training.tune_decision_threshold and training.decision_threshold_grid != (
        0.5,
    ):
        raise ValueError(
            "Non-default decision_threshold_grid requires "
            "tune_decision_threshold=true"
        )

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
        intraday=intraday,
        market_context=market_context,
    )
