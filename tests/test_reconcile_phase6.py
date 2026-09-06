import json
import tempfile
import unittest
from pathlib import Path

from src.data_ingestion.normalize_yahoo_daily import normalize_run
from src.data_ingestion.reconcile_phase6 import reconcile_run
from src.data_ingestion.validate_yahoo_daily import validate_run
from tests.test_validate_yahoo_daily import write_phase3_run


class ReconcilePhase6Tests(unittest.TestCase):
    def test_reconciliation_records_zero_volume_and_quarantine_without_mutating_data(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            phase3_manifest = write_phase3_run(root)
            validation_dir, _ = validate_run(
                phase3_manifest,
                output_root=root / "validation",
                validation_id="validation-test",
            )
            normalized_dir, _ = normalize_run(
                phase3_manifest,
                validation_dir=validation_dir,
                output_root=root / "processed",
                normalization_id="normalization-test",
            )

            comparison_dir = root / "comparison" / "set"
            comparison_dir.mkdir(parents=True)
            (comparison_dir / "KBANK_1d.json").write_text(
                json.dumps([{"date": "2026-08-25T00:00:00+07:00", "close": 144.5}]),
                encoding="utf-8",
            )
            (comparison_dir / "ADVANC_1d.json").write_text("[]", encoding="utf-8")

            output_dir, report = reconcile_run(
                normalized_dir,
                phase3_manifest_path=phase3_manifest,
                validation_dir=validation_dir,
                comparison_dir=comparison_dir.parent,
                output_root=root / "reconciliation",
                reconciliation_id="reconciliation-test",
            )

            self.assertEqual(report["status"], "PASS_WITH_WARNINGS")
            self.assertEqual(report["summary"]["quarantined_ohlc_rows"], 1)
            self.assertEqual(report["summary"]["zero_volume_rows"], 1)
            source = json.loads((output_dir / "source_reconciliation.json").read_text())
            self.assertEqual(source["symbols"]["KBANK"]["different_close_rows"], 0)
            ledger = (output_dir / "anomaly_resolution.jsonl").read_text().splitlines()
            self.assertEqual(len(ledger), 2)
            self.assertTrue((output_dir / "corporate_action_ledger.json").is_file())


if __name__ == "__main__":
    unittest.main()
