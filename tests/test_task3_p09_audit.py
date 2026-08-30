import unittest
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import pandas as pd

from src.task3.versions1 import p09_audit as audit


class Phase9FeatureAuditTests(unittest.TestCase):
    def setUp(self):
        self.matrix = {
            "trade_date": {"status": "APPROVED", "available_when": "calendar_date"},
            "close": {"status": "APPROVED", "available_when": "next_prediction_day"},
        }

    def test_feature_audit_accepts_lagged_market_and_calendar_features(self):
        registry = [
            {
                "name": "close_lag_1",
                "feature_class": "market_data",
                "min_source_lag": 1,
                "source_fields": ["close"],
                "available_at_cutoff": True,
            },
            {
                "name": "day_of_week",
                "feature_class": "calendar",
                "min_source_lag": 0,
                "source_fields": ["trade_date"],
                "available_at_cutoff": True,
            },
        ]
        result = audit.audit_features(registry, self.matrix)
        self.assertEqual(result["status"], "PASS")
        self.assertEqual(result["mapped_feature_count"], 2)

    def test_feature_audit_rejects_current_close_and_target_sources(self):
        registry = [
            {
                "name": "close_t",
                "feature_class": "market_data",
                "min_source_lag": 0,
                "source_fields": ["close", "target_level"],
                "available_at_cutoff": True,
            }
        ]
        result = audit.audit_features(registry, self.matrix)
        self.assertEqual(result["status"], "FAIL")
        self.assertFalse(result["features"][0]["passed"])
        self.assertIn("target_level", result["features"][0]["unmapped_source_fields"])

    def test_registry_loader_accepts_phase5_artifact_wrapper(self):
        entries = audit.registry_entries(
            {"phase": "phase-5-features", "features": [{"name": "close_lag_1"}]}
        )
        self.assertEqual(entries, [{"name": "close_lag_1"}])


class Phase9DiagnosticTests(unittest.TestCase):
    def test_shuffled_target_gate_requires_all_three_conditions(self):
        passing = audit.evaluate_shuffled_result(
            shuffled_skill=-0.01,
            delta_correlation=0.04,
            shuffled_mae=1.2,
            unshuffled_mae=1.1,
        )
        self.assertTrue(passing["passed"])

        suspicious = audit.evaluate_shuffled_result(
            shuffled_skill=0.02,
            delta_correlation=0.25,
            shuffled_mae=1.0,
            unshuffled_mae=1.1,
        )
        self.assertFalse(suspicious["passed"])

    def test_lag_copy_report_identifies_exact_naive_predictions(self):
        predictions = pd.DataFrame(
            {
                "actual_close": [10.0, 12.0, 11.0],
                "close_prev": [9.0, 10.0, 12.0],
                "actual_delta": [1.0, 2.0, -1.0],
                "predicted_delta": [0.0, 0.0, 0.0],
                "predicted_close": [9.0, 10.0, 12.0],
            }
        )
        result = audit.lag1_copy_test(predictions)
        self.assertEqual(result["equal_to_naive_proportion"], 1.0)
        self.assertEqual(result["mae_to_naive"], 0.0)
        self.assertEqual(result["behavior"], "lag_copy")

    def test_behavioral_evaluator_applies_gate_and_directional_thresholds(self):
        result = audit.evaluate_behavioral_predictions(
            original=np.array([100.0, 101.0, 102.0]),
            reordered_restored=np.array([100.0, 101.0, 102.0]),
            constant_predictions=np.array([120.1, 119.9]),
            constant_price=120.0,
            shifted=np.array([110.0, 111.0, 112.0]),
            shift=10.0,
        )
        self.assertEqual(result["status"], "PASS")
        self.assertEqual(result["directional"]["classification"], "normal")
        self.assertEqual(result["directional"]["equivariance_error"]["mae"], 0.0)

    def test_boundary_audit_rejects_test_rows_and_date_overlap(self):
        train = pd.DataFrame({"trade_date": [date(2023, 1, 1), date(2023, 1, 2)]})
        valid = pd.DataFrame({"trade_date": [date(2023, 1, 2), date(2025, 2, 26)]})
        result = audit.audit_boundaries(
            train,
            valid,
            test_start=date(2025, 2, 26),
            blind_test_start=date(2026, 9, 26),
        )
        self.assertEqual(result["status"], "FAIL")
        self.assertFalse(result["checks"]["train_valid_dates_disjoint"])
        self.assertFalse(result["checks"]["no_historical_test_rows"])

    def test_declared_parquet_date_audit_checks_every_manifest_output(self):
        with TemporaryDirectory() as temporary:
            directory = Path(temporary)
            artifact = directory / "oof.parquet"
            pd.DataFrame(
                {"trade_date": [date(2023, 1, 1), date(2025, 2, 25)]}
            ).to_parquet(artifact, index=False)
            (directory / audit.MANIFEST_FILENAME).write_bytes(
                audit.json_bytes(
                    {
                        "phase": "phase-7",
                        "outputs": {artifact.name: audit.file_sha256(artifact)},
                    }
                )
            )
            result = audit.audit_parquet_artifact_dates(
                [directory],
                test_start=date(2025, 2, 26),
                blind_test_start=date(2026, 9, 26),
            )
        self.assertEqual(result["status"], "PASS")
        self.assertEqual(result["parquet_artifact_count"], 1)

    def test_phase9_source_has_no_test_parquet_access_path(self):
        source = Path(audit.__file__).read_text(encoding="utf-8")
        forbidden_name = "test" + ".parquet"
        self.assertNotIn(forbidden_name, source)


if __name__ == "__main__":
    unittest.main()
