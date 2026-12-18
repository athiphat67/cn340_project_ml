"""Nested chronological validation and honest baseline comparison for Task 1 V2."""

from __future__ import annotations

from dataclasses import dataclass
import json
from warnings import catch_warnings, simplefilter

import numpy as np
import pandas as pd
from sklearn.exceptions import ConvergenceWarning
from sklearn.inspection import permutation_importance
from sklearn.model_selection import TimeSeriesSplit

from .contracts import ModelSettings, V2Settings
from .models import (
    blend_with_poisson_baseline,
    build_estimator,
    probability_odd,
    selected_feature_names,
)
from .statistics import (
    classification_metrics,
    holm_adjust,
    moving_block_bootstrap_difference,
)


@dataclass(frozen=True)
class NestedValidationResult:
    predictions: pd.DataFrame
    candidate_metrics: pd.DataFrame
    fold_search: pd.DataFrame
    feature_selection_stability: pd.DataFrame
    significance: pd.DataFrame
    selection: dict[str, dict[str, object]]


def expanding_outer_splits(
    rows: int, *, splits: int, test_rows: int, gap_rows: int
) -> list[tuple[np.ndarray, np.ndarray]]:
    """Return fixed-width chronological outer folds ending at the newest row."""

    first_test_start = rows - splits * test_rows
    if first_test_start <= gap_rows:
        raise ValueError(
            f"Not enough rows ({rows}) for {splits} outer folds of {test_rows}"
        )
    result: list[tuple[np.ndarray, np.ndarray]] = []
    for fold in range(splits):
        test_start = first_test_start + fold * test_rows
        train_end = test_start - gap_rows
        train = np.arange(0, train_end, dtype=int)
        test = np.arange(test_start, test_start + test_rows, dtype=int)
        result.append((train, test))
    return result


def _fit(estimator: object, features: pd.DataFrame, target: pd.Series) -> object:
    with catch_warnings():
        simplefilter("ignore", category=ConvergenceWarning)
        return estimator.fit(features, target)


def _converged(estimator: object) -> bool | None:
    model = estimator.named_steps["model"]
    # For boosting estimators n_iter_ is the number of stages that were
    # intentionally built, not an optimizer convergence diagnostic.
    if type(model).__name__ not in {"LogisticRegression", "MLPClassifier"}:
        return None
    if not hasattr(model, "n_iter_") or not hasattr(model, "max_iter"):
        return None
    return bool(np.asarray(model.n_iter_).max() < int(model.max_iter))


def _score_name(metrics: dict[str, float], name: str) -> float:
    return float(metrics[name])


def _inner_predictions(
    frame: pd.DataFrame,
    columns: tuple[str, ...],
    model: ModelSettings,
    parameters: dict[str, object],
    settings: V2Settings,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    splitter = TimeSeriesSplit(
        n_splits=settings.validation.inner_splits,
        gap=settings.validation.gap_rows,
    )
    targets: list[np.ndarray] = []
    probabilities: list[np.ndarray] = []
    baseline_probabilities: list[np.ndarray] = []
    fold_numbers: list[np.ndarray] = []
    for fold, (train_indices, valid_indices) in enumerate(splitter.split(frame)):
        estimator = build_estimator(
            model.name,
            parameters,
            random_seed=settings.validation.random_seed + fold,
        )
        _fit(
            estimator,
            frame.iloc[train_indices].loc[:, columns],
            frame.iloc[train_indices]["target"].astype(int),
        )
        target = frame.iloc[valid_indices]["target"].to_numpy(dtype=int)
        probability = probability_odd(
            estimator, frame.iloc[valid_indices].loc[:, columns]
        )
        targets.append(target)
        probabilities.append(probability)
        baseline_probabilities.append(
            frame.iloc[valid_indices]["poisson_odd_probability"].to_numpy(
                dtype=float
            )
        )
        fold_numbers.append(np.full(len(valid_indices), fold, dtype=int))
    return (
        np.concatenate(targets),
        np.concatenate(probabilities),
        np.concatenate(baseline_probabilities),
        np.concatenate(fold_numbers),
    )


def tune_inner(
    frame: pd.DataFrame,
    columns: tuple[str, ...],
    model: ModelSettings,
    settings: V2Settings,
) -> tuple[dict[str, object], float, float, float]:
    """Choose parameters and threshold using chronological inner folds only."""

    parameter_results: list[
        tuple[
            float,
            float,
            int,
            dict[str, object],
            np.ndarray,
            np.ndarray,
            np.ndarray,
        ]
    ] = []
    order = 0
    for model_parameters in model.parameter_grid:
        for selector_parameters in settings.feature_selectors:
            fitted_parameters = {**model_parameters, **selector_parameters}
            target, model_probability, baseline_probability, fold_number = (
                _inner_predictions(
                    frame, columns, model, fitted_parameters, settings
                )
            )
            for blend_weight in settings.validation.blend_weights:
                probability = (
                    (1.0 - blend_weight) * baseline_probability
                    + blend_weight * model_probability
                )
                fold_scores = []
                for fold in np.unique(fold_number):
                    mask = fold_number == fold
                    metrics = classification_metrics(
                        target[mask], probability[mask], threshold=0.5
                    )
                    fold_scores.append(
                        _score_name(metrics, settings.validation.selection_metric)
                    )
                parameters = {
                    **fitted_parameters,
                    "blend_weight": float(blend_weight),
                }
                parameter_results.append(
                    (
                        float(np.mean(fold_scores)),
                        -float(np.std(fold_scores, ddof=0)),
                        -order,
                        parameters,
                        target,
                        probability,
                        fold_number,
                    )
                )
                order += 1
    best = max(parameter_results, key=lambda item: item[:3])
    _, _, _, parameters, target, probability, fold_number = best
    threshold_results: list[tuple[float, float, float, float]] = []
    for threshold in settings.validation.threshold_grid:
        fold_scores = []
        for fold in np.unique(fold_number):
            mask = fold_number == fold
            metrics = classification_metrics(
                target[mask], probability[mask], threshold=threshold
            )
            fold_scores.append(
                _score_name(metrics, settings.validation.selection_metric)
            )
        threshold_results.append(
            (
                float(np.mean(fold_scores)),
                -float(np.std(fold_scores, ddof=0)),
                -abs(threshold - 0.5),
                -threshold,
            )
        )
    threshold_score, _, _, negative_threshold = max(threshold_results)
    return parameters, float(-negative_threshold), float(best[0]), threshold_score


def _baseline_probabilities(
    train: pd.DataFrame, test: pd.DataFrame
) -> dict[str, np.ndarray]:
    odd_count = float(train["target"].sum())
    rows = float(len(train))
    return {
        "baseline_majority": np.full(len(test), odd_count / rows),
        "baseline_beta_odd": np.full(len(test), (odd_count + 1.0) / (rows + 2.0)),
        "baseline_cutoff_parity": test["cutoff_tick_parity"].to_numpy(dtype=float),
        "baseline_transition_60": test[
            "transition_odd_probability_60"
        ].to_numpy(dtype=float),
        "baseline_poisson_parity": test["poisson_odd_probability"].to_numpy(
            dtype=float
        ),
    }


def _aggregate_metrics(predictions: pd.DataFrame) -> pd.DataFrame:
    rows: list[dict[str, object]] = []
    for (symbol, candidate_type, profile, model), group in predictions.groupby(
        ["symbol", "candidate_type", "feature_profile", "model"], sort=True
    ):
        metrics = classification_metrics(
            group["target"].to_numpy(dtype=int),
            group["probability_odd"].to_numpy(dtype=float),
            threshold=group["threshold"].to_numpy(dtype=float),
        )
        fold_metrics = [
            classification_metrics(
                fold_group["target"].to_numpy(dtype=int),
                fold_group["probability_odd"].to_numpy(dtype=float),
                threshold=fold_group["threshold"].to_numpy(dtype=float),
            )
            for _, fold_group in group.groupby("fold", sort=True)
        ]
        fold_summary: dict[str, float] = {}
        for metric_name in metrics:
            values = np.asarray(
                [item[metric_name] for item in fold_metrics], dtype=float
            )
            fold_summary[f"fold_{metric_name}_mean"] = float(values.mean())
            fold_summary[f"fold_{metric_name}_std"] = float(values.std(ddof=0))
        rows.append(
            {
                "symbol": symbol,
                "candidate_type": candidate_type,
                "feature_profile": profile,
                "model": model,
                "oof_rows": len(group),
                "threshold_mean": float(group["threshold"].mean()),
                "threshold_min": float(group["threshold"].min()),
                "threshold_max": float(group["threshold"].max()),
                **metrics,
                **fold_summary,
            }
        )
    return pd.DataFrame(rows)


def run_nested_validation(
    frame: pd.DataFrame, settings: V2Settings
) -> NestedValidationResult:
    """Run all predeclared candidates without consulting the sealed Test window."""

    prediction_parts: list[pd.DataFrame] = []
    fold_rows: list[dict[str, object]] = []
    for symbol, symbol_frame in frame.groupby("symbol", sort=True):
        symbol_frame = symbol_frame.sort_values("trade_date", kind="stable").reset_index(
            drop=True
        )
        outer = expanding_outer_splits(
            len(symbol_frame),
            splits=settings.validation.outer_splits,
            test_rows=settings.validation.outer_test_rows,
            gap_rows=settings.validation.gap_rows,
        )
        for fold, (train_indices, test_indices) in enumerate(outer):
            train = symbol_frame.iloc[train_indices]
            test = symbol_frame.iloc[test_indices]
            for baseline_name, probability in _baseline_probabilities(train, test).items():
                prediction_parts.append(
                    pd.DataFrame(
                        {
                            "symbol": symbol,
                            "trade_date": test["trade_date"].to_numpy(),
                            "fold": fold,
                            "candidate_type": "baseline",
                            "feature_profile": "baseline",
                            "model": baseline_name,
                            "target": test["target"].to_numpy(dtype=int),
                            "probability_odd": probability,
                            "threshold": 0.5,
                        }
                    )
                )
            for profile, columns in settings.feature_profiles.items():
                missing = sorted(set(columns) - set(symbol_frame.columns))
                if missing:
                    raise ValueError(f"Profile {profile} is missing features: {missing}")
                for model in settings.models:
                    parameters, threshold, inner_score, threshold_score = tune_inner(
                        train, columns, model, settings
                    )
                    estimator = build_estimator(
                        model.name,
                        parameters,
                        random_seed=settings.validation.random_seed + 1000 + fold,
                    )
                    _fit(
                        estimator,
                        train.loc[:, columns],
                        train["target"].astype(int),
                    )
                    selected_columns = selected_feature_names(estimator, columns)
                    model_probability = probability_odd(
                        estimator, test.loc[:, columns]
                    )
                    probability = blend_with_poisson_baseline(
                        model_probability,
                        test,
                        blend_weight=float(parameters.get("blend_weight", 1.0)),
                    )
                    converged = _converged(estimator)
                    prediction_parts.append(
                        pd.DataFrame(
                            {
                                "symbol": symbol,
                                "trade_date": test["trade_date"].to_numpy(),
                                "fold": fold,
                                "candidate_type": "ml",
                                "feature_profile": profile,
                                "model": model.name,
                                "target": test["target"].to_numpy(dtype=int),
                                "probability_odd": probability,
                                "threshold": threshold,
                            }
                        )
                    )
                    fold_rows.append(
                        {
                            "symbol": symbol,
                            "fold": fold,
                            "train_start": train["trade_date"].min(),
                            "train_end": train["trade_date"].max(),
                            "test_start": test["trade_date"].min(),
                            "test_end": test["trade_date"].max(),
                            "feature_profile": profile,
                            "model": model.name,
                            "input_feature_count": len(columns),
                            "feature_count": len(selected_columns),
                            "selected_feature_count": len(selected_columns),
                            "selector_method": str(
                                estimator.named_steps["select"].method
                            ),
                            "blend_weight": float(
                                parameters.get("blend_weight", 1.0)
                            ),
                            "selected_features": json.dumps(
                                selected_columns, separators=(",", ":")
                            ),
                            "best_parameters": json.dumps(
                                parameters, sort_keys=True, separators=(",", ":")
                            ),
                            "threshold": threshold,
                            "inner_score": inner_score,
                            "inner_threshold_score": threshold_score,
                            "converged": converged,
                        }
                    )
    predictions = pd.concat(prediction_parts, ignore_index=True)
    fold_search = pd.DataFrame(fold_rows)
    metrics = _aggregate_metrics(predictions)
    convergence = (
        fold_search.groupby(["symbol", "feature_profile", "model"], as_index=False)[
            "converged"
        ]
        .agg(
            convergence_observed=lambda values: int(values.notna().sum()),
            converged_folds=lambda values: int(values.dropna().astype(bool).sum()),
        )
    )
    candidate_metrics = metrics.merge(
        convergence,
        on=["symbol", "feature_profile", "model"],
        how="left",
    )
    reduction = (
        fold_search.groupby(
            ["symbol", "feature_profile", "model"], as_index=False
        )
        .agg(
            input_feature_count=("input_feature_count", "max"),
            selected_feature_count_mean=("selected_feature_count", "mean"),
            selected_feature_count_min=("selected_feature_count", "min"),
            selected_feature_count_max=("selected_feature_count", "max"),
            blend_weight_mean=("blend_weight", "mean"),
            blend_weight_min=("blend_weight", "min"),
            blend_weight_max=("blend_weight", "max"),
        )
    )
    candidate_metrics = candidate_metrics.merge(
        reduction,
        on=["symbol", "feature_profile", "model"],
        how="left",
    )

    stability_rows: list[dict[str, object]] = []
    for row in fold_search.itertuples(index=False):
        for feature in json.loads(str(row.selected_features)):
            stability_rows.append(
                {
                    "symbol": row.symbol,
                    "feature_profile": row.feature_profile,
                    "model": row.model,
                    "feature": feature,
                    "fold": int(row.fold),
                }
            )
    feature_selection_stability = pd.DataFrame(stability_rows)
    feature_selection_stability = (
        feature_selection_stability.groupby(
            ["symbol", "feature_profile", "model", "feature"], as_index=False
        )
        .agg(selected_folds=("fold", "nunique"))
    )
    feature_selection_stability["outer_folds"] = settings.validation.outer_splits
    feature_selection_stability["selection_frequency"] = (
        feature_selection_stability["selected_folds"]
        / feature_selection_stability["outer_folds"]
    )
    feature_selection_stability = feature_selection_stability.sort_values(
        ["symbol", "feature_profile", "model", "selection_frequency", "feature"],
        ascending=[True, True, True, False, True],
        kind="stable",
    ).reset_index(drop=True)

    significance_rows: list[dict[str, object]] = []
    selection: dict[str, dict[str, object]] = {}
    primary = settings.validation.selection_metric
    primary_fold = f"fold_{primary}_mean"
    for symbol in sorted(predictions["symbol"].unique()):
        symbol_metrics = candidate_metrics[candidate_metrics["symbol"] == symbol]
        baselines = symbol_metrics[symbol_metrics["candidate_type"] == "baseline"]
        best_baseline = baselines.sort_values(
            [primary_fold, "fold_brier_score_mean", "model"],
            ascending=[False, True, True],
            kind="stable",
        ).iloc[0]
        ml_metrics = symbol_metrics[symbol_metrics["candidate_type"] == "ml"].copy()
        ml_metrics["selection_eligible"] = (
            ml_metrics["convergence_observed"].fillna(0).eq(0)
            | ml_metrics["converged_folds"].fillna(0).eq(
                ml_metrics["convergence_observed"].fillna(0)
            )
        )
        ml_metrics = ml_metrics.sort_values(
            [primary_fold, "fold_brier_score_mean", "feature_profile", "model"],
            ascending=[False, True, True, True],
            kind="stable",
        )
        symbol_predictions = predictions[predictions["symbol"] == symbol]
        baseline_predictions = symbol_predictions[
            symbol_predictions["model"] == best_baseline["model"]
        ].sort_values("trade_date", kind="stable")
        for _, candidate in ml_metrics.iterrows():
            candidate_predictions = symbol_predictions[
                (symbol_predictions["feature_profile"] == candidate["feature_profile"])
                & (symbol_predictions["model"] == candidate["model"])
            ].sort_values("trade_date", kind="stable")
            if not np.array_equal(
                candidate_predictions["trade_date"].to_numpy(),
                baseline_predictions["trade_date"].to_numpy(),
            ):
                raise ValueError("Candidate and baseline OOF dates are not paired")
            stats = moving_block_bootstrap_difference(
                candidate_predictions["target"].to_numpy(dtype=int),
                candidate_predictions["probability_odd"].to_numpy(dtype=float),
                baseline_predictions["probability_odd"].to_numpy(dtype=float),
                candidate_threshold=candidate_predictions["threshold"].to_numpy(
                    dtype=float
                ),
                baseline_threshold=baseline_predictions["threshold"].to_numpy(
                    dtype=float
                ),
                metric=primary,
                repeats=settings.validation.bootstrap_repeats,
                block_rows=settings.validation.bootstrap_block_rows,
                random_seed=(
                    settings.validation.random_seed
                    + len(significance_rows) * 17
                ),
            )
            candidate_fold_scores = []
            baseline_fold_scores = []
            for fold in sorted(candidate_predictions["fold"].unique()):
                candidate_fold = candidate_predictions[
                    candidate_predictions["fold"] == fold
                ]
                baseline_fold = baseline_predictions[
                    baseline_predictions["fold"] == fold
                ]
                candidate_fold_scores.append(
                    classification_metrics(
                        candidate_fold["target"].to_numpy(dtype=int),
                        candidate_fold["probability_odd"].to_numpy(dtype=float),
                        threshold=candidate_fold["threshold"].to_numpy(dtype=float),
                    )[primary]
                )
                baseline_fold_scores.append(
                    classification_metrics(
                        baseline_fold["target"].to_numpy(dtype=int),
                        baseline_fold["probability_odd"].to_numpy(dtype=float),
                        threshold=baseline_fold["threshold"].to_numpy(dtype=float),
                    )[primary]
                )
            fold_differences = np.asarray(candidate_fold_scores) - np.asarray(
                baseline_fold_scores
            )
            significance_rows.append(
                {
                    "symbol": symbol,
                    "feature_profile": candidate["feature_profile"],
                    "model": candidate["model"],
                    "baseline_model": best_baseline["model"],
                    "fold_difference_mean": float(fold_differences.mean()),
                    "fold_difference_min": float(fold_differences.min()),
                    "fold_wins": int((fold_differences > 0.0).sum()),
                    "outer_folds": int(len(fold_differences)),
                    **stats,
                }
            )
        symbol_sig_indices = [
            index
            for index, row in enumerate(significance_rows)
            if row["symbol"] == symbol
        ]
        adjusted = holm_adjust(
            np.asarray(
                [
                    significance_rows[index]["p_value_one_sided"]
                    for index in symbol_sig_indices
                ]
            )
        )
        for index, p_value in zip(symbol_sig_indices, adjusted, strict=True):
            significance_rows[index]["p_value_holm"] = float(p_value)

        eligible_metrics = ml_metrics[ml_metrics["selection_eligible"]]
        if eligible_metrics.empty:
            raise ValueError(f"No converged ML candidate is eligible for {symbol}")
        champion = eligible_metrics.iloc[0]
        champion_stats = next(
            row
            for row in significance_rows
            if row["symbol"] == symbol
            and row["feature_profile"] == champion["feature_profile"]
            and row["model"] == champion["model"]
        )
        convergence_ok = bool(
            pd.isna(champion.get("convergence_observed"))
            or int(champion.get("convergence_observed", 0)) == 0
            or int(champion.get("converged_folds", 0))
            == int(champion.get("convergence_observed", 0))
        )
        promoted = bool(
            champion_stats["ci_lower_95"] > 0.0
            and champion_stats["p_value_holm"] <= 0.05
            and champion_stats["fold_difference_mean"] > 0.0
            and champion_stats["fold_wins"]
            >= (champion_stats["outer_folds"] // 2 + 1)
            and convergence_ok
        )
        selection[symbol] = {
            "strongest_baseline": str(best_baseline["model"]),
            "primary_score_aggregation": "macro_mean_across_outer_folds",
            "baseline_primary_score": float(best_baseline[primary_fold]),
            "ml_champion_profile": str(champion["feature_profile"]),
            "ml_champion_model": str(champion["model"]),
            "ml_champion_primary_score": float(champion[primary_fold]),
            "ml_champion_oof_threshold_mean": float(champion["threshold_mean"]),
            "ml_champion_input_feature_count": int(
                champion["input_feature_count"]
            ),
            "ml_champion_selected_feature_count_mean": float(
                champion["selected_feature_count_mean"]
            ),
            "ml_champion_selected_feature_count_min": int(
                champion["selected_feature_count_min"]
            ),
            "ml_champion_selected_feature_count_max": int(
                champion["selected_feature_count_max"]
            ),
            "ml_champion_blend_weight_mean": float(
                champion["blend_weight_mean"]
            ),
            "ml_champion_blend_weight_min": float(
                champion["blend_weight_min"]
            ),
            "ml_champion_blend_weight_max": float(
                champion["blend_weight_max"]
            ),
            "difference_vs_baseline": float(
                champion_stats["fold_difference_mean"]
            ),
            "pooled_difference_vs_baseline": float(champion_stats["difference"]),
            "outer_fold_wins": int(champion_stats["fold_wins"]),
            "difference_ci_lower_95": float(champion_stats["ci_lower_95"]),
            "difference_ci_upper_95": float(champion_stats["ci_upper_95"]),
            "p_value_holm": float(champion_stats["p_value_holm"]),
            "all_iterative_folds_converged": convergence_ok,
            "promoted_over_baseline": promoted,
            "deployment_choice": (
                f"{champion['feature_profile']}::{champion['model']}"
                if promoted
                else str(best_baseline["model"])
            ),
        }
    significance = pd.DataFrame(significance_rows)
    candidate_metrics["selection_eligible"] = candidate_metrics.apply(
        lambda row: bool(
            row["candidate_type"] == "baseline"
            or pd.isna(row.get("convergence_observed"))
            or int(row.get("convergence_observed", 0)) == 0
            or int(row.get("converged_folds", 0))
            == int(row.get("convergence_observed", 0))
        ),
        axis=1,
    )
    candidate_metrics["selected_ml_champion"] = candidate_metrics.apply(
        lambda row: bool(
            row["candidate_type"] == "ml"
            and row["feature_profile"]
            == selection[str(row["symbol"])]["ml_champion_profile"]
            and row["model"] == selection[str(row["symbol"])]["ml_champion_model"]
        ),
        axis=1,
    )
    return NestedValidationResult(
        predictions=predictions,
        candidate_metrics=candidate_metrics,
        fold_search=fold_search,
        feature_selection_stability=feature_selection_stability,
        significance=significance,
        selection=selection,
    )


def permutation_importance_for_champions(
    frame: pd.DataFrame,
    result: NestedValidationResult,
    settings: V2Settings,
) -> pd.DataFrame:
    """Compute importance only on each champion's untouched outer-fold rows."""

    rows: list[dict[str, object]] = []
    for symbol, choice in result.selection.items():
        profile = str(choice["ml_champion_profile"])
        model_name = str(choice["ml_champion_model"])
        columns = settings.feature_profiles[profile]
        model = next(item for item in settings.models if item.name == model_name)
        symbol_frame = frame[frame["symbol"] == symbol].sort_values(
            "trade_date", kind="stable"
        ).reset_index(drop=True)
        outer = expanding_outer_splits(
            len(symbol_frame),
            splits=settings.validation.outer_splits,
            test_rows=settings.validation.outer_test_rows,
            gap_rows=settings.validation.gap_rows,
        )
        fold_contract = result.fold_search[
            (result.fold_search["symbol"] == symbol)
            & (result.fold_search["feature_profile"] == profile)
            & (result.fold_search["model"] == model_name)
        ].set_index("fold")
        for fold, (train_indices, test_indices) in enumerate(outer):
            contract = fold_contract.loc[fold]
            parameters = json.loads(str(contract["best_parameters"]))
            threshold = float(contract["threshold"])
            train = symbol_frame.iloc[train_indices]
            test = symbol_frame.iloc[test_indices]
            estimator = build_estimator(
                model.name,
                parameters,
                random_seed=settings.validation.random_seed + 3000 + fold,
            )
            _fit(estimator, train.loc[:, columns], train["target"].astype(int))

            def scorer(fitted: object, features: pd.DataFrame, target: pd.Series) -> float:
                model_probability = probability_odd(fitted, features)
                probability = blend_with_poisson_baseline(
                    model_probability,
                    features,
                    blend_weight=float(parameters.get("blend_weight", 1.0)),
                )
                metrics = classification_metrics(
                    target.to_numpy(dtype=int), probability, threshold=threshold
                )
                return float(metrics[settings.validation.selection_metric])

            importance = permutation_importance(
                estimator,
                test.loc[:, columns],
                test["target"].astype(int),
                scoring=scorer,
                n_repeats=settings.validation.permutation_repeats,
                random_state=settings.validation.random_seed + 4000 + fold,
                n_jobs=1,
            )
            for feature, mean, standard_deviation in zip(
                columns,
                importance.importances_mean,
                importance.importances_std,
                strict=True,
            ):
                rows.append(
                    {
                        "symbol": symbol,
                        "feature_profile": profile,
                        "model": model_name,
                        "fold": fold,
                        "feature": feature,
                        "importance_mean": float(mean),
                        "importance_std": float(standard_deviation),
                    }
                )
    folds = pd.DataFrame(rows)
    summary = (
        folds.groupby(["symbol", "feature_profile", "model", "feature"], as_index=False)
        .agg(
            importance_mean=("importance_mean", "mean"),
            importance_fold_std=("importance_mean", "std"),
            positive_folds=("importance_mean", lambda values: int((values > 0).sum())),
            evaluated_folds=("fold", "nunique"),
        )
        .sort_values(["symbol", "importance_mean"], ascending=[True, False])
    )
    return summary.reset_index(drop=True)


def fit_full_development_champion(
    frame: pd.DataFrame,
    *,
    symbol: str,
    settings: V2Settings,
    selection: dict[str, object],
) -> tuple[object, dict[str, object]]:
    """Refit the frozen ML champion on all Development rows, never Test."""

    profile = str(selection["ml_champion_profile"])
    model_name = str(selection["ml_champion_model"])
    columns = settings.feature_profiles[profile]
    model = next(item for item in settings.models if item.name == model_name)
    symbol_frame = frame[frame["symbol"] == symbol].sort_values(
        "trade_date", kind="stable"
    )
    parameters, threshold, inner_score, threshold_score = tune_inner(
        symbol_frame, columns, model, settings
    )
    estimator = build_estimator(
        model_name,
        parameters,
        random_seed=settings.validation.random_seed + 5000,
    )
    _fit(estimator, symbol_frame.loc[:, columns], symbol_frame["target"].astype(int))
    selected_columns = selected_feature_names(estimator, columns)
    bundle = {
        "symbol": symbol,
        "feature_profile": profile,
        "feature_columns": columns,
        "selected_feature_columns": selected_columns,
        "input_feature_count": len(columns),
        "selected_feature_count": len(selected_columns),
        "selector_method": str(estimator.named_steps["select"].method),
        "model": model_name,
        "parameters": parameters,
        "blend_weight": float(parameters.get("blend_weight", 1.0)),
        "blend_baseline_feature": "poisson_odd_probability",
        "threshold": threshold,
        "inner_score": inner_score,
        "inner_threshold_score": threshold_score,
        "development_start": symbol_frame["trade_date"].min().date().isoformat(),
        "development_end": symbol_frame["trade_date"].max().date().isoformat(),
        "development_rows": len(symbol_frame),
        "sealed_test_evaluated": False,
    }
    return estimator, bundle
