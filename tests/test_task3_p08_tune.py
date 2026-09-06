import unittest
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

from src.task3.versions1 import p08_tune as tuning


class Phase8ProtocolTests(unittest.TestCase):
    def test_shared_frozen_folds_are_chronological(self):
        start = date(2016, 8, 25)
        end = date(2023, 8, 25)
        dates = pd.date_range(start, end, freq="D").date
        frame = pd.DataFrame(
            {
                "trade_date": dates,
                "target_delta": np.zeros(len(dates)),
            }
        )
        partitions = tuning.fold_partitions(frame)
        self.assertEqual(len(partitions), 5)
        for fold, fold_train, fold_validation in partitions:
            self.assertLess(
                fold_train["trade_date"].max(),
                fold_validation["trade_date"].min(),
                msg=f"fold {fold['fold']} crosses time",
            )
            self.assertEqual(
                fold_validation["trade_date"].min(),
                fold["validation_start"],
            )

    def test_frozen_search_spaces_have_six_configurations_and_phase7_default_first(self):
        for family in tuning.MODEL_FAMILIES:
            configurations = tuning.ordered_search_space(family)
            self.assertEqual(len(configurations), 6)
            for key, value in tuning.DEFAULT_MODEL_PARAMETERS[family].items():
                self.assertEqual(configurations[0][key], value)

    def test_top_family_selection_uses_score_then_frozen_simplicity_tie_break(self):
        scores = {
            "ridge": -0.0100,
            "gradient_boosting": -0.0105,
            "random_forest": -0.0300,
            "mlp": -0.0104,
        }
        self.assertEqual(
            tuning.select_top_families(scores),
            ["ridge", "gradient_boosting"],
        )

    def test_search_plan_counts_phase7_defaults_inside_twelve_configuration_budget(self):
        plan = tuning.build_search_plan(["ridge", "mlp"])
        self.assertEqual(len(plan), 12)
        self.assertEqual(sum(item["reused_from_phase7"] for item in plan), 2)
        self.assertEqual(
            [item["configuration_order"] for item in plan if item["model_family"] == "ridge"],
            [1, 2, 3, 4, 5, 6],
        )

    def test_hyperparameter_ranking_uses_best_score_without_family_tie_margin(self):
        ranked = tuning._rank_family_configurations(
            [
                {
                    "configuration_order": 1,
                    "selection_score": -0.0052,
                    "all_fits_converged": True,
                },
                {
                    "configuration_order": 6,
                    "selection_score": -0.0043,
                    "all_fits_converged": True,
                },
            ]
        )
        self.assertEqual(ranked[0]["configuration_order"], 6)

    def test_phase8_source_has_no_test_parquet_access_path(self):
        source = Path(tuning.__file__).read_text(encoding="utf-8")
        self.assertNotIn("test.parquet", source)


class Phase8AcceptanceTests(unittest.TestCase):
    def test_circular_block_bootstrap_is_reproducible_and_preserves_block_order(self):
        differences = np.arange(8, dtype="float64")
        first = tuning.circular_moving_block_bootstrap(
            differences,
            samples=12,
            block_length=3,
            seed=42,
            return_indices=True,
        )
        second = tuning.circular_moving_block_bootstrap(
            differences,
            samples=12,
            block_length=3,
            seed=42,
            return_indices=True,
        )
        np.testing.assert_array_equal(first["indices"], second["indices"])
        np.testing.assert_allclose(first["means"], second["means"])
        indices = first["indices"]
        for row in indices:
            for offset in range(0, len(row), 3):
                block = row[offset : offset + 3]
                if len(block) > 1:
                    np.testing.assert_array_equal(
                        block[1:],
                        (block[:-1] + 1) % len(differences),
                    )

    def test_moving_block_confidence_interval_detects_clear_improvement(self):
        result = tuning.moving_block_bootstrap_ci(
            np.full(40, 0.5),
            samples=2000,
            block_length=5,
            confidence_level=0.95,
            seed=42,
        )
        self.assertGreater(result["lower"], 0.0)
        self.assertEqual(result["mean_improvement"], 0.5)

    def test_stability_report_applies_all_three_frozen_thresholds(self):
        passing = tuning.stability_report(
            {
                42: [0.03, 0.04, 0.05, 0.03, 0.04],
                43: [0.02, 0.03, 0.04, 0.02, 0.03],
                44: [0.04, 0.05, 0.03, 0.04, 0.05],
            }
        )
        self.assertTrue(passing["passed"])
        self.assertEqual(passing["positive_fold_count"], 5)

        failing = tuning.stability_report(
            {
                42: [-0.01, 0.03, -0.02, 0.04, -0.01],
                43: [-0.02, 0.02, -0.01, 0.03, -0.02],
                44: [-0.01, 0.01, -0.03, 0.02, -0.01],
            }
        )
        self.assertFalse(failing["passed"])
        self.assertFalse(failing["median_skill_gate"])
        self.assertFalse(failing["positive_folds_gate"])

    def test_select_model_uses_naive_when_no_finalist_passes(self):
        decision = tuning.select_model(
            [
                {
                    "finalist_id": "ridge-01",
                    "model_family": "ridge",
                    "configuration_order": 1,
                    "validation_metrics": {"skill_score": -0.01},
                    "acceptance": {"passed_all": False},
                }
            ]
        )
        self.assertEqual(decision["selected_type"], "naive")
        self.assertIsNone(decision["selected_finalist_id"])

    def test_select_model_prefers_simpler_family_inside_frozen_margin(self):
        decision = tuning.select_model(
            [
                {
                    "finalist_id": "mlp-02",
                    "model_family": "mlp",
                    "configuration_order": 2,
                    "validation_metrics": {"skill_score": 0.0310},
                    "acceptance": {"passed_all": True},
                },
                {
                    "finalist_id": "ridge-03",
                    "model_family": "ridge",
                    "configuration_order": 3,
                    "validation_metrics": {"skill_score": 0.0301},
                    "acceptance": {"passed_all": True},
                },
            ]
        )
        self.assertEqual(decision["selected_finalist_id"], "ridge-03")


if __name__ == "__main__":
    unittest.main()
