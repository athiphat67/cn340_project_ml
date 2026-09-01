import json
import math
import tempfile
import unittest
from pathlib import Path


def setUpModule() -> None:
    """Skip when the pinned v2 datasets are absent.

    `data/final_data/` is gitignored, so a fresh checkout — CI included — has no
    pinned 30m artifacts to verify checksums against. These cases assert on the
    real released data and cannot run without it; the same convention is already
    used by `test_task3_p05_features.FeatureArtifactTests`.
    """
    if not (Path(__file__).resolve().parents[1] / "data" / "final_data").is_dir():
        raise unittest.SkipTest("pinned v2 datasets (data/final_data) are not present")


class TestTask3V2F6(unittest.TestCase):
    def test_run_f8_freezes_baselines_and_metrics(self):
        from src.task3.versions2.v2_04_baselines import run_f8

        repo_root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as tmp:
            result = run_f8(repo_root, Path(tmp), "20260830T000000000016Z")
            self.assertEqual(result["overall_status"], "PASS")
            run_dir = Path(tmp) / "20260830T000000000016Z"
            metrics = json.loads((run_dir / "baseline_metrics.json").read_text())
            freeze = json.loads((run_dir / "metric_freeze.json").read_text())
            self.assertEqual(set(metrics["baselines"]), {"B1", "B2", "B3", "B4"})
            self.assertEqual(metrics["previous_close_proof"]["source"], "daily master previous available trade date")
            self.assertEqual(metrics["previous_close_proof"]["mismatch_count"], 0)
            self.assertEqual(metrics["previous_close_proof"]["matched_rows"], metrics["sample_rows"])
            self.assertEqual(metrics["sample_key_parity"]["status"], "PASS")
            self.assertTrue(metrics["sample_key_parity"]["all_equal"])
            self.assertEqual(len(metrics["sample_key_parity"]["checks"]), 8)
            for check in metrics["sample_key_parity"]["checks"]:
                self.assertEqual(check["expected_n"], check["baseline_n"]["B1"])
                self.assertEqual(len(set(check["baseline_key_sha256"].values())), 1)
            self.assertFalse(metrics["baseline_definitions"]["B4"]["params"]["fit_intercept"])
            self.assertTrue(metrics["b4_gate"]["skill_greater_than_minus_0_10"])
            self.assertEqual(metrics["mase_scale_rows"], {"ADVANC": 181, "KBANK": 178})
            self.assertEqual(metrics["mase_scale"], freeze["mase_scale"])
            self.assertAlmostEqual(freeze["mase_scale"]["ADVANC"], 0.988950276243094)
            self.assertAlmostEqual(freeze["mase_scale"]["KBANK"], 0.4353932584269663)
            self.assertTrue(all(value > 0 for value in freeze["mase_scale"].values()))
            self.assertEqual(
                set(freeze["metric_formulas"]),
                {"mae_level", "rmse_level", "mase", "r2_level", "skill_vs_b1"},
            )
            self.assertEqual(freeze["metric_roles"]["r2_level"], "diagnostic_only")
            for baseline in metrics["baselines"].values():
                for symbol, summary in baseline.items():
                    self.assertIn("mean_fold_rmse_level", summary)
                    self.assertIn("mean_fold_mase", summary)
                    self.assertIn("mean_fold_r2_level", summary)
                    for fold in summary["folds"]:
                        self.assertGreaterEqual(fold["rmse_level"], fold["mae_level"])
                        self.assertAlmostEqual(
                            fold["mase"],
                            fold["mae_level"] / metrics["mase_scale"][symbol],
                        )
                        self.assertTrue(math.isfinite(fold["r2_level"]))
            self.assertEqual(freeze["status"], "FROZEN")
            self.assertFalse(freeze["test_values_accessed"])

    def test_metric_functions_use_same_split_formulas(self):
        from datetime import date, timedelta

        import pandas as pd

        from src.task3.versions2.v2_04_baselines import (
            _mae,
            _mase,
            _r2,
            _rmse,
            _shifted_rolling_gap_median,
            _skill,
        )

        actual = pd.Series([10.0, 12.0, 14.0])
        predicted = pd.Series([9.0, 12.0, 16.0])
        self.assertEqual(_mae(actual, predicted), 1.0)
        self.assertAlmostEqual(_rmse(actual, predicted), (5.0 / 3.0) ** 0.5)
        self.assertEqual(_mase(model_mae=1.0, scale=2.0), 0.5)
        self.assertAlmostEqual(_r2(actual, predicted), 0.375)
        self.assertAlmostEqual(_skill(model_mae=0.8, baseline_mae=1.0), 0.2)
        with self.assertRaisesRegex(ValueError, "MASE scale must be positive"):
            _mase(model_mae=1.0, scale=0.0)
        frame = pd.DataFrame(
            {
                "symbol": ["KBANK"] * 21,
                "trade_date": [date(2025, 1, 1) + timedelta(days=index) for index in range(21)],
                "target_gap": list(range(1, 22)),
            }
        )
        original = _shifted_rolling_gap_median(frame)
        frame.loc[20, "target_gap"] = 999
        perturbed = _shifted_rolling_gap_median(frame)
        self.assertEqual(original.iloc[20], 10.5)
        self.assertEqual(perturbed.iloc[20], original.iloc[20])

    def test_run_f7_validates_train_target_gap_and_reconstruction(self):
        from src.task3.versions2.v2_03_eda import run_f7

        repo_root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as tmp:
            result = run_f7(repo_root, Path(tmp), "20260830T000000000015Z")
            self.assertEqual(result["overall_status"], "PASS")
            run_dir = Path(tmp) / "20260830T000000000015Z"
            payload = json.loads((run_dir / "label_validation.json").read_text())
            self.assertEqual(payload["rows"], 359)
            self.assertEqual(payload["missing_target_keys"], 0)
            self.assertEqual(payload["max_reconstruction_error"], 0.0)
            self.assertEqual(payload["anchor_bar_end_distribution"], {"15:30": 359})
            self.assertTrue(payload["checks"]["anchor_bar_end_is_15_30"])
            self.assertTrue((run_dir / "labels_train.parquet").exists())

    def test_run_f6_creates_train_only_report_and_14_plots(self):
        from src.task3.versions2.v2_03_eda import run_f6

        repo_root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as tmp:
            result = run_f6(repo_root, Path(tmp), "20260830T000000000014Z")
            self.assertEqual(result["overall_status"], "PASS")
            run_dir = Path(tmp) / "20260830T000000000014Z"
            report = json.loads((run_dir / "eda_report.json").read_text())
            self.assertEqual(report["split"], "train")
            self.assertEqual(report["train_end_exclusive"], "2026-02-11")
            self.assertFalse(report["validation_values_accessed"])
            self.assertFalse(report["test_values_accessed"])
            self.assertEqual(len(list(run_dir.glob("*.png"))), 14)
            self.assertEqual(set(report["eda_questions"]), {f"E{index}" for index in range(1, 15)})
            self.assertTrue(all(item["status"] == "ANSWERED" for item in report["eda_questions"].values()))
            self.assertTrue(all((run_dir / item["plot"]).exists() for item in report["eda_questions"].values()))
            self.assertEqual(report["eda_questions"]["E3"]["evidence"]["release_12_30_present"], 94)
            self.assertEqual(report["eda_questions"]["E3"]["evidence"]["release_13_30_missing"], 6)
            self.assertEqual(len(report["eda_questions"]["E12"]["evidence"]["single_symbol_dates"]), 17)
            self.assertEqual(report["eda_questions"]["E13"]["evidence"]["dropped_symbol_days_count"], 29)
            self.assertEqual(
                set(report["bounded_feature_hypotheses"]),
                {"F1_intraday_path", "F2_range_volatility", "F3_context_calendar"},
            )


if __name__ == "__main__":
    unittest.main()
