from __future__ import annotations

import unittest

import numpy as np

from src.task3.versions5.pipeline.evaluation import regression_metrics


class MetricContractTests(unittest.TestCase):
    def test_price_metrics_and_oos_r2_use_the_same_rows(self):
        actual = np.array([10.0, 12.0])
        predicted = np.array([9.0, 14.0])
        cutoff = np.array([9.0, 11.0])

        metrics = regression_metrics(actual, predicted, cutoff)

        self.assertAlmostEqual(metrics["rmse"], np.sqrt(2.5))
        self.assertAlmostEqual(metrics["mae"], 1.5)
        self.assertAlmostEqual(metrics["oos_r2_vs_b0"], -1.5)
        self.assertEqual(metrics["rows"], 2)

    def test_non_finite_predictions_are_a_technical_failure(self):
        with self.assertRaisesRegex(ValueError, "finite"):
            regression_metrics(
                np.array([10.0]), np.array([np.nan]), np.array([9.0])
            )


if __name__ == "__main__":
    unittest.main()
