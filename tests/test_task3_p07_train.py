import json
import logging
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

import pandas as pd
from sklearn.dummy import DummyRegressor
from sklearn.ensemble import GradientBoostingRegressor, RandomForestRegressor
from sklearn.linear_model import Ridge
from sklearn.neural_network import MLPRegressor

from src.task3.versions1 import p07_train as training
from src.task3.versions1.p00_config import load_task3_config


class Phase7ProtocolTests(unittest.TestCase):
    def test_candidate_models_and_seeds_match_frozen_protocol(self):
        self.assertEqual(
            training.MODEL_FAMILIES,
            ("ridge", "random_forest", "gradient_boosting", "mlp"),
        )
        self.assertEqual(training.candidate_seeds("ridge", 42), [42])
        for family in training.STOCHASTIC_FAMILIES:
            self.assertEqual(training.candidate_seeds(family, 42), [42, 43, 44])

        ridge = training.build_estimator("ridge", 42)
        forest = training.build_estimator("random_forest", 42)
        boosting = training.build_estimator("gradient_boosting", 42)
        mlp = training.build_estimator("mlp", 42)
        self.assertIsInstance(ridge, Ridge)
        self.assertIsInstance(forest, RandomForestRegressor)
        self.assertIsInstance(boosting, GradientBoostingRegressor)
        self.assertIsInstance(mlp, MLPRegressor)
        self.assertEqual(ridge.alpha, 1.0)
        self.assertEqual(forest.n_estimators, 500)
        self.assertEqual((forest.max_depth, forest.min_samples_leaf), (8, 5))
        self.assertEqual(
            (boosting.n_estimators, boosting.learning_rate, boosting.max_depth),
            (200, 0.05, 2),
        )
        self.assertEqual(mlp.hidden_layer_sizes, (32,))
        self.assertEqual(mlp.max_iter, 1000)
        for family in training.STOCHASTIC_FAMILIES:
            self.assertEqual(
                training.build_estimator(family, 44).get_params()["random_state"],
                44,
            )

    def test_bundle_selection_prefers_simpler_bundle_inside_margin(self):
        scores = {
            "F0": 0.0100,
            "F1": 0.0115,
            "F2": 0.0118,
            "F3": 0.0090,
            "F4": 0.0080,
        }

        selection = training.select_feature_bundle(scores)

        self.assertEqual(selection["selected_bundle"], "F0")
        self.assertEqual(selection["best_scoring_bundle"], "F2")
        self.assertEqual(selection["selection_margin"], 0.002)

    def test_frozen_fold_partitions_are_expanding_and_disjoint(self):
        dates = pd.bdate_range("2016-09-23", "2023-08-25").date
        frame = pd.DataFrame({"trade_date": dates})

        partitions = training.fold_partitions(frame)

        self.assertEqual(len(partitions), 5)
        previous_train_rows = 0
        validation_dates: set[date] = set()
        for fold, train, validation in partitions:
            self.assertGreater(len(train), previous_train_rows)
            self.assertLess(train["trade_date"].max(), validation["trade_date"].min())
            current_dates = set(validation["trade_date"])
            self.assertFalse(validation_dates & current_dates)
            validation_dates |= current_dates
            previous_train_rows = len(train)
            self.assertEqual(fold["fold"], len(partitions[: fold["fold"]]))


class Phase7ArtifactTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.features_dir = Path(
            "data/processed/task3/features/20260826T190000000000Z"
        )
        cls.preprocess_dir = Path(
            "data/processed/task3/preprocess/20260826T191000000000Z"
        )
        cls.baseline_dir = Path(
            "data/processed/task3/baseline/20260826T135434776969Z"
        )
        cls.available = all(
            (directory / "run_manifest.json").is_file()
            for directory in (
                cls.features_dir,
                cls.preprocess_dir,
                cls.baseline_dir,
            )
        )

    def test_run_tracks_every_trial_without_valid_or_test_values(self):
        if not self.available:
            self.skipTest("Passing Phase 4-6 artifacts are not present")

        def cheap_estimator(family: str, seed: int):
            if family == "ridge":
                return Ridge(alpha=1.0)
            return DummyRegressor(strategy="mean")

        with tempfile.TemporaryDirectory() as directory:
            config = load_task3_config(
                output_root=Path(directory),
                run_id="20260827T080000000000Z",
                seed=42,
            )
            with mock.patch.object(
                training,
                "build_estimator",
                side_effect=cheap_estimator,
            ):
                result = training.run_experiments(
                    config,
                    logging.getLogger("test_task3_p07_train.integration"),
                    features_dir=self.features_dir,
                    preprocess_dir=self.preprocess_dir,
                    baseline_dir=self.baseline_dir,
                )

            self.assertEqual(result, 0)
            output_dir = config.output_dir(training.EXPERIMENT_PHASE)
            records = [
                json.loads(line)
                for line in (output_dir / training.EXPERIMENT_LOG_FILENAME)
                .read_text()
                .splitlines()
            ]
            manifest = json.loads((output_dir / "run_manifest.json").read_text())
            checksums = json.loads(
                (output_dir / training.MODEL_CHECKSUMS_FILENAME).read_text()
            )

            self.assertEqual(len(records), 30)
            self.assertEqual(
                sum(record["stage"] == "bundle_screen" for record in records),
                10,
            )
            self.assertEqual(
                sum(record["stage"] == "initial_model_comparison" for record in records),
                20,
            )
            self.assertEqual(len(checksums["models"]), 30)
            self.assertEqual(len(list((output_dir / "models").glob("*.joblib"))), 30)
            self.assertEqual(
                len(list((output_dir / "oof_predictions").glob("*.parquet"))),
                30,
            )
            self.assertEqual(
                set(manifest["selected_feature_bundle_by_symbol"]),
                {"ADVANC", "KBANK"},
            )
            self.assertFalse(manifest["external_validation_values_used"])
            self.assertFalse(manifest["test_values_used"])
            input_paths = " ".join(manifest["inputs"])
            self.assertNotIn("features_valid.parquet", input_paths)
            self.assertNotIn("test.parquet", input_paths)
            self.assertTrue(
                all(record["parameterization"] == "delta" for record in records)
            )
            self.assertTrue(
                all(record["oof_predictions_sha256"] for record in records)
            )
            for record in records:
                oof = pd.read_parquet(output_dir / record["oof_predictions_path"])
                self.assertEqual(set(oof["fold"]), {1, 2, 3, 4, 5})
                self.assertFalse(oof.duplicated(["symbol", "trade_date"]).any())
                self.assertLessEqual(oof["trade_date"].max().isoformat(), "2023-08-25")
                pd.testing.assert_series_equal(
                    oof["close_prev"] + oof["predicted_delta"],
                    oof["predicted_close"],
                    check_names=False,
                )
            required = {
                "run_id",
                "hypothesis",
                "trial_sequence",
                "parent_trial_id",
                "task",
                "symbol",
                "code_version",
                "feature_bundle",
                "features",
                "feature_registry_sha256",
                "preprocessing_spec_sha256",
                "parameterization",
                "train_period",
                "valid_period",
                "seed",
                "model",
                "hyperparameters",
                "baseline_metrics",
                "candidate_metrics",
                "cv_boundaries",
                "oof_predictions_sha256",
                "limitations",
            }
            self.assertTrue(all(required <= set(record) for record in records))


if __name__ == "__main__":
    unittest.main()
