"""Configuration contracts for the clean-room Task 1 V2 pipeline."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pandas as pd
import yaml


ALLOWED_MODELS = frozenset(
    {
        "logistic_regression",
        "gradient_boosting",
        "random_forest",
        "hist_gradient_boosting",
        "mlp",
    }
)


@dataclass(frozen=True)
class DevelopmentWindow:
    start_date: pd.Timestamp
    end_date_exclusive: pd.Timestamp
    sealed_test_start: pd.Timestamp
    sealed_test_end_exclusive: pd.Timestamp
    required_target_source: str


@dataclass(frozen=True)
class ValidationSettings:
    outer_splits: int
    outer_test_rows: int
    inner_splits: int
    gap_rows: int
    selection_metric: str
    threshold_grid: tuple[float, ...]
    blend_weights: tuple[float, ...]
    bootstrap_repeats: int
    bootstrap_block_rows: int
    permutation_repeats: int
    univariate_permutations: int
    random_seed: int


@dataclass(frozen=True)
class ModelSettings:
    name: str
    parameter_grid: tuple[dict[str, Any], ...]


@dataclass(frozen=True)
class V2Settings:
    status: str
    timezone: str
    prediction_time: str
    bar_minutes: int
    context_bar_minutes: int
    assumed_market_close_time: str
    development: DevelopmentWindow
    validation: ValidationSettings
    feature_profiles: dict[str, tuple[str, ...]]
    feature_selectors: tuple[dict[str, Any], ...]
    models: tuple[ModelSettings, ...]


def _require_mapping(value: Any, field: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ValueError(f"{field} must be a mapping")
    return value


def _require_positive_int(value: Any, field: str) -> int:
    result = int(value)
    if result <= 0:
        raise ValueError(f"{field} must be positive")
    return result


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    merged = dict(base)
    for key, value in override.items():
        # Feature profiles declare a candidate universe. Replacing this map
        # avoids silently retaining stale profiles from a parent experiment.
        if key == "feature_profiles" and isinstance(value, dict):
            merged[key] = value
            continue
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = _deep_merge(dict(merged[key]), value)
        else:
            merged[key] = value
    return merged


def _load_experiment_yaml(
    path: Path, *, seen: frozenset[Path] = frozenset()
) -> dict[str, Any]:
    resolved = path.resolve()
    if resolved in seen:
        raise ValueError(f"Cyclic experiment config inheritance: {resolved}")
    raw = yaml.safe_load(resolved.read_text(encoding="utf-8")) or {}
    root = _require_mapping(raw, str(resolved))
    parent = root.pop("extends", None)
    if parent is None:
        return root
    parent_path = (resolved.parent / str(parent)).resolve()
    parent_raw = _load_experiment_yaml(parent_path, seen=seen | {resolved})
    return _deep_merge(parent_raw, root)


def load_v2_settings(path: Path) -> V2Settings:
    """Load and strictly validate the Task 1 V2 experiment contract."""

    raw = _load_experiment_yaml(path)
    root = _require_mapping(raw.get("task1_v2"), "task1_v2")
    data = _require_mapping(root.get("data"), "task1_v2.data")
    development_raw = _require_mapping(
        data.get("development"), "task1_v2.data.development"
    )
    test_raw = _require_mapping(
        data.get("sealed_test"), "task1_v2.data.sealed_test"
    )
    development = DevelopmentWindow(
        start_date=pd.Timestamp(development_raw["start_date"]),
        end_date_exclusive=pd.Timestamp(development_raw["end_date_exclusive"]),
        sealed_test_start=pd.Timestamp(test_raw["start_date"]),
        sealed_test_end_exclusive=pd.Timestamp(test_raw["end_date_exclusive"]),
        required_target_source=str(development_raw["required_target_source"]),
    )
    if not (
        development.start_date
        < development.end_date_exclusive
        <= development.sealed_test_start
        < development.sealed_test_end_exclusive
    ):
        raise ValueError("Development and sealed-test windows are not chronological")

    validation_raw = _require_mapping(
        root.get("validation"), "task1_v2.validation"
    )
    thresholds = tuple(float(value) for value in validation_raw["threshold_grid"])
    if not thresholds or any(not 0.0 < value < 1.0 for value in thresholds):
        raise ValueError("threshold_grid must contain values strictly inside (0, 1)")
    if len(set(thresholds)) != len(thresholds):
        raise ValueError("threshold_grid cannot contain duplicates")
    blend_weights = tuple(
        float(value) for value in validation_raw.get("blend_weights", [1.0])
    )
    if not blend_weights or any(not 0.0 <= value <= 1.0 for value in blend_weights):
        raise ValueError("blend_weights must contain values inside [0, 1]")
    if len(set(blend_weights)) != len(blend_weights):
        raise ValueError("blend_weights cannot contain duplicates")
    metric = str(validation_raw["selection_metric"])
    if metric not in {"balanced_accuracy", "accuracy"}:
        raise ValueError("selection_metric must be balanced_accuracy or accuracy")
    validation = ValidationSettings(
        outer_splits=_require_positive_int(
            validation_raw["outer_splits"], "outer_splits"
        ),
        outer_test_rows=_require_positive_int(
            validation_raw["outer_test_rows"], "outer_test_rows"
        ),
        inner_splits=_require_positive_int(
            validation_raw["inner_splits"], "inner_splits"
        ),
        gap_rows=int(validation_raw.get("gap_rows", 1)),
        selection_metric=metric,
        threshold_grid=thresholds,
        blend_weights=blend_weights,
        bootstrap_repeats=_require_positive_int(
            validation_raw["bootstrap_repeats"], "bootstrap_repeats"
        ),
        bootstrap_block_rows=_require_positive_int(
            validation_raw["bootstrap_block_rows"], "bootstrap_block_rows"
        ),
        permutation_repeats=_require_positive_int(
            validation_raw["permutation_repeats"], "permutation_repeats"
        ),
        univariate_permutations=_require_positive_int(
            validation_raw["univariate_permutations"],
            "univariate_permutations",
        ),
        random_seed=int(validation_raw["random_seed"]),
    )
    if validation.gap_rows < 0:
        raise ValueError("gap_rows cannot be negative")

    profiles_raw = _require_mapping(
        root.get("feature_profiles"), "task1_v2.feature_profiles"
    )
    feature_profiles: dict[str, tuple[str, ...]] = {}
    for name, columns in profiles_raw.items():
        if not isinstance(columns, list) or not columns:
            raise ValueError(f"Feature profile {name} must be a non-empty list")
        normalized = tuple(str(column) for column in columns)
        if len(set(normalized)) != len(normalized):
            raise ValueError(f"Feature profile {name} contains duplicate columns")
        feature_profiles[str(name)] = normalized

    selectors_raw = root.get(
        "feature_selectors", [{"method": "none"}]
    )
    if not isinstance(selectors_raw, list) or not selectors_raw:
        raise ValueError("task1_v2.feature_selectors must be a non-empty list")
    feature_selectors: list[dict[str, Any]] = []
    allowed_selectors = {"none", "f_classif", "mutual_info", "l1"}
    for order, item in enumerate(selectors_raw):
        selector_raw = _require_mapping(
            item, f"task1_v2.feature_selectors[{order}]"
        )
        method = str(selector_raw.get("method", "none"))
        if method not in allowed_selectors:
            raise ValueError(f"Unsupported feature selector: {method}")
        normalized_selector: dict[str, Any] = {"selector_method": method}
        if method != "none":
            normalized_selector["selector_k"] = _require_positive_int(
                selector_raw.get("k"), f"feature selector {method} k"
            )
        if method == "l1":
            l1_c = float(selector_raw.get("l1_c", 0.05))
            if l1_c <= 0.0:
                raise ValueError("l1 feature selector C must be positive")
            normalized_selector["selector_l1_c"] = l1_c
        feature_selectors.append(normalized_selector)
    selector_contracts = {
        tuple(sorted(selector.items())) for selector in feature_selectors
    }
    if len(selector_contracts) != len(feature_selectors):
        raise ValueError("task1_v2.feature_selectors cannot contain duplicates")

    models_raw = _require_mapping(root.get("models"), "task1_v2.models")
    models: list[ModelSettings] = []
    for name, item in models_raw.items():
        if name not in ALLOWED_MODELS:
            raise ValueError(f"Unsupported Task 1 V2 model: {name}")
        model_raw = _require_mapping(item, f"task1_v2.models.{name}")
        if not bool(model_raw.get("enabled", True)):
            continue
        grids = model_raw.get("parameter_grid")
        if not isinstance(grids, list) or not grids:
            raise ValueError(f"Model {name} requires a non-empty parameter_grid")
        normalized_grids: list[dict[str, Any]] = []
        for grid in grids:
            normalized_grid = dict(
                _require_mapping(grid, f"parameter_grid for {name}")
            )
            reserved = sorted(
                set(normalized_grid)
                & {
                    "selector_method",
                    "selector_k",
                    "selector_l1_c",
                    "blend_weight",
                }
            )
            if reserved:
                raise ValueError(
                    f"Model {name} parameter grid contains reserved selector keys: "
                    f"{reserved}"
                )
            normalized_grids.append(normalized_grid)
        models.append(ModelSettings(name=str(name), parameter_grid=tuple(normalized_grids)))
    if not models:
        raise ValueError("At least one Task 1 V2 model must be enabled")

    bar_minutes = _require_positive_int(data["bar_minutes"], "bar_minutes")
    if bar_minutes not in {5, 10, 30}:
        raise ValueError("Task 1 V2 bar_minutes must be either 5, 10 or 30")
    context_bar_minutes = _require_positive_int(
        data.get("context_bar_minutes", bar_minutes), "context_bar_minutes"
    )
    if context_bar_minutes not in {5, 10, 30}:
        raise ValueError(
            "Task 1 V2 context_bar_minutes must be either 5, 10 or 30"
        )
    return V2Settings(
        status=str(root.get("status", "PROVISIONAL_ONLY")),
        timezone=str(data["timezone"]),
        prediction_time=str(data["prediction_time"]),
        bar_minutes=bar_minutes,
        context_bar_minutes=context_bar_minutes,
        assumed_market_close_time=str(data["assumed_market_close_time"]),
        development=development,
        validation=validation,
        feature_profiles=feature_profiles,
        feature_selectors=tuple(feature_selectors),
        models=tuple(models),
    )
