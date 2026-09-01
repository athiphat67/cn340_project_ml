"""Train-only walk-forward search for Task 1 feature profiles and recency."""

from __future__ import annotations

import argparse
import json
import re
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timezone
from pathlib import Path
from time import perf_counter
from typing import Any, Sequence

import numpy as np
import pandas as pd
import yaml
from sklearn.base import clone
from sklearn.inspection import permutation_importance
from sklearn.metrics import balanced_accuracy_score
from sklearn.model_selection import GridSearchCV, TimeSeriesSplit

from .contracts import (
    ExperimentSettings,
    ModelSpec,
    TASK1_SYMBOLS,
    load_experiment_settings,
)
from .data import load_master_dataset, sha256_file
from .evaluate import classification_metrics
from .intraday import load_intraday_dataset, load_prediction_cutoff
from .market_context import load_market_context_dataset
from .models import build_estimator, prefixed_parameter_grid, unprefix_parameters
from .pipeline import prepare_task1_data
from .split import split_symbol_frame


REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_OUTPUT_ROOT = REPOSITORY_ROOT / "result" / "task1"
RUN_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")


@dataclass(frozen=True)
class OptimizationSettings:
    """Search choices that are isolated from the normal training contract."""

    lookback_rows: tuple[int | None, ...]
    feature_profiles: dict[str, tuple[str, ...]]
    screen_models: tuple[ModelSpec, ...]
    cv_splits: int
    selection_metric: str
    stability_penalty: float
    permutation_repeats: int
    minimum_positive_importance_folds: int
    minimum_reduced_features: int
    maximum_reduction_score_drop: float
    random_seed: int
    n_jobs: int


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, default=_json_default)
        + "\n",
        encoding="utf-8",
    )


def _json_default(value: Any) -> Any:
    if isinstance(value, (Path, pd.Timestamp, datetime)):
        return str(value)
    if isinstance(value, np.generic):
        return value.item()
    if isinstance(value, (set, frozenset, tuple)):
        return list(value)
    raise TypeError(f"Cannot serialize {type(value).__name__} to JSON")


def _load_screen_models(value: Any) -> tuple[ModelSpec, ...]:
    if not isinstance(value, dict) or not value:
        raise ValueError("task1_optimization.screen_models must be a mapping")
    models: list[ModelSpec] = []
    for name, item in value.items():
        if not isinstance(item, dict):
            raise ValueError(f"screen_models.{name} must be a mapping")
        parameters = item.get("parameters", {})
        if not isinstance(parameters, dict):
            raise ValueError(f"screen_models.{name}.parameters must be a mapping")
        normalized: dict[str, list[Any]] = {}
        for parameter, choices in parameters.items():
            if not isinstance(choices, list) or not choices:
                raise ValueError(
                    f"screen_models.{name}.parameters.{parameter} must be a list"
                )
            normalized[str(parameter)] = choices
        models.append(ModelSpec(name=str(name), parameters=normalized))
    return tuple(models)


def load_optimization_settings(path: Path) -> OptimizationSettings:
    """Load the predeclared Train-only search space from a versioned YAML file."""

    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    item = raw.get("task1_optimization")
    if not isinstance(item, dict):
        raise ValueError("Config must contain task1_optimization")

    lookbacks_raw = item.get("lookback_rows")
    if not isinstance(lookbacks_raw, list) or not lookbacks_raw:
        raise ValueError("task1_optimization.lookback_rows must be a non-empty list")
    lookbacks = tuple(None if value is None else int(value) for value in lookbacks_raw)
    if any(value is not None and value <= 6 for value in lookbacks):
        raise ValueError("Optimization lookbacks must exceed six rows")
    if len(set(lookbacks)) != len(lookbacks):
        raise ValueError("Optimization lookbacks must not contain duplicates")

    profiles_raw = item.get("feature_profiles")
    if not isinstance(profiles_raw, dict) or not profiles_raw:
        raise ValueError("task1_optimization.feature_profiles must be a mapping")
    profiles: dict[str, tuple[str, ...]] = {}
    for name, columns in profiles_raw.items():
        if (
            not isinstance(name, str)
            or not name.strip()
            or not isinstance(columns, list)
            or not columns
            or any(not isinstance(column, str) or not column for column in columns)
        ):
            raise ValueError("Every feature profile must be a named non-empty list")
        if len(set(columns)) != len(columns):
            raise ValueError(f"Feature profile {name} contains duplicate columns")
        profiles[name] = tuple(columns)

    cv_splits = int(item.get("cv_splits", 5))
    if cv_splits < 2:
        raise ValueError("task1_optimization.cv_splits must be at least 2")
    metric = str(item.get("selection_metric", "balanced_accuracy"))
    if metric != "balanced_accuracy":
        raise ValueError("Walk-forward optimization requires balanced_accuracy")
    stability_penalty = float(item.get("stability_penalty", 0.25))
    maximum_reduction_score_drop = float(
        item.get("maximum_reduction_score_drop", 0.005)
    )
    if stability_penalty < 0 or maximum_reduction_score_drop < 0:
        raise ValueError("Optimization penalties cannot be negative")

    permutation_repeats = int(item.get("permutation_repeats", 5))
    minimum_positive_folds = int(
        item.get("minimum_positive_importance_folds", 3)
    )
    minimum_reduced_features = int(item.get("minimum_reduced_features", 3))
    if permutation_repeats < 1:
        raise ValueError("task1_optimization.permutation_repeats must be positive")
    if not 1 <= minimum_positive_folds <= cv_splits:
        raise ValueError(
            "minimum_positive_importance_folds must be between 1 and cv_splits"
        )
    if minimum_reduced_features < 1:
        raise ValueError("minimum_reduced_features must be positive")

    return OptimizationSettings(
        lookback_rows=lookbacks,
        feature_profiles=profiles,
        screen_models=_load_screen_models(item.get("screen_models")),
        cv_splits=cv_splits,
        selection_metric=metric,
        stability_penalty=stability_penalty,
        permutation_repeats=permutation_repeats,
        minimum_positive_importance_folds=minimum_positive_folds,
        minimum_reduced_features=minimum_reduced_features,
        maximum_reduction_score_drop=maximum_reduction_score_drop,
        random_seed=int(item.get("random_seed", 42)),
        n_jobs=int(item.get("n_jobs", -1)),
    )


def _optimization_experiment_settings(
    settings: ExperimentSettings,
    optimization: OptimizationSettings,
) -> ExperimentSettings:
    """Disable final feature/lookback choices while constructing candidates."""

    return replace(
        settings,
        features=replace(
            settings.features,
            selected_columns=None,
            selected_columns_by_symbol=None,
        ),
        training=replace(
            settings.training,
            cv_splits=optimization.cv_splits,
            n_jobs=optimization.n_jobs,
            selection_metric=optimization.selection_metric,
            train_lookback_rows=None,
            train_lookback_rows_by_symbol=None,
        ),
    )


def _training_rows(
    frame: pd.DataFrame,
    symbol: str,
    lookback_rows: int | None,
) -> pd.DataFrame:
    train = split_symbol_frame(frame, symbol)["train"]
    if lookback_rows is not None:
        if len(train) < lookback_rows:
            raise ValueError(
                f"{symbol} has only {len(train)} Train rows; cannot use {lookback_rows}"
            )
        train = train.tail(lookback_rows).reset_index(drop=True)
    if train["target"].nunique() < 2:
        raise ValueError(f"{symbol} optimization Train rows contain one class")
    return train


def _screen_one(
    train: pd.DataFrame,
    columns: tuple[str, ...],
    model_spec: ModelSpec,
    *,
    settings: OptimizationSettings,
) -> tuple[dict[str, Any], Any]:
    splitter = TimeSeriesSplit(n_splits=settings.cv_splits)
    search = GridSearchCV(
        estimator=build_estimator(
            model_spec.name,
            random_seed=settings.random_seed,
        ),
        param_grid=prefixed_parameter_grid(model_spec.parameters),
        scoring=settings.selection_metric,
        refit=True,
        cv=splitter,
        n_jobs=settings.n_jobs,
        verbose=0,
        error_score="raise",
        return_train_score=False,
    )
    started = perf_counter()
    search.fit(train.loc[:, columns], train["target"].astype(int))
    fit_seconds = perf_counter() - started
    best_index = int(search.best_index_)
    cv_mean = float(search.cv_results_["mean_test_score"][best_index])
    cv_std = float(search.cv_results_["std_test_score"][best_index])
    return (
        {
            "model": model_spec.name,
            "best_cv_mean": cv_mean,
            "best_cv_std": cv_std,
            "selection_score": cv_mean - settings.stability_penalty * cv_std,
            "best_parameters": json.dumps(
                unprefix_parameters(search.best_params_),
                ensure_ascii=False,
                sort_keys=True,
            ),
            "fit_seconds": fit_seconds,
            "cv_configurations": len(search.cv_results_["params"]),
        },
        search.best_estimator_,
    )


def _best_screen_row(rows: pd.DataFrame, symbol: str) -> pd.Series:
    subset = rows[rows["symbol"] == symbol].copy()
    if subset.empty:
        raise ValueError(f"No optimization rows for {symbol}")
    subset["model_order"] = subset["model"].map(
        {"logistic_regression": 0, "gradient_boosting": 1, "random_forest": 2, "mlp": 3}
    ).fillna(10)
    return subset.sort_values(
        [
            "selection_score",
            "best_cv_mean",
            "best_cv_std",
            "feature_count",
            "model_order",
        ],
        ascending=[False, False, True, True, True],
        kind="stable",
    ).iloc[0]


def _importance_by_fold(
    train: pd.DataFrame,
    columns: tuple[str, ...],
    estimator: Any,
    *,
    symbol: str,
    settings: OptimizationSettings,
) -> pd.DataFrame:
    records: list[dict[str, Any]] = []
    splitter = TimeSeriesSplit(n_splits=settings.cv_splits)
    x = train.loc[:, columns]
    y = train["target"].astype(int)
    for fold, (train_index, valid_index) in enumerate(splitter.split(x), start=1):
        fitted = clone(estimator)
        fitted.fit(x.iloc[train_index], y.iloc[train_index])
        baseline = balanced_accuracy_score(
            y.iloc[valid_index], fitted.predict(x.iloc[valid_index])
        )
        result = permutation_importance(
            fitted,
            x.iloc[valid_index],
            y.iloc[valid_index],
            scoring=settings.selection_metric,
            n_repeats=settings.permutation_repeats,
            random_state=settings.random_seed + fold,
            n_jobs=1,
        )
        for feature, mean, std in zip(
            columns,
            result.importances_mean,
            result.importances_std,
            strict=True,
        ):
            records.append(
                {
                    "symbol": symbol,
                    "fold": fold,
                    "feature": feature,
                    "fold_baseline_balanced_accuracy": float(baseline),
                    "importance_mean": float(mean),
                    "importance_std": float(std),
                }
            )
    return pd.DataFrame(records)


def _importance_summary(folds: pd.DataFrame) -> pd.DataFrame:
    summary = (
        folds.groupby(["symbol", "feature"], as_index=False)
        .agg(
            importance_mean=("importance_mean", "mean"),
            importance_std_across_folds=("importance_mean", "std"),
            positive_fold_count=("importance_mean", lambda values: int((values > 0).sum())),
            evaluated_folds=("fold", "nunique"),
        )
        .sort_values(
            ["symbol", "importance_mean", "positive_fold_count"],
            ascending=[True, False, False],
            kind="stable",
        )
        .reset_index(drop=True)
    )
    return summary


def _validate_selected(
    frame: pd.DataFrame,
    symbol: str,
    columns: tuple[str, ...],
    estimator: Any,
    lookback_rows: int | None,
) -> tuple[dict[str, Any], pd.DataFrame]:
    splits = split_symbol_frame(frame, symbol)
    train = splits["train"]
    if lookback_rows is not None:
        train = train.tail(lookback_rows).reset_index(drop=True)
    fitted = clone(estimator)
    fitted.fit(train.loc[:, columns], train["target"].astype(int))
    valid = splits["valid"]
    predictions = np.asarray(fitted.predict(valid.loc[:, columns]), dtype=int)
    metrics = classification_metrics(valid["target"].to_numpy(dtype=int), predictions)
    records = valid[["symbol", "trade_date", "target"]].copy()
    records["prediction"] = predictions
    return metrics, records


def run_optimization(
    master_data_path: Path,
    intraday_data_path: Path,
    shared_config_path: Path,
    experiment_config_path: Path,
    *,
    market_context_data_path: Path | None = None,
    output_root: Path = DEFAULT_OUTPUT_ROOT,
    expected_intraday_sha256: str | None = None,
    expected_context_sha256: str | None = None,
    run_id: str,
) -> Path:
    """Search Train only, then report the frozen winner on Validation once."""

    if not RUN_ID_PATTERN.fullmatch(run_id):
        raise ValueError("Optimization run_id contains unsupported characters")
    started_at = datetime.now(timezone.utc)
    started = perf_counter()
    optimization = load_optimization_settings(experiment_config_path)
    experiment = _optimization_experiment_settings(
        load_experiment_settings(experiment_config_path), optimization
    )
    master, master_summary = load_master_dataset(master_data_path)
    cutoff = load_prediction_cutoff(shared_config_path)
    intraday, intraday_summary = load_intraday_dataset(
        intraday_data_path,
        timezone=cutoff.timezone,
        expected_sha256=expected_intraday_sha256,
    )
    market_context = None
    market_context_summary = None
    if experiment.market_context.enabled:
        if market_context_data_path is None:
            raise ValueError(
                "market-context optimization requires --market-context-data"
            )
        market_context, market_context_summary = load_market_context_dataset(
            market_context_data_path,
            timezone=cutoff.timezone,
            expected_sha256=expected_context_sha256,
        )
    elif market_context_data_path is not None:
        raise ValueError(
            "--market-context-data requires task1.market_context.enabled=true"
        )
    prepared = prepare_task1_data(
        master,
        experiment,
        shared_config_path=shared_config_path,
        intraday_frame=intraday,
        market_context_frame=market_context,
    )

    available = set(prepared.feature_columns)
    for profile, columns in optimization.feature_profiles.items():
        missing = sorted(set(columns) - available)
        if missing:
            raise ValueError(f"Optimization profile {profile} is missing {missing}")

    run_directory = output_root.resolve() / run_id
    run_directory.mkdir(parents=True, exist_ok=False)
    screen_records: list[dict[str, Any]] = []
    for symbol in sorted(TASK1_SYMBOLS):
        for lookback in optimization.lookback_rows:
            train = _training_rows(prepared.frame, symbol, lookback)
            for profile, columns in optimization.feature_profiles.items():
                for model_spec in optimization.screen_models:
                    print(
                        f"[Task 1 optimize] {symbol} profile={profile} "
                        f"lookback={lookback or 'full'} model={model_spec.name}",
                        flush=True,
                    )
                    result, _ = _screen_one(
                        train,
                        columns,
                        model_spec,
                        settings=optimization,
                    )
                    screen_records.append(
                        {
                            "symbol": symbol,
                            "profile": profile,
                            "lookback_rows": lookback,
                            "lookback_label": "full" if lookback is None else str(lookback),
                            "train_rows": len(train),
                            "feature_count": len(columns),
                            **result,
                        }
                    )
    screen = pd.DataFrame(screen_records)
    screen_path = run_directory / "screen_results.csv"
    screen.to_csv(screen_path, index=False)

    selections: dict[str, dict[str, Any]] = {}
    importance_folds: list[pd.DataFrame] = []
    validation_rows: list[dict[str, Any]] = []
    validation_predictions: list[pd.DataFrame] = []
    for symbol in sorted(TASK1_SYMBOLS):
        winner = _best_screen_row(screen, symbol)
        profile = str(winner["profile"])
        columns = optimization.feature_profiles[profile]
        lookback = (
            None
            if str(winner["lookback_label"]) == "full"
            else int(winner["lookback_rows"])
        )
        model_spec = next(
            spec
            for spec in optimization.screen_models
            if spec.name == winner["model"]
        )
        train = _training_rows(prepared.frame, symbol, lookback)
        full_result, estimator = _screen_one(
            train, columns, model_spec, settings=optimization
        )
        fold_importance = _importance_by_fold(
            train,
            columns,
            estimator,
            symbol=symbol,
            settings=optimization,
        )
        importance_folds.append(fold_importance)
        summary = _importance_summary(fold_importance)
        stable = set(
            summary.loc[
                (summary["importance_mean"] > 0)
                & (
                    summary["positive_fold_count"]
                    >= optimization.minimum_positive_importance_folds
                ),
                "feature",
            ]
        )
        reduced_columns = tuple(column for column in columns if column in stable)
        if len(reduced_columns) < optimization.minimum_reduced_features:
            ranked = summary.sort_values(
                ["importance_mean", "positive_fold_count"],
                ascending=[False, False],
                kind="stable",
            )["feature"].head(optimization.minimum_reduced_features)
            retained = set(ranked)
            reduced_columns = tuple(column for column in columns if column in retained)

        chosen_columns = columns
        chosen_result = full_result
        chosen_estimator = estimator
        reduced_accepted = False
        if len(reduced_columns) < len(columns):
            reduced_result, reduced_estimator = _screen_one(
                train,
                reduced_columns,
                model_spec,
                settings=optimization,
            )
            if (
                reduced_result["selection_score"]
                >= full_result["selection_score"]
                - optimization.maximum_reduction_score_drop
            ):
                chosen_columns = reduced_columns
                chosen_result = reduced_result
                chosen_estimator = reduced_estimator
                reduced_accepted = True

        validation_metrics, predictions = _validate_selected(
            prepared.frame,
            symbol,
            chosen_columns,
            chosen_estimator,
            lookback,
        )
        predictions["profile"] = profile
        predictions["model"] = model_spec.name
        validation_predictions.append(predictions)
        validation_rows.append(
            {
                "symbol": symbol,
                "profile": profile,
                "model": model_spec.name,
                "lookback_label": "full" if lookback is None else str(lookback),
                "feature_count": len(chosen_columns),
                "cv_balanced_accuracy": chosen_result["best_cv_mean"],
                "cv_balanced_accuracy_std": chosen_result["best_cv_std"],
                "validation_accuracy": validation_metrics["accuracy"],
                "validation_balanced_accuracy": validation_metrics[
                    "balanced_accuracy"
                ],
                "validation_f1": validation_metrics["f1"],
            }
        )
        selections[symbol] = {
            "profile": profile,
            "model": model_spec.name,
            "lookback_rows": lookback,
            "feature_columns": chosen_columns,
            "original_feature_count": len(columns),
            "reduced_feature_count": len(chosen_columns),
            "permutation_reduction_accepted": reduced_accepted,
            "best_parameters": json.loads(chosen_result["best_parameters"]),
            "cv_balanced_accuracy": chosen_result["best_cv_mean"],
            "cv_balanced_accuracy_std": chosen_result["best_cv_std"],
            "validation_metrics": validation_metrics,
        }

    folds = pd.concat(importance_folds, ignore_index=True)
    folds.to_csv(run_directory / "permutation_importance_folds.csv", index=False)
    _importance_summary(folds).to_csv(
        run_directory / "permutation_importance_summary.csv", index=False
    )
    pd.DataFrame(validation_rows).to_csv(
        run_directory / "validation_summary.csv", index=False
    )
    pd.concat(validation_predictions, ignore_index=True).to_csv(
        run_directory / "validation_predictions.csv", index=False
    )
    _write_json(run_directory / "selection.json", selections)

    manifest = {
        "schema_version": "1.0",
        "status": "PASS",
        "task": "task1_walk_forward_optimization",
        "run_id": run_id,
        "started_at_utc": started_at,
        "completed_at_utc": datetime.now(timezone.utc),
        "duration_seconds": perf_counter() - started,
        "protocol": {
            "screening_data": "train_only",
            "cross_validation": "expanding-window TimeSeriesSplit",
            "selection_score": "cv_mean - stability_penalty * cv_std",
            "validation_use": "one report after feature/profile/lookback selection",
            "test_evaluated": False,
            "test_used_for_selection": False,
        },
        "input": {
            "master": master_summary.to_dict(),
            "intraday": intraday_summary.to_dict(),
            "market_context": (
                None
                if market_context_summary is None
                else market_context_summary.to_dict()
            ),
            "shared_config_path": str(shared_config_path.resolve()),
            "shared_config_sha256": sha256_file(shared_config_path),
            "experiment_config_path": str(experiment_config_path.resolve()),
            "experiment_config_sha256": sha256_file(experiment_config_path),
        },
        "optimization": asdict(optimization),
        "selection": selections,
        "artifacts": {
            "screen_results": "screen_results.csv",
            "permutation_importance_folds": "permutation_importance_folds.csv",
            "permutation_importance_summary": "permutation_importance_summary.csv",
            "selection": "selection.json",
            "validation_summary": "validation_summary.csv",
            "validation_predictions": "validation_predictions.csv",
        },
    }
    _write_json(run_directory / "run_manifest.json", manifest)
    return run_directory


def build_argument_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--master-data", type=Path, required=True)
    parser.add_argument("--intraday-data", type=Path, required=True)
    parser.add_argument("--market-context-data", type=Path)
    parser.add_argument("--shared-config", type=Path, required=True)
    parser.add_argument("--experiment-config", type=Path, required=True)
    parser.add_argument("--output-root", type=Path, default=DEFAULT_OUTPUT_ROOT)
    parser.add_argument("--expected-intraday-sha256")
    parser.add_argument("--expected-context-sha256")
    parser.add_argument("--run-id", required=True)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_argument_parser().parse_args(argv)
    output = run_optimization(
        args.master_data,
        args.intraday_data,
        args.shared_config,
        args.experiment_config,
        market_context_data_path=args.market_context_data,
        output_root=args.output_root,
        expected_intraday_sha256=args.expected_intraday_sha256,
        expected_context_sha256=args.expected_context_sha256,
        run_id=args.run_id,
    )
    print(f"[Task 1 optimize] Artifacts written to: {output}")
    print("[Task 1 optimize] Test/Holdout was not evaluated.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
