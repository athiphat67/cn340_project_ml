import json
import tempfile
import unittest
from pathlib import Path

from src.data_ingestion.master.build_master_dataset import build_master_dataset
from src.data_ingestion.master.point_in_time_acceptance import run_point_in_time_acceptance
from tests.test_build_master_dataset import make_phase7_inputs


class PointInTimeAcceptanceTests(unittest.TestCase):
    def test_cutoff_replay_hides_same_day_close_and_marks_adjusted_price_unapproved(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            normalized_dir, reconciliation_dir = make_phase7_inputs(root)
            master_dir, _ = build_master_dataset(
                normalized_dir,
                reconciliation_dir=reconciliation_dir,
                output_root=root / "master",
                dataset_version="master-test",
            )

            output_dir, report = run_point_in_time_acceptance(
                master_dir,
                output_root=root / "acceptance",
                acceptance_id="acceptance-test",
                replay_cutoff="2026-08-25T15:45:00+07:00",
            )

            self.assertEqual(report["status"], "PASS_WITH_WARNINGS")
            self.assertEqual(report["summary"]["master_rows"], 3)
            self.assertEqual(report["summary"]["available_at_cutoff_rows"], 2)
            self.assertEqual(report["summary"]["same_day_rows_excluded"], 1)
            self.assertTrue(all(report["checks"].values()))

            replay = json.loads((output_dir / "cutoff_replay.json").read_text())
            self.assertEqual(
                replay["symbols"]["KBANK"]["latest_available_trade_date"],
                "2026-08-24",
            )
            self.assertEqual(
                replay["symbols"]["ADVANC"]["latest_available_trade_date"],
                "2026-08-24",
            )
            self.assertEqual(replay["symbols"]["ADVANC"]["same_day_rows_excluded"], 1)

            matrix = json.loads(
                (output_dir / "fields_at_cutoff_matrix.json").read_text()
            )
            self.assertEqual(matrix["adjusted_close"]["status"], "NOT_APPROVED")
            self.assertEqual(matrix["close"]["available_when"], "next_prediction_day")
            self.assertTrue((output_dir / "leakage_risk_checklist.json").is_file())


if __name__ == "__main__":
    unittest.main()
