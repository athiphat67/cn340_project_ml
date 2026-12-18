import hashlib
import json
import tempfile
import unittest
from pathlib import Path

import pyarrow.parquet as parquet

from src.data_ingestion.master.build_master_dataset import build_master_dataset
from src.data_ingestion.master.finalize_master_dataset import finalize_master_dataset
from src.data_ingestion.master.point_in_time_acceptance import run_point_in_time_acceptance
from src.data_ingestion.master.release_master_dataset import create_reproducibility_release
from tests.test_build_master_dataset import make_phase7_inputs


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def make_finalization_inputs(root: Path) -> tuple[Path, Path, Path, list[Path]]:
    normalized_dir, reconciliation_dir = make_phase7_inputs(root)
    master_dir, _ = build_master_dataset(
        normalized_dir,
        reconciliation_dir=reconciliation_dir,
        output_root=root / "master",
        dataset_version="master-prices-v1-draft-test",
    )
    acceptance_dir, _ = run_point_in_time_acceptance(
        master_dir,
        output_root=root / "acceptance",
        acceptance_id="acceptance-test",
        replay_cutoff="2026-08-25T15:45:00+07:00",
    )
    config_path = root / "default.yaml"
    config_path.write_text("data:\n  interval: 1d\n", encoding="utf-8")
    release_dir, _ = create_reproducibility_release(
        normalized_dir,
        reconciliation_dir=reconciliation_dir,
        canonical_master_dir=master_dir,
        acceptance_dir=acceptance_dir,
        config_paths=[config_path],
        output_root=root / "release",
        release_id="release-test",
        code_version="test-code-version",
    )
    return master_dir, acceptance_dir, release_dir, [config_path]


class FinalizeMasterDatasetTests(unittest.TestCase):
    def test_finalizes_raw_price_release_and_writes_complete_handoff(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            master_dir, acceptance_dir, release_dir, config_paths = (
                make_finalization_inputs(root)
            )

            output_dir, manifest = finalize_master_dataset(
                master_dir,
                acceptance_dir=acceptance_dir,
                release_evidence_dir=release_dir,
                config_paths=config_paths,
                output_root=root / "final",
                dataset_version="master-prices-v1",
                approved_by="big",
                approved_at="2026-08-25",
                code_version="test-code-version+final",
            )

            self.assertEqual(manifest["status"], "PASS")
            self.assertTrue(manifest["release_approved"])
            self.assertTrue(manifest["final_release_authorized"])
            self.assertEqual(manifest["summary"]["output_rows"], 3)
            table = parquet.read_table(output_dir / "master_prices_v1.parquet")
            self.assertEqual(table.num_rows, 3)
            self.assertNotIn("adjusted_close", table.column_names)
            self.assertTrue(all(value > 0 for value in table["volume"].to_pylist()))

            expected_files = {
                "FINAL_REPORT_V1.md",
                "master_prices_v1.approval.json",
                "master_prices_v1.checksums.json",
                "master_prices_v1.coverage.json",
                "master_prices_v1.exclusions.jsonl",
                "master_prices_v1.lineage.json",
                "master_prices_v1.manifest.json",
                "master_prices_v1.parquet",
                "master_prices_v1.quality.json",
                "master_prices_v1.reproduction.json",
            }
            self.assertEqual({path.name for path in output_dir.iterdir()}, expected_files)
            quality = json.loads(
                (output_dir / "master_prices_v1.quality.json").read_text()
            )
            self.assertEqual(quality["status"], "PASS")
            self.assertTrue(quality["checks"]["adjusted_close_removed"])
            self.assertIn("ข้อมูลมีช่องว่าง", (output_dir / "FINAL_REPORT_V1.md").read_text())

    def test_parquet_is_byte_identical_across_finalization_runs(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            master_dir, acceptance_dir, release_dir, config_paths = (
                make_finalization_inputs(root)
            )
            outputs = []
            for index in range(2):
                output_dir, _ = finalize_master_dataset(
                    master_dir,
                    acceptance_dir=acceptance_dir,
                    release_evidence_dir=release_dir,
                    config_paths=config_paths,
                    output_root=root / f"final-{index}",
                    dataset_version="master-prices-v1",
                    approved_by="big",
                    approved_at="2026-08-25",
                    code_version="test-code-version+final",
                )
                outputs.append(output_dir / "master_prices_v1.parquet")

            self.assertEqual(sha256(outputs[0]), sha256(outputs[1]))

    def test_rejects_failed_acceptance_evidence(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            master_dir, acceptance_dir, release_dir, config_paths = (
                make_finalization_inputs(root)
            )
            acceptance_path = acceptance_dir / "point_in_time_acceptance_report.json"
            acceptance = json.loads(acceptance_path.read_text())
            acceptance["checks"]["daily_close_not_used_before_market_close"] = False
            acceptance_path.write_text(json.dumps(acceptance), encoding="utf-8")

            with self.assertRaisesRegex(ValueError, "acceptance evidence"):
                finalize_master_dataset(
                    master_dir,
                    acceptance_dir=acceptance_dir,
                    release_evidence_dir=release_dir,
                    config_paths=config_paths,
                    output_root=root / "final",
                    dataset_version="master-prices-v1",
                    approved_by="big",
                    approved_at="2026-08-25",
                    code_version="test-code-version+final",
                )


if __name__ == "__main__":
    unittest.main()
