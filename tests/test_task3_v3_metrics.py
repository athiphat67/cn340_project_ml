"""T3 fixture gates for Task 3 v3 M8 measurement."""

from __future__ import annotations

import math
import unittest
from datetime import date

import pandas as pd

from src.task3.versions3.pipeline.errors import ContractError
from src.task3.versions3.pipeline.evaluate import metrics, slices


def score_fixture() -> pd.DataFrame:
    """Four-row worked example independent of the metric implementation."""
    return pd.DataFrame(
        {
            "symbol": pd.Series(["ADVANC"] * 4, dtype="string"),
            "trade_date": [date(2024, 1, day) for day in range(2, 6)],
            "config_id": pd.Series(["C03"] * 4, dtype="string"),
            "model_variant": pd.Series(["A"] * 4, dtype="string"),
            "y_hat": pd.Series([1.0, 1.0, 1.0, 1.0], dtype="float64"),
            "P_hat_raw": pd.Series([9.0, 22.0, 30.0, 36.0], dtype="float64"),
            "P_hat_snap": pd.Series([9.0, 22.0, 30.0, 36.0], dtype="float64"),
            "fallback_flag": pd.Series([""] * 4, dtype="string"),
            "block_id": pd.Series(["FB1.1", "FB1.2", "FB2.1", "FB3.1"], dtype="string"),
            "run_id": pd.Series(
                ["20260902T130000Z-develop-abc12345"] * 4, dtype="string"
            ),
            "y": pd.Series([2.0, -1.0, 1.0, 5.0], dtype="float64"),
            "P": pd.Series([10.0, 20.0, 30.0, 40.0], dtype="float64"),
            "L": pd.Series([8.0, 21.0, 29.0, 35.0], dtype="float64"),
            "P_hat_B0": pd.Series([8.0, 21.0, 29.0, 35.0], dtype="float64"),
            "fold_id": pd.Series(["F1", "F1", "F2", "F3"], dtype="string"),
            "split_id": pd.Series(["S1_GOLD_DEV"] * 4, dtype="string"),
            "staleness_days": pd.Series([23, 44, 45, 177], dtype="int64"),
            "error": pd.Series([1.0, -2.0, 0.0, 4.0], dtype="float64"),
            "squared_error": pd.Series([1.0, 4.0, 0.0, 16.0], dtype="float64"),
            "absolute_error": pd.Series([1.0, 2.0, 0.0, 4.0], dtype="float64"),
            "b0_squared_error": pd.Series([4.0, 1.0, 1.0, 25.0], dtype="float64"),
            "loss_diff_B0": pd.Series([-3.0, 3.0, -1.0, -9.0], dtype="float64"),
            "tick": pd.Series([1.0] * 4, dtype="float64"),
            "session_schedule_v": pd.Series(["A", "A", "B", "B"], dtype="string"),
            "calendar_authority": pd.Series(
                ["CALENDAR_OFFICIAL"] * 4, dtype="string"
            ),
            "label_source": pd.Series(["setsmart_eod"] * 4, dtype="string"),
            "feature_history_tier": pd.Series(["GOLD"] * 4, dtype="string"),
            "fallback_layer": pd.Series([1, 1, 1, 1], dtype="int64"),
            "tick_band": pd.Series(["TICK_1.00"] * 4, dtype="string"),
            "SHORT_SESSION": pd.Series([False, True, False, False], dtype="bool"),
            "DATA_INCOMPLETE": pd.Series([False, True, False, False], dtype="bool"),
            "XD_OFFICIAL": pd.Series([False, False, True, False], dtype="bool"),
            "XD_UNVERIFIED": pd.Series([False] * 4, dtype="bool"),
            "XD_UNKNOWN": pd.Series([False] * 4, dtype="bool"),
            "L_lag_bars": pd.Series([0, 1, 0, 0], dtype="int64"),
            "f0c_ca_window_open": pd.Series([0.0, 0.0, 1.0, 0.0], dtype="float64"),
        }
    )


class MetricPanelTest(unittest.TestCase):
    def test_metric_panel_matches_the_worked_example(self) -> None:
        panel = metrics.metric_panel(
            score_fixture(),
            expected_rows=4,
            s1_eligible_rows=8,
            s1_label_covered_rows=10,
        )

        self.assertEqual(panel["identity"]["symbol"], "ADVANC")
        self.assertEqual(panel["population"]["n"], 4)
        self.assertAlmostEqual(panel["magnitude"]["rmse_raw"], math.sqrt(5.25))
        self.assertEqual(panel["magnitude"]["mae"], 1.75)
        self.assertEqual(panel["magnitude"]["median_absolute_error"], 1.5)
        self.assertEqual(panel["magnitude"]["bias"], 0.75)
        self.assertAlmostEqual(panel["magnitude"]["p90_absolute_error"], 3.4)
        self.assertAlmostEqual(panel["relative_skill"]["r2_os"], 10.0 / 31.0)
        self.assertAlmostEqual(panel["percentage"]["mape"], 7.5)
        self.assertAlmostEqual(panel["tick_diagnostics"]["exact_tick_accuracy"], 0.25)
        self.assertAlmostEqual(panel["tick_diagnostics"]["within_one_tick_accuracy"], 0.5)
        self.assertAlmostEqual(panel["tick_diagnostics"]["within_two_ticks_accuracy"], 0.75)
        self.assertEqual(panel["gap_association"]["status"], "NA_CONSTANT")
        self.assertAlmostEqual(panel["direction"]["three_class_accuracy"], 0.75)
        self.assertEqual(panel["direction"]["confusion_matrix"]["-1"]["1"], 1)
        self.assertEqual(panel["operational_quality"]["prediction_coverage"], 1.0)
        self.assertEqual(panel["population"]["oof_window_coverage"], 0.5)
        self.assertEqual(panel["population"]["label_lineage_coverage"], 0.4)

    def test_metric_panel_rejects_a_stored_error_with_the_wrong_sign(self) -> None:
        scores = score_fixture()
        scores["error"] = -scores["error"]

        with self.assertRaisesRegex(ContractError, "P - P_hat_raw"):
            metrics.metric_panel(scores, expected_rows=4)


class MandatorySlicesTest(unittest.TestCase):
    def test_binary_complements_and_empty_registered_buckets_are_reported(self) -> None:
        output = slices.mandatory_slices(score_fixture())
        lookup = {
            (entry["family"], entry["value"]): entry
            for entry in output
        }

        self.assertEqual(lookup[("main", "ALL")]["n"], 4)
        self.assertEqual(lookup[("fold", "F1")]["n"], 2)
        self.assertEqual(lookup[("SHORT_SESSION", "true")]["n"], 1)
        self.assertEqual(lookup[("SHORT_SESSION", "false")]["n"], 3)
        self.assertEqual(
            lookup[("SHORT_SESSION", "true")]["n"]
            + lookup[("SHORT_SESSION", "false")]["n"],
            4,
        )
        self.assertEqual(lookup[("staleness", "89-176")]["n"], 0)
        self.assertEqual(lookup[("staleness", "89-176")]["status"], "NA_EMPTY")
        self.assertEqual(lookup[("label_source", "yahoo_chart")]["n"], 0)
        self.assertEqual(lookup[("feature_history_tier", "MIXED")]["n"], 0)
        self.assertEqual(lookup[("intraday_halt", "NOT_AVAILABLE")]["n"], 0)
        self.assertEqual(
            lookup[("intraday_halt", "NOT_AVAILABLE")]["status"],
            "NOT_AVAILABLE",
        )


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
