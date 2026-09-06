"""Tests for select_threshold (evaluate.py)."""

import numpy as np

from v2_arch.evaluate import evaluate, select_threshold


class TestSelectThreshold:
    def test_picks_best_balanced_accuracy(self):
        rng = np.random.default_rng(42)
        y_true = np.array([0, 0, 0, 0, 0, 1, 1, 1, 1, 1])
        proba = rng.uniform(0.3, 0.8, size=10)
        grid = [0.3, 0.4, 0.5, 0.6, 0.7]
        result = select_threshold(y_true, proba, grid, primary_metric="balanced_accuracy", tie_break="accuracy")
        assert "threshold" in result
        assert "metrics" in result
        assert 0.3 <= result["threshold"] <= 0.7

    def test_tie_break_uses_accuracy(self):
        y_true = np.array([0, 0, 1, 1, 0, 0, 1, 1, 0, 1])
        proba = np.array([0.2, 0.3, 0.7, 0.8, 0.4, 0.5, 0.6, 0.9, 0.35, 0.55])
        grid = [0.3, 0.5]
        result = select_threshold(y_true, proba, grid)
        m03 = evaluate(y_true, proba, threshold=0.3)
        m05 = evaluate(y_true, proba, threshold=0.5)
        if m03["balanced_accuracy"] > m05["balanced_accuracy"]:
            assert result["threshold"] == 0.3
        elif m05["balanced_accuracy"] > m03["balanced_accuracy"]:
            assert result["threshold"] == 0.5
        else:
            assert result["threshold"] == (0.3 if m03["accuracy"] >= m05["accuracy"] else 0.5)

    def test_single_threshold(self):
        y_true = np.array([0, 1, 0, 1])
        proba = np.array([0.4, 0.6, 0.3, 0.7])
        result = select_threshold(y_true, proba, [0.5])
        assert result["threshold"] == 0.5

    def test_default_grid(self):
        y_true = np.array([0, 0, 1, 1])
        proba = np.array([0.3, 0.4, 0.6, 0.7])
        grid = np.arange(0.30, 0.72, 0.02).round(4).tolist()
        result = select_threshold(y_true, proba, grid)
        assert 0.30 <= result["threshold"] <= 0.70
