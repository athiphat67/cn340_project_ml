"""Metric and uncertainty contracts for final Task 2 evaluation."""

from __future__ import annotations

import numpy as np

from v3_arch.evaluate import evaluate, moving_block_bootstrap_interval


def test_evaluate_reports_symmetric_class_metrics():
    result = evaluate([0, 0, 1, 1], [0.1, 0.8, 0.7, 0.2], threshold=0.5)
    assert result["confusion_matrix"] == [[1, 1], [1, 1]]
    assert result["balanced_accuracy"] == 0.5
    assert result["f1_macro"] == 0.5
    assert result["precision_down"] == 0.5
    assert result["recall_down"] == 0.5
    assert result["precision_up"] == 0.5
    assert result["recall_up"] == 0.5


def test_moving_block_bootstrap_is_deterministic_and_ordered():
    y_true = np.tile([0, 1], 20)
    y_pred = y_true.copy()
    first = moving_block_bootstrap_interval(
        y_true, y_pred, block_length=5, iterations=200, seed=42
    )
    second = moving_block_bootstrap_interval(
        y_true, y_pred, block_length=5, iterations=200, seed=42
    )
    assert first == second
    assert first["lower"] <= first["estimate"] <= first["upper"]
    assert first["estimate"] == 1.0
    assert first["valid_iterations"] == 200
