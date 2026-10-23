"""Nested expanding validation, prespecified feature ablations and uncertainty."""
from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.inspection import permutation_importance
from sklearn.metrics import (accuracy_score, brier_score_loss,
                             confusion_matrix, f1_score, roc_auc_score)
from sklearn.model_selection import TimeSeriesSplit

from .features import feature_columns
from .models import fit_candidate, predict_probability, retained_columns


def metrics(truth, probability, threshold=0.5):
    truth, probability = np.asarray(truth, dtype=int), np.asarray(probability, dtype=float)
    prediction = (probability >= threshold).astype(int)
    matrix = confusion_matrix(truth, prediction, labels=[0, 1])
    class_counts = matrix.sum(axis=1)
    balanced = np.mean(np.diag(matrix)[class_counts > 0] / class_counts[class_counts > 0])
    return {
        "rows": len(truth), "accuracy": float(accuracy_score(truth, prediction)),
        "balanced_accuracy": float(balanced),
        "f1_odd": float(f1_score(truth, prediction, zero_division=0)),
        "brier": float(brier_score_loss(truth, probability)),
        "roc_auc": float(roc_auc_score(truth, probability)) if len(np.unique(truth)) == 2 else None,
        "true_even_pred_even": int(matrix[0, 0]), "true_even_pred_odd": int(matrix[0, 1]),
        "true_odd_pred_even": int(matrix[1, 0]), "true_odd_pred_odd": int(matrix[1, 1]),
        "predicted_odd_share": float(prediction.mean()), "actual_odd_share": float(truth.mean()),
    }


def split_rows(rows, config: dict, *, inner: bool):
    prefix = "inner" if inner else "outer"
    dates = pd.DatetimeIndex(rows.target_date.unique()).sort_values()
    splitter = TimeSeriesSplit(n_splits=config[f"{prefix}_splits"],
                              test_size=config[f"{prefix}_test_size"], gap=config["gap_sessions"])
    for train, valid in splitter.split(dates):
        yield rows.loc[rows.target_date.isin(dates[train])], rows.loc[rows.target_date.isin(dates[valid])]


def select_candidate(rows, specs, catalog, config):
    splits = list(split_rows(rows, config, inner=True))
    scores = []
    for order, spec in enumerate(specs):
        columns = feature_columns(catalog, spec["profile"])
        truth, probs, failure = [], [], None
        for training, valid in splits:
            model, failure = fit_candidate(spec, training, columns, config)
            if model is None:
                break
            truth.extend(valid.target)
            probs.extend(predict_probability(model, valid, columns))
        score = {"candidate": spec["id"], "order": order, "failure": failure}
        if failure is None:
            score.update(metrics(truth, probs, config["threshold"]))
        scores.append(score)
    eligible = [score for score in scores if score["failure"] is None]
    winner = max(eligible, key=lambda s: (s["accuracy"], s["balanced_accuracy"], -s["order"]))
    return specs[winner["order"]], scores


def comparison_choices(specs, scores, config):
    """Choose a model within each fixed feature-count/scaler condition using inner scores."""
    winners = {}
    for group in config.get("comparison_groups", []):
        eligible = [score for score in scores if score["failure"] is None
                    and all(specs[score["order"]].get(key) == value for key, value in group.items())]
        if not eligible:
            raise ValueError(f"No converged inner candidate for comparison group {group}")
        winner = max(eligible, key=lambda s: (s["accuracy"], s["balanced_accuracy"], -s["order"]))
        name = f"workflow/{group['profile']}/{group['normalization']}"
        winners[name] = specs[winner["order"]]
    return winners


def paired_block_interval(truth, candidate, baseline, config):
    """Moving-block bootstrap of paired accuracy difference, not IID-day uncertainty."""
    truth = np.asarray(truth)
    delta = ((np.asarray(candidate) >= config["threshold"]) == truth).astype(float) - ((np.asarray(baseline) >= config["threshold"]) == truth).astype(float)
    rng = np.random.default_rng(config["seed"])
    n, block = len(delta), min(config["bootstrap_block_sessions"], len(delta))
    samples = []
    for _ in range(config["bootstrap_repeats"]):
        starts = rng.integers(0, n - block + 1, size=int(np.ceil(n / block)))
        positions = np.concatenate([np.arange(start, start + block) for start in starts])[:n]
        samples.append(float(delta[positions].mean()))
    low, high = np.quantile(samples, [0.025, 0.975])
    return {"accuracy_difference": float(delta.mean()), "ci95_lower": float(low), "ci95_upper": float(high),
            "block_sessions": block, "repeats": config["bootstrap_repeats"]}


def nested_validation(rows, specs, catalog, config):
    predictions, fold_metrics, inner_scores, importance, selections, group_selections = [], [], [], [], [], []
    for fold, (training, valid) in enumerate(split_rows(rows, config, inner=False)):
        selected, scores = select_candidate(training, specs, catalog, config)
        grouped = comparison_choices(specs, scores, config)
        inner_scores.extend({"outer_fold": fold, **score} for score in scores)
        selected_model = None
        for spec in specs:
            columns = feature_columns(catalog, spec["profile"])
            model, failure = fit_candidate(spec, training, columns, config)
            if failure:
                fold_metrics.append({"fold": fold, "candidate": spec["id"], "failure": failure})
                continue
            selected_groups = [name for name, choice in grouped.items() if choice["id"] == spec["id"]]
            for name in selected_groups:
                group_selections.append({"fold": fold, "workflow": name, "candidate": spec["id"],
                                         "retained_features": retained_columns(model, columns)})
            probability = predict_probability(model, valid, columns)
            train_metrics = metrics(training.target, predict_probability(model, training, columns), config["threshold"])
            score = metrics(valid.target, probability, config["threshold"])
            fold_metrics.append({"fold": fold, "candidate": spec["id"], "failure": None,
                                 "train_end": str(training.target_date.max().date()),
                                 "valid_start": str(valid.target_date.min().date()),
                                 "valid_end": str(valid.target_date.max().date()),
                                 "train_accuracy": train_metrics["accuracy"],
                                 "train_validation_gap": train_metrics["accuracy"] - score["accuracy"], **score})
            for row, prob in zip(valid.itertuples(), probability, strict=True):
                record = {"fold": fold, "target_date": str(row.target_date.date()),
                          "target": int(row.target), "probability_odd": float(prob),
                          "candidate": spec["id"]}
                predictions.append(record)
                if spec["id"] == selected["id"]:
                    predictions.append({**record, "candidate": "selected_workflow"})
                predictions.extend({**record, "candidate": name} for name in selected_groups)
            if spec["id"] == selected["id"]:
                selected_model = model
                kept = retained_columns(model, columns)
                selections.append({"fold": fold, "candidate": spec, "retained_features": kept,
                                   "training_start": str(training.target_date.min().date()),
                                   "training_end": str(training.target_date.max().date())})
                if not isinstance(model, dict):
                    perm = permutation_importance(model, valid[columns], valid.target,
                                                  scoring="accuracy", n_repeats=config["permutation_repeats"],
                                                  random_state=config["seed"], n_jobs=1)
                    importance.extend({"fold": fold, "feature": name,
                                       "importance_mean": float(mean), "importance_std": float(std)}
                                      for name, mean, std in zip(columns, perm.importances_mean, perm.importances_std, strict=True))
        if selected_model is None:
            raise ValueError("Selected model failed outer fit; inspect convergence before proceeding")
    prediction_frame = pd.DataFrame(predictions)
    summaries = []
    expected = len(prediction_frame.loc[prediction_frame.candidate == "selected_workflow"])
    for name, part in prediction_frame.groupby("candidate", sort=False):
        summaries.append({"candidate": name, "all_outer_rows": len(part) == expected,
                          **metrics(part.target, part.probability_odd, config["threshold"])})
    selected_rows = prediction_frame.loc[prediction_frame.candidate == "selected_workflow"]
    comparisons = {}
    for baseline in ("position/majority", "position/previous_parity"):
        baseline_rows = prediction_frame.loc[prediction_frame.candidate == baseline]
        paired = selected_rows.merge(baseline_rows, on=["fold", "target_date", "target"], suffixes=("_candidate", "_baseline"), validate="one_to_one").sort_values("target_date")
        comparisons[baseline] = paired_block_interval(paired.target, paired.probability_odd_candidate,
                                                     paired.probability_odd_baseline, config)
    return {"predictions": prediction_frame, "fold_metrics": pd.DataFrame(fold_metrics),
            "inner_scores": pd.DataFrame(inner_scores), "importance": pd.DataFrame(importance),
            "summary": summaries, "selections": selections, "group_selections": group_selections,
            "paired_comparisons": comparisons}
