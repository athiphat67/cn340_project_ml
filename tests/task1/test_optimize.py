import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

from src.task1.contracts import ModelSpec
from src.task1.optimize import (
    OptimizationSettings,
    _importance_by_fold,
    _importance_summary,
    _screen_one,
    load_optimization_settings,
    run_optimization,
)


def optimization_settings() -> OptimizationSettings:
    return OptimizationSettings(
        lookback_rows=(60, None),
        feature_profiles={"signal": ("signal", "noise")},
        screen_models=(
            ModelSpec(
                name="logistic_regression",
                parameters={
                    "C": [0.1, 1.0],
                    "class_weight": [None],
                    "max_iter": [500],
                },
            ),
        ),
        cv_splits=3,
        selection_metric="balanced_accuracy",
        stability_penalty=0.25,
        permutation_repeats=3,
        minimum_positive_importance_folds=2,
        minimum_reduced_features=1,
        maximum_reduction_score_drop=0.01,
        random_seed=42,
        n_jobs=1,
    )


def modeling_frame() -> pd.DataFrame:
    target = np.asarray([index % 2 for index in range(120)], dtype=int)
    return pd.DataFrame(
        {
            "signal": target.astype(float),
            "noise": np.sin(np.arange(120, dtype=float)),
            "target": target,
        }
    )


class WalkForwardOptimizationTests(unittest.TestCase):
    def test_loads_versioned_search_space(self):
        content = """task1_optimization:
  lookback_rows: [120, null]
  cv_splits: 3
  feature_profiles:
    parity: [previous_tick_parity, intraday_latest_tick_parity]
  screen_models:
    logistic_regression:
      parameters:
        C: [0.1, 1.0]
        class_weight: [null]
        max_iter: [500]
"""
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "optimization.yaml"
            path.write_text(content, encoding="utf-8")
            settings = load_optimization_settings(path)

        self.assertEqual(settings.lookback_rows, (120, None))
        self.assertEqual(
            settings.feature_profiles["parity"],
            ("previous_tick_parity", "intraday_latest_tick_parity"),
        )
        self.assertEqual(settings.screen_models[0].name, "logistic_regression")

    def test_train_only_screen_and_permutation_importance_find_signal(self):
        settings = optimization_settings()
        frame = modeling_frame()
        result, estimator = _screen_one(
            frame,
            ("signal", "noise"),
            settings.screen_models[0],
            settings=settings,
        )
        folds = _importance_by_fold(
            frame,
            ("signal", "noise"),
            estimator,
            symbol="KBANK",
            settings=settings,
        )
        summary = _importance_summary(folds).set_index("feature")

        self.assertGreater(result["best_cv_mean"], 0.95)
        self.assertGreater(
            summary.loc["signal", "importance_mean"],
            summary.loc["noise", "importance_mean"],
        )
        self.assertEqual(summary.loc["signal", "positive_fold_count"], 3)

    def test_rejects_unsafe_run_id_before_reading_inputs(self):
        missing = Path("does-not-exist")
        with self.assertRaisesRegex(ValueError, "run_id"):
            run_optimization(
                missing,
                missing,
                missing,
                missing,
                run_id="../escape",
            )


if __name__ == "__main__":
    unittest.main()
