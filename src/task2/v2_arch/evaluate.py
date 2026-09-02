"""Evaluation metrics for Task 2 (build guide section 5).

``select_threshold`` sweeps a grid of decision thresholds on validation data
and returns the one maximising a chosen metric (default: balanced accuracy,
tie-break: overall accuracy).
"""

from __future__ import annotations

from typing import Sequence

import numpy as np
import pandas as pd
from sklearn.metrics import (
    accuracy_score,
    balanced_accuracy_score,
    confusion_matrix,
    f1_score,
)


def evaluate(y_true, proba, threshold: float = 0.5) -> dict:
    """Compute the task-2 metric dict from true labels and P(Up) probabilities.

    Returns accuracy, F1 for the Up class, balanced accuracy and the confusion
    matrix ordered ``[[TN, FP], [FN, TP]]`` with rows = truth, columns = prediction.
    """
    y_true = np.asarray(y_true).astype(int)
    proba = np.asarray(proba, dtype="float64")
    if len(y_true) != len(proba):
        raise ValueError("y_true and proba lengths differ")
    if len(y_true) == 0:
        raise ValueError("evaluation requires at least one sample")
    y_pred = (proba >= threshold).astype(int)
    return {
        "accuracy": float(accuracy_score(y_true, y_pred)),
        "f1_up": float(f1_score(y_true, y_pred, pos_label=1, zero_division=0)),
        "balanced_accuracy": float(balanced_accuracy_score(y_true, y_pred)),
        "confusion_matrix": confusion_matrix(y_true, y_pred, labels=[0, 1]).tolist(),
        "n_samples": int(len(y_true)),
    }


def monthly_breakdown(index, y_true, y_pred) -> pd.DataFrame:
    """Accuracy and F1 per calendar month from a DatetimeIndex."""
    stamps = pd.to_datetime(pd.Index(index))
    frame = pd.DataFrame(
        {
            "month": stamps.strftime("%Y-%m"),
            "y_true": np.asarray(y_true).astype(int),
            "y_pred": np.asarray(y_pred).astype(int),
        }
    )
    rows = []
    for month, group in frame.groupby("month", sort=True):
        rows.append(
            {
                "month": month,
                "n": int(len(group)),
                "accuracy": float(accuracy_score(group["y_true"], group["y_pred"])),
                "f1_up": float(f1_score(group["y_true"], group["y_pred"], zero_division=0)),
            }
        )
    return pd.DataFrame(rows)


def select_threshold(
    y_true,
    proba,
    grid: Sequence[float],
    primary_metric: str = "balanced_accuracy",
    tie_break: str = "accuracy",
) -> dict:
    """Pick the decision threshold maximising ``primary_metric`` on validation data.

    ``tie_break`` is used when two thresholds achieve the same primary score.
    Returns a dict with ``threshold`` and the ``metrics`` at that threshold.
    """
    best_score = (-1.0, -1.0)
    best_threshold = float(grid[0]) if grid else 0.5
    best_metrics: dict | None = None
    for t in grid:
        metrics = evaluate(y_true, proba, threshold=float(t))
        score = (metrics[primary_metric], metrics[tie_break])
        if score > best_score:
            best_score = score
            best_threshold = float(t)
            best_metrics = metrics
    if best_metrics is None:
        best_metrics = evaluate(y_true, proba, threshold=best_threshold)
    return {"threshold": best_threshold, "metrics": best_metrics}
