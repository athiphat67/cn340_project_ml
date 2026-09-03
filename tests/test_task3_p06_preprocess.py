import json
import logging
import tempfile
import unittest
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.dummy import DummyRegressor

from src.task3.versions1 import p05_features as features
from src.task3.versions1 import p06_preprocess as preprocess
from src.task3.versions1.p00_config import load_task3_config
from src.task3.versions1.utils import file_sha256
from tests.test_task3_p05_features import FeatureTestCase


class PreprocessingTestCase(FeatureTestCase):
    def usable_frame(self) -> pd.DataFrame:
        built = features.build_features(self.frame(rows=40))
        usable, _ = features.drop_warmup(built)
        return usable.reset_index(drop=True)


class MissingValueTests(PreprocessingTestCase):
    def test_assert_no_nan_rejects_nan_and_infinity(self):
        frame = self.usable_frame()
        preprocess.assert_no_nan(frame, features.feature_names())

        with_nan = frame.copy()
        with_nan.loc[0, "close_lag_1"] = np.nan
        with self.assertRaisesRegex(preprocess.PreprocessingError, "non-finite"):
            preprocess.assert_no_nan(with_nan, features.feature_names())

        with_infinity = frame.copy()
        with_infinity.loc[0, "return_1"] = np.inf
        with self.assertRaisesRegex(preprocess.PreprocessingError, "non-finite"):
            preprocess.assert_no_nan(with_infinity, features.feature_names())


class PipelineMappingTests(PreprocessingTestCase):
    def test_pipeline_accepts_bundle_without_calendar_features(self):
        frame = self.usable_frame().loc[lambda value: value["symbol"] == "KBANK"]
        bundle = features.feature_bundle_spec()["F0"]
        registry = [
            item for item in features.feature_registry() if item["name"] in bundle
        ]
        pipeline = preprocess.build_pipeline(
            "ridge",
            DummyRegressor(),
            registry=registry,
        )

        pipeline.fit(frame[bundle], frame["target_delta"])
        transformed = pipeline.named_steps["preprocess"].transform(frame[bundle])

        self.assertEqual(transformed.shape, (len(frame), 1))
        self.assertEqual(
            pipeline.named_steps["preprocess"].get_feature_names_out().tolist(),
            ["close_lag_1"],
        )

    def test_scaled_and_tree_pipelines_follow_registry_semantics(self):
        frame = self.usable_frame().loc[lambda value: value["symbol"] == "KBANK"]
        feature_columns = list(features.feature_names())
        x = frame[feature_columns]
        y = frame["target_delta"]

        scaled = preprocess.build_pipeline("ridge", DummyRegressor())
        scaled.fit(x, y)
        scaled_preprocessor = scaled.named_steps["preprocess"]
        scaled_values = pd.DataFrame(
            scaled_preprocessor.transform(x),
            columns=scaled_preprocessor.get_feature_names_out(),
        )
        self.assertAlmostEqual(float(scaled_values["close_lag_1"].median()), 0.0)
        self.assertIn("day_of_week_", " ".join(scaled_values.columns))
        self.assertIn("month_", " ".join(scaled_values.columns))

        tree = preprocess.build_pipeline("random_forest", DummyRegressor())
        tree.fit(x, y)
        tree_preprocessor = tree.named_steps["preprocess"]
        tree_values = pd.DataFrame(
            tree_preprocessor.transform(x),
            columns=tree_preprocessor.get_feature_names_out(),
        )
        np.testing.assert_allclose(tree_values["close_lag_1"], x["close_lag_1"])
        self.assertIn("day_of_week_", " ".join(tree_values.columns))

        gradient_boosting = preprocess.build_pipeline(
            "gradient_boosting", DummyRegressor()
        )
        gradient_boosting.fit(x, y)
        gradient_values = gradient_boosting.named_steps["preprocess"].transform(x)
        self.assertEqual(gradient_values.shape, tree_values.shape)

        with self.assertRaisesRegex(preprocess.PreprocessingError, "Unknown model family"):
            preprocess.build_pipeline("unknown", DummyRegressor())

    def test_transform_does_not_refit_and_unknown_calendar_is_ignored(self):
        frame = self.usable_frame().loc[lambda value: value["symbol"] == "KBANK"]
        feature_columns = list(features.feature_names())
        x = frame[feature_columns]
        y = frame["target_delta"]
        pipeline = preprocess.build_pipeline("mlp", DummyRegressor())
        pipeline.fit(x.iloc[:-2], y.iloc[:-2])
        transformer = pipeline.named_steps["preprocess"]
        scaler = transformer.named_transformers_["continuous"]
        encoder = transformer.named_transformers_["calendar"]
        center_before = scaler.center_.copy()
        categories_before = [values.copy() for values in encoder.categories_]
        unseen = x.iloc[-2:].copy()
        unseen.loc[:, "day_of_week"] = 99
        unseen.loc[:, "month"] = 99

        pipeline.predict(unseen)

        np.testing.assert_allclose(scaler.center_, center_before)
        for actual, expected in zip(encoder.categories_, categories_before, strict=True):
            np.testing.assert_array_equal(actual, expected)

    def test_fitted_pipeline_round_trips_through_joblib(self):
        frame = self.usable_frame().loc[lambda value: value["symbol"] == "ADVANC"]
        feature_columns = list(features.feature_names())
        x = frame[feature_columns]
        y = frame["target_delta"]
        pipeline = preprocess.build_pipeline("ridge", DummyRegressor())
        pipeline.fit(x, y)
        expected = pipeline.predict(x)

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "pipeline.joblib"
            joblib.dump(pipeline, path)
            loaded = joblib.load(path)

        np.testing.assert_allclose(loaded.predict(x), expected)


class FitScopeTests(PreprocessingTestCase):
    def test_fit_scope_proof_is_stable_and_names_exact_rows(self):
        frame = self.usable_frame()
        first = preprocess.fit_scope_proof(frame, scope="example-fold-train")
        second = preprocess.fit_scope_proof(
            frame.sample(frac=1.0, random_state=9),
            scope="example-fold-train",
        )

        self.assertEqual(first, second)
        self.assertEqual(first["row_count"], len(frame))
        self.assertEqual(first["symbols"], ["ADVANC", "KBANK"])
        self.assertEqual(len(first["fit_index_sha256"]), 64)


class PreprocessingArtifactTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.master_path = Path("data/final_data/master-prices-v1/master_prices_v1.parquet")
        cls.available = cls.master_path.is_file()

    def test_run_writes_frozen_spec_and_fold_fit_scope_without_test(self):
        if not self.available:
            self.skipTest("Released Master V1 is not present")
        with tempfile.TemporaryDirectory() as directory:
            output_root = Path(directory)
            config = load_task3_config(
                output_root=output_root,
                run_id="20260826T180000000001Z",
            )
            self.assertEqual(
                features.run_features(config, logging.getLogger("phase5-for-phase6")),
                0,
            )
            feature_dir = config.output_dir(features.FEATURE_PHASE)

            result = preprocess.run_preprocessing(
                config,
                logging.getLogger("test_task3_p06_preprocess.integration"),
                features_dir=feature_dir,
            )

            self.assertEqual(result, 0)
            output_dir = config.output_dir(preprocess.PREPROCESS_PHASE)
            self.assertEqual(
                {path.name for path in output_dir.iterdir()},
                {
                    preprocess.PREPROCESSING_SPEC_FILENAME,
                    preprocess.FIT_SCOPE_PROOF_FILENAME,
                    "run_manifest.json",
                },
            )
            spec = json.loads(
                (output_dir / preprocess.PREPROCESSING_SPEC_FILENAME).read_text()
            )
            proof = json.loads(
                (output_dir / preprocess.FIT_SCOPE_PROOF_FILENAME).read_text()
            )
            manifest = json.loads((output_dir / "run_manifest.json").read_text())
            self.assertEqual(spec["transformations"]["ridge_mlp"], "RobustScaler")
            self.assertEqual(spec["transformations"]["tree_continuous"], "passthrough")
            self.assertEqual(
                spec["transformations"]["calendar"],
                'OneHotEncoder(handle_unknown="ignore")',
            )
            self.assertEqual(spec["outlier_policy"]["action"], "retain_all_rows")
            for diagnostic in spec["outlier_policy"]["by_symbol"].values():
                self.assertEqual(diagnostic["rows_retained"], diagnostic["train_rows"])
            self.assertEqual(len(proof["fold_fits"]), 20)
            self.assertEqual(len(proof["final_train_fits"]), 4)
            self.assertTrue(all(item["validation_transform_only"] for item in proof["fold_fits"]))
            self.assertTrue(all(item["valid_transform_only"] for item in proof["final_train_fits"]))
            self.assertFalse(proof["test_values_used"])
            self.assertFalse(manifest["test_values_used"])
            self.assertNotIn("test.parquet", " ".join(manifest["inputs"]))
            for item in proof["fold_fits"]:
                self.assertLess(item["end_date"], item["transform_start_date"])

    def test_run_rejects_empty_phase5_cutoff_checks(self):
        if not self.available:
            self.skipTest("Released Master V1 is not present")
        with tempfile.TemporaryDirectory() as directory:
            config = load_task3_config(
                output_root=Path(directory),
                run_id="20260826T180000000002Z",
            )
            self.assertEqual(
                features.run_features(config, logging.getLogger("phase5-empty-cutoff")),
                0,
            )
            feature_dir = config.output_dir(features.FEATURE_PHASE)
            cutoff_path = feature_dir / features.CUTOFF_PROOF_FILENAME
            cutoff = json.loads(cutoff_path.read_text())
            cutoff["checks"] = {}
            cutoff_path.write_text(json.dumps(cutoff))
            manifest_path = feature_dir / "run_manifest.json"
            manifest = json.loads(manifest_path.read_text())
            manifest["outputs"][features.CUTOFF_PROOF_FILENAME] = file_sha256(
                cutoff_path
            )
            manifest_path.write_text(json.dumps(manifest))

            with self.assertRaisesRegex(
                preprocess.PreprocessingError,
                "cutoff proof",
            ):
                preprocess.run_preprocessing(
                    config,
                    logging.getLogger("test_task3_p06_preprocess.empty-cutoff"),
                    features_dir=feature_dir,
                )


if __name__ == "__main__":
    unittest.main()
