import json
import logging
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

from src.task3.versions1 import p04_baselines as baselines
from src.task3.versions1.p00_config import load_task3_config


class BaselineFormulaTests(unittest.TestCase):
    def test_naive_returns_previous_close_without_fitting(self):
        previous = pd.Series([100.0, 102.0])

        prediction = baselines.naive(previous)

        pd.testing.assert_series_equal(
            prediction,
            previous.rename("prediction"),
        )

    def test_drift_scales_train_daily_drift_by_observed_gap(self):
        prediction = baselines.drift(
            pd.Series([100.0, 100.0]),
            pd.Series([1.0, 3.0]),
            0.5,
        )

        pd.testing.assert_series_equal(
            prediction,
            pd.Series([100.5, 101.5], name="prediction"),
        )

    def test_mean_delta_uses_one_train_fitted_constant(self):
        prediction = baselines.mean_delta(pd.Series([100.0, 200.0]), 1.25)

        pd.testing.assert_series_equal(
            prediction,
            pd.Series([101.25, 201.25], name="prediction"),
        )


class MetricTests(unittest.TestCase):
    def test_train_scale_is_mean_absolute_train_delta(self):
        scale = baselines.train_scale(pd.Series([-2.0, 1.0, 3.0]))

        self.assertAlmostEqual(scale, 2.0)

    def test_mase_uses_the_explicit_train_scale(self):
        self.assertAlmostEqual(baselines.mase(3.0, 2.0), 1.5)
        self.assertAlmostEqual(baselines.mase(3.0, 6.0), 0.5)

    def test_skill_score_is_separate_from_mase(self):
        self.assertAlmostEqual(baselines.skill_score(8.0, 10.0), 0.2)
        self.assertAlmostEqual(baselines.skill_score(12.0, 10.0), -0.2)

    def test_zero_scale_and_zero_naive_mae_are_rejected(self):
        with self.assertRaises(baselines.BaselineError):
            baselines.mase(1.0, 0.0)
        with self.assertRaises(baselines.BaselineError):
            baselines.skill_score(1.0, 0.0)

    def test_naive_has_mase_one_on_train(self):
        actual = pd.Series([102.0, 101.0, 105.0])
        previous = pd.Series([100.0, 102.0, 101.0])
        scale = baselines.train_scale(actual - previous)
        naive_mae = float((actual - previous).abs().mean())

        metrics = baselines.regression_metrics(
            actual,
            baselines.naive(previous),
            scale=scale,
            naive_mae=naive_mae,
        )

        self.assertAlmostEqual(metrics["mase"], 1.0)
        self.assertAlmostEqual(metrics["skill_score"], 0.0)


class BootstrapTests(unittest.TestCase):
    def test_same_seed_produces_identical_interval(self):
        actual = np.array([100.0, 102.0, 101.0, 105.0])
        model = np.array([100.0, 102.0, 101.5, 104.5])
        naive = np.array([99.0, 100.0, 102.0, 101.0])

        first = baselines.paired_bootstrap_ci(actual, model, naive, seed=42)
        second = baselines.paired_bootstrap_ci(actual, model, naive, seed=42)

        self.assertEqual(first, second)

    def test_mismatched_arrays_are_rejected(self):
        with self.assertRaises(baselines.BaselineError):
            baselines.paired_bootstrap_ci([1.0], [1.0, 2.0], [1.0], seed=42)


class ReleasedDataTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.master_dir = Path("data/final_data/master-prices-v1")
        cls.available = (cls.master_dir / baselines.FINAL_MASTER_FILENAME).is_file()

    def test_loader_materializes_only_train_and_valid(self):
        if not self.available:
            self.skipTest("Released Master V1 is not present")
        config = load_task3_config()

        frames, evidence = baselines.load_modeling_history(config)

        self.assertEqual(set(frames), {"train", "valid"})
        self.assertFalse(evidence["test_values_materialized"])
        self.assertLess(
            max(frame["trade_date"].max() for frame in frames.values()),
            config.evaluation_splits["test"]["start_date"],
        )
        self.assertEqual(len(frames["train"]), 3402)
        self.assertEqual(len(frames["valid"]), 601)

    def test_run_writes_metrics_without_test_results(self):
        if not self.available:
            self.skipTest("Released Master V1 is not present")
        with tempfile.TemporaryDirectory() as directory:
            config = load_task3_config(
                output_root=Path(directory),
                run_id="20260826T160000000000Z",
                seed=42,
            )

            result = baselines.run_baselines(
                config,
                logging.getLogger("test_task3_p04_baselines"),
            )

            self.assertEqual(result, 0)
            output_dir = config.output_dir(baselines.BASELINE_PHASE)
            metrics = json.loads(
                (output_dir / baselines.BASELINE_METRICS_FILENAME).read_text()
            )
            comparison = json.loads(
                (output_dir / baselines.PARAMETERIZATION_FILENAME).read_text()
            )
            manifest = json.loads((output_dir / "run_manifest.json").read_text())
            self.assertEqual(metrics["evaluated_splits"], ["train", "valid"])
            for symbol_result in metrics["by_symbol"].values():
                self.assertEqual(set(symbol_result["splits"]), {"train", "valid"})
            self.assertFalse(comparison["comparison_protocol"]["test_values_used"])
            self.assertFalse(manifest["test_values_used"])
            self.assertEqual(
                set(comparison["selected_parameterization_by_symbol"]),
                {"KBANK", "ADVANC"},
            )


if __name__ == "__main__":
    unittest.main()
