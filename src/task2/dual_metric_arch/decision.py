"""Paired dual-metric acceptance and explicitly purged fitting roles."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np


def metric_values(y, scores, threshold: float = .5) -> dict:
    """Compute binary confusion metrics with strict alignment and both true classes."""
    truth, scores = np.asarray(y, dtype=int), np.asarray(scores, dtype=float)
    if truth.ndim != 1 or scores.shape != truth.shape or not len(truth) or not np.isfinite(scores).all():
        raise ValueError("metrics require aligned finite scores")
    if set(np.unique(truth)) != {0, 1}:
        raise ValueError("balanced metrics require both true classes")
    predicted = scores >= threshold
    tp, fp = int((predicted & (truth == 1)).sum()), int((predicted & (truth == 0)).sum())
    fn, tn = int((~predicted & (truth == 1)).sum()), int((~predicted & (truth == 0)).sum())
    tpr, tnr = tp / (tp + fn), tn / (tn + fp)
    return {"balanced_accuracy": (tpr + tnr) / 2, "accuracy": (tp + tn) / len(truth),
            "recall_up": tpr, "recall_down": tnr, "precision_up": tp / max(1, tp + fp),
            "predicted_up": tp + fp, "true_up": tp, "false_up": fp, "n_samples": len(truth),
            "confusion_matrix": [[tn, fp], [fn, tp]]}


def margins(metrics: dict, baselines: dict) -> dict:
    """Require separate positive margins against each metric's strongest comparator."""
    if not baselines:
        raise ValueError("at least one baseline is required")
    ba = max(baselines, key=lambda k: baselines[k]["balanced_accuracy"])
    acc = max(baselines, key=lambda k: baselines[k]["accuracy"])
    db = metrics["balanced_accuracy"] - baselines[ba]["balanced_accuracy"]
    da = metrics["accuracy"] - baselines[acc]["accuracy"]
    return {"balanced_accuracy_margin": db, "accuracy_margin": da, "minimum_margin": min(db, da),
            "binding_balanced_accuracy": ba, "binding_accuracy": acc, "passes": bool(db > 0 and da > 0)}


def decision_key(row: dict) -> tuple:
    return (row["passes"], row["minimum_margin"], row["metrics"]["balanced_accuracy"],
            row["metrics"]["accuracy"], -abs(row["threshold"] - .5), -row["threshold"])


def choose_threshold(y, scores, baselines: dict, thresholds: list[float]) -> dict:
    """Return a deterministic two-metric choice and its complete bounded frontier."""
    frontier = []
    for threshold in thresholds:
        metrics = metric_values(y, scores, threshold)
        frontier.append({"threshold": float(threshold), "metrics": metrics, **margins(metrics, baselines)})
    best = max(frontier, key=decision_key)
    return {**best, "frontier": frontier}


@dataclass(frozen=True)
class Partition:
    fit: np.ndarray
    selection: np.ndarray
    refit: np.ndarray
    decision: np.ndarray


def partition(data, outer_train: np.ndarray, cfg: dict) -> Partition:
    """Split earlier fit/selection and later decision roles with date-verified purges."""
    def split(indices, fraction):
        count = max(2, round(len(indices) * fraction))
        left, right = indices[:-count - cfg["purge_rows"]], indices[-count:]
        if len(left) < 4 or data.identity.outcome_date.iloc[left].max() >= data.identity.prediction_date.iloc[right[0]]:
            raise ValueError("invalid chronological fitting/decision partition")
        return left, right
    refit, decision = split(outer_train, cfg["decision_fraction"])
    fit, selection = split(refit, cfg["inner_valid_fraction"])
    for block in (fit, selection, decision):
        if len(np.unique(data.identity.target.iloc[block])) != 2:
            raise ValueError("both classes required in every inner fitting/selection/decision block")
    return Partition(fit, selection, refit, decision)
