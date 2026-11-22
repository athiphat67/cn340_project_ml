"""Classification metrics and prediction records for Task 1."""

from __future__ import annotations

from typing import Any, Sequence

import numpy as np
from sklearn.metrics import (
    accuracy_score,
    balanced_accuracy_score,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
)


METRIC_NAMES = ("accuracy", "balanced_accuracy", "f1", "precision", "recall")


def classification_metrics(
    actual: Sequence[int], predicted: Sequence[int]
) -> dict[str, Any]:
    """Calculate the approved metrics with fixed Even/Odd class ordering."""

    y_true = np.asarray(actual, dtype=int)
    y_pred = np.asarray(predicted, dtype=int)
    if y_true.ndim != 1 or y_pred.ndim != 1 or len(y_true) != len(y_pred):
        raise ValueError("actual and predicted must be equal-length 1D sequences")
    if len(y_true) == 0:
        raise ValueError("Cannot evaluate an empty prediction set")
    if set(np.unique(y_true)) - {0, 1} or set(np.unique(y_pred)) - {0, 1}:
        raise ValueError("Task 1 metrics accept only classes 0 and 1")

    matrix = confusion_matrix(y_true, y_pred, labels=[0, 1])
    return {
        "rows": int(len(y_true)),
        "accuracy": float(accuracy_score(y_true, y_pred)),
        "balanced_accuracy": float(balanced_accuracy_score(y_true, y_pred)),
        "f1": float(f1_score(y_true, y_pred, pos_label=1, zero_division=0)),
        "precision": float(
            precision_score(y_true, y_pred, pos_label=1, zero_division=0)
        ),
        "recall": float(recall_score(y_true, y_pred, pos_label=1, zero_division=0)),
        "confusion_matrix": {
            "labels": ["Even", "Odd"],
            "values": matrix.astype(int).tolist(),
        },
        "class_counts": {
            "Even": int((y_true == 0).sum()),
            "Odd": int((y_true == 1).sum()),
        },
    }


def model_selection_key(metrics: dict[str, Any], primary_metric: str) -> tuple[float, ...]:
    """Create a deterministic ranking key without consulting the test set."""

    if primary_metric not in {"accuracy", "balanced_accuracy", "f1"}:
        raise ValueError(f"Unsupported selection metric: {primary_metric}")
    secondary = [name for name in ("balanced_accuracy", "f1", "accuracy") if name != primary_metric]
    return tuple(float(metrics[name]) for name in (primary_metric, *secondary))
