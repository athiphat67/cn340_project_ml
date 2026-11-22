import tempfile
import unittest
from pathlib import Path

import yaml

from src.task1.contracts import load_experiment_settings


def experiment_config() -> dict:
    return {
        "task1": {
            "features": {
                "return_lags": [1, 5],
                "rolling_windows": [3, 10],
                "parity_windows": [3, 5],
                "selected_columns": [
                    "return_1d",
                    "previous_tick_parity",
                ],
            },
            "intraday": {
                "enabled": True,
                "availability_approved": True,
                "bar_minutes": 30,
                "timestamp_semantics": "start",
                "minimum_bars_per_day": 2,
                "include_sequence_features": True,
                "include_overnight_gap_feature": True,
            },
            "training": {
                "random_seed": 42,
                "cv_splits": 3,
                "n_jobs": 1,
                "search_verbose": 0,
                "selection_metric": "balanced_accuracy",
                "train_lookback_rows": 60,
            },
            "selection": {},
            "models": {
                "majority": {"enabled": True, "parameters": {}},
            },
        }
    }


class ExperimentContractTests(unittest.TestCase):
    def load(self, config: dict):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "experiment.yaml"
            path.write_text(yaml.safe_dump(config), encoding="utf-8")
            return load_experiment_settings(path)

    def test_loads_feature_reduction_and_recency_settings(self):
        settings = self.load(experiment_config())
        self.assertEqual(settings.features.parity_windows, (3, 5))
        self.assertEqual(
            settings.features.selected_columns,
            ("return_1d", "previous_tick_parity"),
        )
        self.assertTrue(settings.intraday.include_sequence_features)
        self.assertTrue(settings.intraday.include_overnight_gap_feature)
        self.assertEqual(settings.training.train_lookback_rows, 60)

    def test_overnight_gap_feature_defaults_to_disabled(self):
        config = experiment_config()
        del config["task1"]["intraday"]["include_overnight_gap_feature"]
        settings = self.load(config)
        self.assertFalse(settings.intraday.include_overnight_gap_feature)

    def test_loads_train_only_decision_threshold_grid(self):
        config = experiment_config()
        config["task1"]["training"]["tune_decision_threshold"] = True
        config["task1"]["training"]["decision_threshold_grid"] = [0.4, 0.5, 0.6]
        settings = self.load(config)
        self.assertTrue(settings.training.tune_decision_threshold)
        self.assertEqual(settings.training.decision_threshold_grid, (0.4, 0.5, 0.6))

    def test_rejects_duplicate_or_forbidden_selected_columns(self):
        duplicate = experiment_config()
        duplicate["task1"]["features"]["selected_columns"] = [
            "return_1d",
            "return_1d",
        ]
        with self.assertRaisesRegex(ValueError, "must not contain duplicates"):
            self.load(duplicate)

        forbidden = experiment_config()
        forbidden["task1"]["features"]["selected_columns"] = ["target"]
        with self.assertRaisesRegex(ValueError, "metadata/target"):
            self.load(forbidden)

        non_string = experiment_config()
        non_string["task1"]["features"]["selected_columns"] = [
            "return_1d",
            123,
        ]
        with self.assertRaisesRegex(ValueError, "must be strings"):
            self.load(non_string)

    def test_rejects_lookback_too_short_for_time_series_cv(self):
        config = experiment_config()
        config["task1"]["training"]["train_lookback_rows"] = 4
        with self.assertRaisesRegex(ValueError, "must exceed cv_splits"):
            self.load(config)

    def test_loads_symbol_specific_features_and_lookbacks(self):
        config = experiment_config()
        config["task1"]["features"]["selected_columns"] = None
        config["task1"]["features"]["selected_columns_by_symbol"] = {
            "ADVANC": ["previous_tick_parity"],
            "KBANK": ["return_1d", "previous_tick_parity"],
        }
        config["task1"]["training"]["train_lookback_rows"] = None
        config["task1"]["training"]["train_lookback_rows_by_symbol"] = {
            "ADVANC": 120,
            "KBANK": None,
        }

        settings = self.load(config)

        self.assertEqual(
            settings.features.selected_columns_by_symbol,
            {
                "ADVANC": ("previous_tick_parity",),
                "KBANK": ("return_1d", "previous_tick_parity"),
            },
        )
        self.assertEqual(
            settings.training.train_lookback_rows_by_symbol,
            {"ADVANC": 120, "KBANK": None},
        )

    def test_rejects_ambiguous_or_incomplete_symbol_specific_settings(self):
        ambiguous = experiment_config()
        ambiguous["task1"]["features"]["selected_columns_by_symbol"] = {
            "ADVANC": ["previous_tick_parity"],
            "KBANK": ["previous_tick_parity"],
        }
        with self.assertRaisesRegex(ValueError, "either.*selected_columns"):
            self.load(ambiguous)

        incomplete = experiment_config()
        incomplete["task1"]["features"]["selected_columns"] = None
        incomplete["task1"]["features"]["selected_columns_by_symbol"] = {
            "ADVANC": ["previous_tick_parity"],
        }
        with self.assertRaisesRegex(ValueError, "contain exactly"):
            self.load(incomplete)


if __name__ == "__main__":
    unittest.main()
