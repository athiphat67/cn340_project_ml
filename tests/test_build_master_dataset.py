import hashlib
import json
import tempfile
import unittest
from pathlib import Path

import pyarrow.parquet as parquet

from src.data_ingestion.master.build_master_dataset import build_master_dataset
from src.data_ingestion.daily.normalize_yahoo_daily import normalize_run
from src.data_ingestion.daily.reconcile_phase6 import reconcile_run
from src.data_ingestion.daily.validate_yahoo_daily import validate_run
from tests.test_validate_yahoo_daily import write_phase3_run


def make_phase7_inputs(root: Path) -> tuple[Path, Path]:
    phase3_manifest = write_phase3_run(root)
    manifest = json.loads(phase3_manifest.read_text())
    kbank_manifest = next(item for item in manifest["symbols"] if item["symbol"] == "KBANK")
    raw_path = Path(kbank_manifest["raw_file"])
    payload = json.loads(raw_path.read_text())
    payload["chart"]["result"][0]["indicators"]["quote"][0]["close"][0] = 143.0
    raw_bytes = json.dumps(payload).encode("utf-8")
    raw_path.write_bytes(raw_bytes)
    kbank_manifest["raw_sha256"] = hashlib.sha256(raw_bytes).hexdigest()
    phase3_manifest.write_text(json.dumps(manifest), encoding="utf-8")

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
    comparison_set = root / "comparison" / "set"
    comparison_set.mkdir(parents=True)
    (comparison_set / "KBANK_1d.json").write_text("[]", encoding="utf-8")
    (comparison_set / "ADVANC_1d.json").write_text("[]", encoding="utf-8")
    reconciliation_dir, _ = reconcile_run(
        normalized_dir,
        phase3_manifest_path=phase3_manifest,
        validation_dir=validation_dir,
        comparison_dir=comparison_set.parent,
        output_root=root / "reconciliation",
        reconciliation_id="reconciliation-test",
    )
    return normalized_dir, reconciliation_dir


class BuildMasterDatasetTests(unittest.TestCase):
    def test_build_excludes_zero_volume_and_preserves_canonical_lineage(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            normalized_dir, reconciliation_dir = make_phase7_inputs(root)

            output_dir, manifest = build_master_dataset(
                normalized_dir,
                reconciliation_dir=reconciliation_dir,
                output_root=root / "master",
                dataset_version="master-prices-v1-draft-test",
            )

            self.assertEqual(manifest["status"], "PASS_WITH_WARNINGS")
            self.assertEqual(manifest["summary"]["input_rows"], 4)
            self.assertEqual(manifest["summary"]["output_rows"], 3)
            self.assertEqual(manifest["summary"]["excluded_zero_volume_rows"], 1)
            self.assertFalse(manifest["final_release_authorized"])

            table = parquet.read_table(output_dir / "master_prices_v1_draft.parquet")
            self.assertEqual(table.num_rows, 3)
            self.assertEqual(table["symbol"].to_pylist(), ["ADVANC", "ADVANC", "KBANK"])
            self.assertTrue(all(value > 0 for value in table["volume"].to_pylist()))
            self.assertIn("raw_record_id", table.column_names)
            self.assertNotIn("target", table.column_names)
            self.assertNotIn("feature", table.column_names)
            self.assertNotIn("split", table.column_names)

            exclusions = [
                json.loads(line)
                for line in (output_dir / "exclusions.jsonl").read_text().splitlines()
            ]
            self.assertEqual(len(exclusions), 1)
            self.assertEqual(exclusions[0]["reason_code"], "PROVIDER_ZERO_VOLUME_UNRESOLVED")
            self.assertTrue((output_dir / "master_prices_v1_draft.quality.json").is_file())
            self.assertTrue((output_dir / "master_prices_v1_draft.coverage.json").is_file())


if __name__ == "__main__":
    unittest.main()
