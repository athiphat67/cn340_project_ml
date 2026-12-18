import hashlib
import json
import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path

from src.data_ingestion.daily.monitor_refresh import monitor_refresh
from tests.test_validate_yahoo_daily import write_phase3_run


class MonitorRefreshTests(unittest.TestCase):
    def test_detects_revision_without_mutating_raw_and_records_change_control(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            run_manifest_path = write_phase3_run(root / "current")
            run_manifest = json.loads(run_manifest_path.read_text())
            original_raw = {
                item["symbol"]: Path(item["raw_file"]).read_bytes()
                for item in run_manifest["symbols"]
            }

            prior_dir = root / "prior"
            prior_dir.mkdir()
            for item in run_manifest["symbols"]:
                payload = json.loads(Path(item["raw_file"]).read_text())
                if item["symbol"] == "KBANK":
                    payload["chart"]["result"][0]["indicators"]["quote"][0][
                        "close"
                    ][0] = 140.0
                (prior_dir / f'{item["symbol"]}_1d.json').write_text(
                    json.dumps(payload), encoding="utf-8"
                )

            release_dir = root / "release"
            release_dir.mkdir()
            (release_dir / "release_manifest.json").write_text(
                json.dumps(
                    {
                        "status": "PASS_WITH_WARNINGS",
                        "release_id": "release-test",
                        "dataset_version": "master-test",
                        "release_approved": False,
                    }
                ),
                encoding="utf-8",
            )
            (release_dir / "reproducibility_report.json").write_text(
                json.dumps(
                    {
                        "status": "PASS",
                        "canonical_sha256": "same",
                        "rebuilt_sha256": "same",
                        "checks": {
                            "parquet_sha256_matches": True,
                            "schema_matches": True,
                            "row_count_matches": True,
                            "symbol_counts_match": True,
                        },
                    }
                ),
                encoding="utf-8",
            )
            validation_path = root / "validation_report.json"
            validation_path.write_text(
                json.dumps(
                    {
                        "status": "PASS_WITH_WARNINGS",
                        "validation_id": "validation-test",
                        "input_run_id": "phase3-test",
                    }
                ),
                encoding="utf-8",
            )
            reconciliation_path = root / "reconciliation_report.json"
            reconciliation_path.write_text(
                json.dumps(
                    {
                        "status": "PASS_WITH_WARNINGS",
                        "reconciliation_id": "reconciliation-test",
                        "final_master_release_authorized": False,
                    }
                ),
                encoding="utf-8",
            )

            output_dir, manifest = monitor_refresh(
                run_manifest_path,
                prior_snapshot_dir=prior_dir,
                release_dir=release_dir,
                validation_report_path=validation_path,
                reconciliation_report_path=reconciliation_path,
                output_root=root / "monitoring",
                monitor_id="monitor-test",
                expected_latest_trade_date=date(2026, 8, 25),
                as_of=datetime.fromisoformat("2026-08-25T20:45:00+07:00"),
            )

            self.assertEqual(manifest["status"], "PASS_WITH_WARNINGS")
            self.assertTrue(manifest["checks"]["raw_history_immutable"])
            self.assertTrue(manifest["checks"]["schema_stable"])
            self.assertTrue(manifest["checks"]["freshness_sla_met"])
            self.assertTrue(manifest["checks"]["previous_release_reproducible"])
            self.assertEqual(manifest["summary"]["overlap_rows"], 4)
            self.assertEqual(manifest["summary"]["revised_rows"], 1)
            self.assertTrue(manifest["new_dataset_version_required"])

            revisions = [
                json.loads(line)
                for line in (output_dir / "revision_backfill_log.jsonl")
                .read_text()
                .splitlines()
            ]
            self.assertEqual(len(revisions), 1)
            self.assertEqual(revisions[0]["symbol"], "KBANK")
            self.assertEqual(revisions[0]["changed_fields"], ["close"])
            approval = json.loads(
                (output_dir / "change_approval_record.json").read_text()
            )
            self.assertEqual(approval["status"], "NOT_REQUIRED")

            for item in run_manifest["symbols"]:
                raw_path = Path(item["raw_file"])
                self.assertEqual(raw_path.read_bytes(), original_raw[item["symbol"]])
                self.assertEqual(
                    hashlib.sha256(raw_path.read_bytes()).hexdigest(),
                    item["raw_sha256"],
                )


if __name__ == "__main__":
    unittest.main()
