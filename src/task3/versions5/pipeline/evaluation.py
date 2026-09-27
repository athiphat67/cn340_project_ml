"""Price-space evaluation for Task 3 v5."""

from __future__ import annotations

import numpy as np


def regression_metrics(
    actual: np.ndarray, predicted: np.ndarray, cutoff_price: np.ndarray
) -> dict[str, float | int | None]:
    actual = np.asarray(actual, dtype=np.float64)
    predicted = np.asarray(predicted, dtype=np.float64)
    cutoff = np.asarray(cutoff_price, dtype=np.float64)
    if not (len(actual) == len(predicted) == len(cutoff)) or len(actual) == 0:
        raise ValueError("Metric arrays must have the same positive length")
    if not all(np.isfinite(values).all() for values in (actual, predicted, cutoff)):
        raise ValueError("Metric inputs and predictions must be finite")
    error = predicted - actual
    absolute = np.abs(error)
    squared = np.square(error)
    baseline_squared = np.square(cutoff - actual)
    baseline_sse = float(baseline_squared.sum())
    rmse = float(np.sqrt(squared.mean()))
    baseline_rmse = float(np.sqrt(baseline_squared.mean()))
    actual_direction = np.sign(actual - cutoff)
    predicted_direction = np.sign(predicted - cutoff)
    zero_mask = actual_direction == 0
    return {
        "rows": int(len(actual)),
        "rmse": rmse,
        "mae": float(absolute.mean()),
        "median_absolute_error": float(np.median(absolute)),
        "mean_signed_error": float(error.mean()),
        "p95_absolute_error": float(np.quantile(absolute, 0.95)),
        "directional_accuracy": float(np.mean(actual_direction == predicted_direction)),
        "zero_move_accuracy": (
            float(np.mean(predicted_direction[zero_mask] == 0)) if zero_mask.any() else None
        ),
        "oos_r2_vs_b0": (
            1.0 - float(squared.sum()) / baseline_sse if baseline_sse > 0 else None
        ),
        "rmse_skill_vs_b0": (
            1.0 - rmse / baseline_rmse if baseline_rmse > 0 else None
        ),
    }
