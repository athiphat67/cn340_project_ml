"""Evaluation metrics for the v3 30m architecture.

``select_threshold`` sweeps a decision-threshold grid on validation data and
returns the threshold maximising a chosen metric (default balanced accuracy with
an accuracy tie-break), mirroring the Task 2 bake-off convention.
"""

from __future__ import annotations

from typing import Sequence

import numpy as np
from sklearn.metrics import (
    accuracy_score,
    balanced_accuracy_score,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
)


def evaluate(y_true, proba, threshold: float = 0.5) -> dict:
    """Compute the v3 metric dict from true labels and P(Up) probabilities."""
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
        "f1_macro": float(f1_score(y_true, y_pred, average="macro", zero_division=0)),
        "precision_down": float(precision_score(y_true, y_pred, pos_label=0, zero_division=0)),
        "recall_down": float(recall_score(y_true, y_pred, pos_label=0, zero_division=0)),
        "precision_up": float(precision_score(y_true, y_pred, pos_label=1, zero_division=0)),
        "recall_up": float(recall_score(y_true, y_pred, pos_label=1, zero_division=0)),
        "balanced_accuracy": float(balanced_accuracy_score(y_true, y_pred)),
        "confusion_matrix": confusion_matrix(y_true, y_pred, labels=[0, 1]).tolist(),
        "n_samples": int(len(y_true)),
    }


def select_threshold(
    y_true,
    proba,
    grid: Sequence[float],
    primary_metric: str = "balanced_accuracy",
    tie_break: str = "accuracy",
) -> dict:
    """Pick the decision threshold maximising ``primary_metric`` on validation data."""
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


def moving_block_bootstrap_interval(
    y_true,
    y_pred,
    *,
    block_length: int = 5,
    iterations: int = 10_000,
    seed: int = 42,
    confidence_level: float = 0.95,
) -> dict:
    """Balanced-accuracy interval from a chronological moving-block bootstrap."""
    truth = np.asarray(y_true).astype(int)
    prediction = np.asarray(y_pred).astype(int)
    if truth.ndim != 1 or prediction.ndim != 1 or len(truth) != len(prediction):
        raise ValueError("y_true and y_pred must be equal-length one-dimensional arrays")
    if len(truth) < 2 or len(np.unique(truth)) < 2:
        raise ValueError("bootstrap requires at least two samples and both classes")
    if block_length < 1 or block_length > len(truth):
        raise ValueError("block_length must lie between 1 and the sample count")
    if iterations < 1:
        raise ValueError("iterations must be positive")
    if not 0.0 < confidence_level < 1.0:
        raise ValueError("confidence_level must lie strictly between 0 and 1")

    rng = np.random.default_rng(seed)
    starts = np.arange(0, len(truth) - block_length + 1)
    blocks_needed = int(np.ceil(len(truth) / block_length))
    scores: list[float] = []
    attempts = 0
    max_attempts = max(iterations * 20, 100)
    while len(scores) < iterations and attempts < max_attempts:
        chosen = rng.choice(starts, size=blocks_needed, replace=True)
        indices = np.concatenate(
            [np.arange(start, start + block_length) for start in chosen]
        )[: len(truth)]
        sampled_truth = truth[indices]
        attempts += 1
        if len(np.unique(sampled_truth)) < 2:
            continue
        scores.append(float(balanced_accuracy_score(sampled_truth, prediction[indices])))
    if not scores:
        raise ValueError("bootstrap produced no samples containing both classes")

    alpha = (1.0 - confidence_level) / 2.0
    return {
        "estimate": float(balanced_accuracy_score(truth, prediction)),
        "lower": float(np.quantile(scores, alpha)),
        "upper": float(np.quantile(scores, 1.0 - alpha)),
        "confidence_level": float(confidence_level),
        "block_length": int(block_length),
        "requested_iterations": int(iterations),
        "valid_iterations": int(len(scores)),
        "seed": int(seed),
    }
