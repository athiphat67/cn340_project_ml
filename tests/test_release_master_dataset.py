import json
import tempfile
import unittest
from pathlib import Path

from src.data_ingestion.master.build_master_dataset import build_master_dataset
from src.data_ingestion.master.point_in_time_acceptance import run_point_in_time_acceptance
from src.data_ingestion.master.release_master_dataset import create_reproducibility_release
from tests.test_build_master_dataset import make_phase7_inputs


class ReleaseMasterDatasetTests(unittest.TestCase):
    def test_release_rebuilds_identical_master_and_records_reproduction_evidence(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            normalized_dir, reconciliation_dir = make_phase7_inputs(root)
            master_dir, _ = build_master_dataset(
                normalized_dir,
                reconciliation_dir=reconciliation_dir,
                output_root=root / "master",
                dataset_version="master-test",
            )
            acceptance_dir, _ = run_point_in_time_acceptance(
                master_dir,
                output_root=root / "acceptance",
                acceptance_id="acceptance-test",
                replay_cutoff="2026-08-25T15:45:00+07:00",
            )
            config_path = root / "default.yaml"
            config_path.write_text("data:\n  interval: 1d\n", encoding="utf-8")

            output_dir, manifest = create_reproducibility_release(
                normalized_dir,
                reconciliation_dir=reconciliation_dir,
                canonical_master_dir=master_dir,
                acceptance_dir=acceptance_dir,
                config_paths=[config_path],
                output_root=root / "release",
                release_id="release-test",
                code_version="test-code-version",
            )

            self.assertEqual(manifest["status"], "PASS_WITH_WARNINGS")
            self.assertEqual(manifest["code_version"], "test-code-version")
            self.assertFalse(manifest["release_approved"])
            reproducibility = json.loads(
                (output_dir / "reproducibility_report.json").read_text()
            )
            self.assertEqual(reproducibility["status"], "PASS")
            self.assertTrue(reproducibility["checks"]["parquet_sha256_matches"])
            self.assertTrue(reproducibility["checks"]["schema_matches"])
            self.assertTrue(reproducibility["checks"]["row_count_matches"])
            self.assertEqual(reproducibility["canonical_rows"], 3)
            smoke = json.loads((output_dir / "load_smoke_test.json").read_text())
            self.assertEqual(smoke["status"], "PASS")
            self.assertTrue((output_dir / "checksums.json").is_file())
            self.assertTrue((output_dir / "reproduction_instructions.json").is_file())
            self.assertTrue((output_dir / "release_changelog.json").is_file())


if __name__ == "__main__":
    unittest.main()
