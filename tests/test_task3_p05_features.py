import json
import logging
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from src.task3.versions1 import p05_features as features
from src.task3.versions1.p00_config import load_task3_config


class FeatureTestCase(unittest.TestCase):
    @staticmethod
    def frame(rows: int = 32) -> pd.DataFrame:
        dates = [date(2024, 1, 2) + timedelta(days=index) for index in range(rows)]
        records = []
        for symbol, offset in (("KBANK", 0.0), ("ADVANC", 100.0)):
            for index, trade_date in enumerate(dates):
                close = 100.0 + offset + index * 0.5
                records.append(
                    {
                        "trade_date": trade_date,
                        "symbol": symbol,
                        "open": close - 0.25,
                        "high": close + 0.75,
                        "low": close - 0.75,
                        "close": close,
                        "volume": 1000.0 + offset + index * 10.0,
                        "is_complete": True,
                    }
                )
        return pd.DataFrame(records)


class FeatureRegistryTests(unittest.TestCase):
    def test_registry_contains_frozen_features_and_complete_metadata(self):
        registry = features.feature_registry()
        by_name = {item["name"]: item for item in registry}

        expected = {
            "close_lag_1",
            "close_lag_2",
            "close_lag_5",
            "close_lag_10",
            "close_delta_1",
            "close_delta_5",
            "return_1",
            "return_5",
            "close_ma_5",
            "close_ma_20",
            "close_to_ma_5",
            "close_to_ma_20",
            "return_std_5",
            "return_std_20",
            "range_1",
            "body_1",
            "prev_gap_days",
            "day_of_week",
            "month",
            "volume_lag_1",
            "volume_change_1",
            "volume_to_ma_20",
        }
        self.assertEqual(set(by_name), expected)
        required = {
            "name",
            "feature_class",
            "formula",
            "min_source_lag",
            "lookback_rows",
            "unit",
            "semantic_type",
            "group_key",
            "bundles",
            "status",
            "source_fields",
            "available_at_cutoff",
            "rationale",
        }
        for item in registry:
            self.assertTrue(required <= set(item))
            self.assertTrue(item["available_at_cutoff"])
            if item["feature_class"] == "market_data":
                self.assertGreaterEqual(item["min_source_lag"], 1)
            else:
                self.assertIn(item["name"], features.CALENDAR_ALLOWLIST)

        self.assertEqual(by_name["close_lag_1"]["min_source_lag"], 1)
        self.assertEqual(by_name["close_lag_2"]["min_source_lag"], 2)
        self.assertEqual(by_name["close_lag_5"]["min_source_lag"], 5)
        self.assertEqual(by_name["close_lag_10"]["min_source_lag"], 10)
        self.assertEqual(
            by_name["return_std_20"]["formula"],
            "close.pct_change().shift(1).rolling(20, min_periods=20).std(ddof=1) ภายใน symbol",
        )

    def test_bundle_spec_is_cumulative_and_close_lag_matches_phase4_name(self):
        bundles = features.feature_bundle_spec()

        self.assertEqual(bundles["F0"], ["close_lag_1"])
        self.assertEqual(bundles["F1"][:1], bundles["F0"])
        self.assertEqual(bundles["F2"][: len(bundles["F1"])], bundles["F1"])
        self.assertEqual(bundles["F4"][: len(bundles["F3"])], bundles["F3"])


class CausalFeatureTests(FeatureTestCase):
    def test_build_features_uses_only_prior_market_rows(self):
        source = self.frame()
        built = features.build_features(source)
        kbank = built[built["symbol"] == "KBANK"].reset_index(drop=True)

        self.assertAlmostEqual(kbank.loc[2, "close_lag_1"], 100.5)
        self.assertAlmostEqual(kbank.loc[2, "close_lag_1"], kbank.loc[2, "close_prev"])
        self.assertAlmostEqual(kbank.loc[2, "close_delta_1"], 0.5)
        self.assertAlmostEqual(kbank.loc[2, "return_1"], 0.5 / 100.0)
        self.assertAlmostEqual(kbank.loc[2, "range_1"], 1.5 / 100.5)
        self.assertAlmostEqual(kbank.loc[2, "body_1"], 0.25 / 100.25)
        self.assertEqual(kbank.loc[2, "prev_gap_days"], 1)
        np.testing.assert_allclose(
            kbank["close_lag_1"],
            kbank["close_prev"],
            equal_nan=True,
        )

    def test_prefix_equivalence_and_future_mutation(self):
        source = self.frame()
        full = features.build_features(source)
        target_date = date(2024, 1, 25)
        prefix = source[source["trade_date"] <= target_date]
        prefix_features = features.build_features(prefix)
        mutated = source.copy()
        future_rows = mutated["trade_date"] > target_date
        mutated.loc[future_rows, ["open", "high", "low", "close", "volume"]] = [
            999998.0,
            999999.0,
            1.0,
            999997.0,
            1.0,
        ]
        mutated_features = features.build_features(mutated)

        feature_columns = list(features.feature_names())
        expected = full[(full["symbol"] == "KBANK") & (full["trade_date"] == target_date)]
        actual_prefix = prefix_features[
            (prefix_features["symbol"] == "KBANK")
            & (prefix_features["trade_date"] == target_date)
        ]
        actual_mutated = mutated_features[
            (mutated_features["symbol"] == "KBANK")
            & (mutated_features["trade_date"] == target_date)
        ]
        np.testing.assert_allclose(expected[feature_columns], actual_prefix[feature_columns])
        np.testing.assert_allclose(expected[feature_columns], actual_mutated[feature_columns])

    def test_current_row_mutation_does_not_change_market_features(self):
        source = self.frame()
        baseline = features.build_features(source)
        mutated = source.copy()
        row = (mutated["symbol"] == "KBANK") & (mutated["trade_date"] == date(2024, 1, 25))
        mutated.loc[row, ["open", "high", "low", "close", "volume"]] = [
            1.0,
            2.0,
            0.5,
            1.5,
            999999.0,
        ]
        changed = features.build_features(mutated)
        feature_columns = list(features.feature_names())
        before = baseline[(baseline["symbol"] == "KBANK") & (baseline["trade_date"] == date(2024, 1, 25))]
        after = changed[(changed["symbol"] == "KBANK") & (changed["trade_date"] == date(2024, 1, 25))]
        np.testing.assert_allclose(before[feature_columns], after[feature_columns])

    def test_cross_symbol_and_input_order_are_isolated(self):
        source = self.frame()
        baseline = features.build_features(source)
        reversed_input = features.build_features(source.sample(frac=1.0, random_state=7))
        feature_columns = list(features.feature_names())
        for mutated_symbol, isolated_symbol in (("ADVANC", "KBANK"), ("KBANK", "ADVANC")):
            mutated = source.copy()
            mutated.loc[mutated["symbol"] == mutated_symbol, "close"] += 10000.0
            changed = features.build_features(mutated)
            expected = baseline[baseline["symbol"] == isolated_symbol].sort_values("trade_date")
            actual = changed[changed["symbol"] == isolated_symbol].sort_values("trade_date")
            np.testing.assert_allclose(expected[feature_columns], actual[feature_columns])
        for symbol in ("KBANK", "ADVANC"):
            expected = baseline[baseline["symbol"] == symbol].sort_values("trade_date")
            shuffled = reversed_input[reversed_input["symbol"] == symbol].sort_values("trade_date")
            np.testing.assert_allclose(expected[feature_columns], shuffled[feature_columns])

    def test_prev_gap_uses_current_date_minus_previous_date(self):
        source = self.frame().loc[lambda frame: frame["trade_date"] <= date(2024, 1, 5)].copy()
        source.loc[source["trade_date"] == date(2024, 1, 5), "trade_date"] = date(2024, 2, 10)
        built = features.build_features(source)
        row = built[(built["symbol"] == "KBANK") & (built["trade_date"] == date(2024, 2, 10))]
        self.assertEqual(row["prev_gap_days"].iloc[0], 37)

    def test_train_to_valid_boundary_carries_history_from_train(self):
        source = self.frame()
        valid_start = date(2024, 1, 25)
        built = features.build_features(source)
        first_valid = built[(built["symbol"] == "KBANK") & (built["trade_date"] == valid_start)]

        self.assertEqual(first_valid["close_lag_1"].iloc[0], 111.0)
        self.assertFalse(first_valid[list(features.feature_names())].isna().any().any())

    def test_warmup_drop_removes_nan_rows_per_symbol_and_keeps_finite_values(self):
        built = features.build_features(self.frame())
        usable, report = features.drop_warmup(built)

        self.assertEqual(report["warmup_rows_by_symbol"], {"ADVANC": 21, "KBANK": 21})
        self.assertEqual(len(usable), len(built) - 42)
        feature_columns = list(features.feature_names())
        self.assertFalse(usable[feature_columns].isna().any().any())
        self.assertTrue(np.isfinite(usable[feature_columns].to_numpy()).all())

    def test_invalid_denominator_stops_phase_instead_of_extending_warmup(self):
        source = self.frame()
        invalid_row = (source["symbol"] == "KBANK") & (
            source["trade_date"] == date(2024, 1, 7)
        )
        source.loc[invalid_row, "open"] = 0.0
        built = features.build_features(source)

        with self.assertRaisesRegex(features.FeatureError, "Invalid denominator"):
            features.drop_warmup(built)

    def test_verify_cutoff_rejects_test_rows(self):
        built = features.build_features(self.frame())
        with self.assertRaises(features.FeatureError):
            features.verify_cutoff(built, test_start=date(2024, 1, 20))


class FeatureArtifactTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.master_path = Path("data/final_data/master-prices-v1/master_prices_v1.parquet")
        cls.available = cls.master_path.is_file()

    def test_run_writes_only_train_and_valid_feature_artifacts(self):
        if not self.available:
            self.skipTest("Released Master V1 is not present")
        with tempfile.TemporaryDirectory() as directory:
            config = load_task3_config(
                output_root=Path(directory),
                run_id="20260826T170000000001Z",
            )
            result = features.run_features(
                config,
                logging.getLogger("test_task3_p05_features.integration"),
            )
            self.assertEqual(result, 0)
            output_dir = config.output_dir(features.FEATURE_PHASE)
            self.assertEqual(
                {path.name for path in output_dir.iterdir()},
                {
                    features.FEATURE_REGISTRY_FILENAME,
                    features.FEATURE_BUNDLE_FILENAME,
                    features.CUTOFF_PROOF_FILENAME,
                    features.WARMUP_FILENAME,
                    features.TEST_SEAL_FILENAME,
                    features.FEATURE_TRAIN_FILENAME,
                    features.FEATURE_VALID_FILENAME,
                    "run_manifest.json",
                },
            )
            seal = json.loads((output_dir / features.TEST_SEAL_FILENAME).read_text())
            cutoff = json.loads((output_dir / features.CUTOFF_PROOF_FILENAME).read_text())
            manifest = json.loads((output_dir / "run_manifest.json").read_text())
            self.assertFalse(seal["test_features_materialized"])
            self.assertEqual(seal["source_rows_materialized"], 4005)
            self.assertEqual(seal["max_trade_date_materialized"], "2025-02-25")
            self.assertFalse(manifest["test_values_used"])
            self.assertEqual(manifest["evaluated_splits"], ["train", "valid"])
            self.assertEqual(
                cutoff["max_prev_gap_days_by_symbol"],
                {"ADVANC": 6, "KBANK": 6},
            )
            self.assertTrue(cutoff["checks"]["prev_gap_matches_phase2"])
            self.assertEqual(len(cutoff["feature_checks"]), 22)
            self.assertTrue(all(item["passed"] for item in cutoff["feature_checks"]))
            for name in (features.FEATURE_TRAIN_FILENAME, features.FEATURE_VALID_FILENAME):
                written = pd.read_parquet(output_dir / name)
                self.assertLess(
                    written["trade_date"].max(),
                    config.evaluation_splits["test"]["start_date"],
                )


if __name__ == "__main__":
    unittest.main()
