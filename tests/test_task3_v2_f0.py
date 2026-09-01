import json
import copy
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


class TestTask3V2F0(unittest.TestCase):
    def test_pretest_value_guard_rejects_test_window(self):
        from datetime import date

        from src.task3.versions2.v2_02_split import (
            SealedSplitError,
            assert_pretest_value_window,
        )

        with self.assertRaises(SealedSplitError):
            assert_pretest_value_window(date(2026, 8, 26))

        assert_pretest_value_window(date(2026, 2, 11))

    def test_contract_rejects_wrong_30m_split_boundary(self):
        from src.task3.versions2.v2_00_config import load_config
        from src.task3.versions2.v2_01_contract import validate_contract

        repo_root = Path(__file__).resolve().parents[1]
        config = copy.deepcopy(load_config(repo_root / "configs" / "default.yaml"))
        config["data"]["evaluation_splits_30m"]["test"]["start_date"] = "2026-05-21"

        result = validate_contract(config)

        self.assertEqual(result["status"], "FAIL")
        self.assertFalse(result["checks"]["evaluation_splits_30m_exact"])

    def test_run_f5_creates_split_and_refuses_to_reseal_after_t(self):
        from src.task3.versions2.v2_02_split import run_f5

        repo_root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as tmp:
            result = run_f5(repo_root, Path(tmp), "20260830T000000000009Z")
            run_dir = Path(tmp) / "20260830T000000000009Z"
            split = json.loads((run_dir / "split_manifest.json").read_text())
            folds = json.loads((run_dir / "fold_definitions.json").read_text())
            seal = json.loads((run_dir / "test_seal_attestation.json").read_text())
            self.assertEqual(split["splits"]["train"]["symbol_days"], 359)
            self.assertEqual(split["splits"]["valid"]["symbol_days"], 124)
            self.assertEqual(split["splits"]["test"]["symbol_days"], 126)
            self.assertEqual(folds["warm_up"]["union_dates"], 23)
            self.assertEqual(folds["modeling_train"]["union_dates"], 165)
            self.assertEqual(folds["modeling_train"]["symbol_days"], 319)
            self.assertEqual(len(folds["folds"]), 4)
            test_already_used = bool(
                list(
                    (
                        repo_root / "data" / "processed" / "task3_30m"
                    ).glob("**/features_test*")
                )
            )
            self.assertEqual(result["overall_status"], "FAIL" if test_already_used else "PASS")
            self.assertFalse(seal["test_values_accessed"])
            self.assertEqual(seal["test_artifacts_exist"], test_already_used)
            self.assertTrue(seal["guard_self_test_passed"])

    def test_run_f4_replays_point_in_time_availability(self):
        from src.task3.versions2.v2_02_split import run_f4

        repo_root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as tmp:
            result = run_f4(repo_root, Path(tmp), "20260830T000000000008Z")
            self.assertEqual(result["overall_status"], "PASS")
            payload = json.loads(
                (Path(tmp) / "20260830T000000000008Z" / "cutoff_replay_v2.json").read_text()
            )
            self.assertEqual(payload["prediction_dates_replayed"], 313)
            self.assertEqual(payload["feature_eligible_rows"], 6178)
            self.assertEqual(payload["structurally_excluded_rows"], 1827)
            self.assertEqual(payload["latest_admitted_bar_end"], "15:30")
            self.assertEqual(
                payload["eligible_bars_per_symbol_day"]["distribution"],
                {"9": 6, "10": 509, "11": 94},
            )
            self.assertFalse(payload["ohlc_values_read"])

    def test_run_f3_reconciles_prototype_counts_and_records_limitations(self):
        from src.task3.versions2.v2_02_split import run_f3

        repo_root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as tmp:
            result = run_f3(repo_root, Path(tmp), "20260830T000000000007Z")
            self.assertEqual(result["overall_status"], "PASS_WITH_WARNINGS")
            payload = json.loads(
                (Path(tmp) / "20260830T000000000007Z" / "dataset_acceptance.json").read_text()
            )
            self.assertEqual(payload["reconciliation"]["intraday_rows"], 8005)
            self.assertEqual(payload["reconciliation"]["dropped_disagreed_symbol_days"], 29)
            self.assertTrue(payload["known_limitations"])
            limitations = json.loads(
                (Path(tmp) / "20260830T000000000007Z" / "known_limitations.json").read_text()
            )
            self.assertEqual(set(limitations["limitations"]), {"R1", "R2", "R3", "R4", "R5", "R6", "R7"})
            self.assertEqual(limitations["limitations"]["R2"]["dropped_symbol_days"], 29)

    def test_run_f2_records_set_microstructure_contract(self):
        from src.task3.versions2.v2_02_split import run_f2

        repo_root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as tmp:
            result = run_f2(repo_root, Path(tmp), "20260830T000000000006Z")
            self.assertEqual(result["overall_status"], "PASS")
            payload = json.loads(
                (Path(tmp) / "20260830T000000000006Z" / "microstructure_notes.json").read_text()
            )
            self.assertEqual(payload["cutoff"], "15:45 Asia/Bangkok")
            self.assertEqual(payload["target_forming_label"], "16:30")
            self.assertFalse(payload["test_values_accessed"])

    def test_run_f1_freezes_contract_and_target_spec_without_test_values(self):
        from src.task3.versions2.v2_01_contract import run_f1

        repo_root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as tmp:
            result = run_f1(
                repo_root=repo_root,
                artifact_root=Path(tmp),
                run_id="20260830T000000000003Z",
            )

            self.assertEqual(result["overall_status"], "PASS")
            run_dir = Path(tmp) / "20260830T000000000003Z"
            contract = json.loads((run_dir / "contract_confirmation.json").read_text())
            target = json.loads((run_dir / "target_spec.json").read_text())
            self.assertEqual(contract["cutoff"], "15:45:00 Asia/Bangkok")
            self.assertEqual(contract["deadline_exclusive"], "16:00:00 Asia/Bangkok")
            self.assertEqual(target["anchor"]["latest_admitted_bar_end"], "15:30")
            self.assertEqual(target["target_gap"]["formula"], "official_close_t - last_eligible_close_t")
            self.assertFalse(target["test_values_accessed"])

    def test_version_boundary_blockers_are_closed(self):
        from src.task3.versions2.v2_00_config import load_config
        from src.task3.versions2.v2_01_contract import inspect_version_boundary

        repo_root = Path(__file__).resolve().parents[1]
        config = load_config(repo_root / "configs" / "default.yaml")
        prerequisites = inspect_version_boundary(repo_root, config)

        self.assertTrue(all(prerequisites[key]["status"] == "PASS" for key in ("P1", "P2", "P3", "P4", "P5")))

    def test_run_f0_verifies_pinned_files_and_writes_two_artifacts(self):
        from src.task3.versions2.v2_01_contract import run_f0

        repo_root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as tmp:
            result = run_f0(
                repo_root=repo_root,
                artifact_root=Path(tmp),
                run_id="20260830T000000000000Z",
            )

            self.assertEqual(result["checksum_status"], "PASS")
            self.assertEqual(result["test_values_accessed"], False)
            self.assertEqual(result["validation_values_accessed"], False)
            self.assertEqual(result["overall_status"], "PASS")

            run_dir = Path(tmp) / "20260830T000000000000Z"
            prerequisite = run_dir / "prerequisite_check.json"
            checksums = run_dir / "dataset_checksums.json"
            self.assertTrue(prerequisite.exists())
            self.assertTrue(checksums.exists())

            report = json.loads(prerequisite.read_text())
            self.assertEqual(report["experiment_version"], "task3-30m-v2")
            self.assertFalse(report["test_values_accessed"])
            self.assertIn("P1", report["prerequisites"])

    def test_checksum_verification_does_not_read_parquet_values(self):
        from src.task3.versions2.v2_01_contract import verify_pinned_checksums

        repo_root = Path(__file__).resolve().parents[1]
        result = verify_pinned_checksums(repo_root)

        self.assertEqual(result["status"], "PASS")
        self.assertEqual(len(result["files"]), 5)
        self.assertTrue(all(item["verified"] for item in result["files"]))


if __name__ == "__main__":
    unittest.main()
