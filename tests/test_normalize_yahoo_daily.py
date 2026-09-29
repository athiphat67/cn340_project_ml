import json
import tempfile
import unittest
from pathlib import Path

import pyarrow.parquet as parquet

from src.data_ingestion.daily.normalize_yahoo_daily import normalize_run
from src.data_ingestion.daily.validate_yahoo_daily import validate_run
from tests.test_validate_yahoo_daily import write_phase3_run


class NormalizeYahooDailyTests(unittest.TestCase):
    def test_normalization_excludes_quarantine_and_preserves_canonical_lineage(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            phase3_manifest = write_phase3_run(root)
            validation_dir, _ = validate_run(
                phase3_manifest,
                output_root=root / "validation",
                validation_id="validation-test",
            )

            output_dir, manifest = normalize_run(
                phase3_manifest,
                validation_dir=validation_dir,
                output_root=root / "processed",
                normalization_id="normalization-test",
            )

            self.assertEqual(manifest["status"], "PASS_WITH_WARNINGS")
            self.assertEqual(manifest["summary"]["input_rows"], 4)
            self.assertEqual(manifest["summary"]["output_rows"], 3)
            self.assertEqual(manifest["summary"]["excluded_quarantine_rows"], 1)

            table = parquet.read_table(output_dir / "KBANK.parquet")
            self.assertEqual(table.num_rows, 1)
            self.assertEqual(table.column_names[0:5], [
                "timestamp",
                "trade_date",
                "symbol",
                "source",
                "source_symbol",
            ])
            self.assertIn("raw_record_id", table.column_names)
            self.assertIn("is_complete", table.column_names)
            self.assertEqual(table.schema.field("adjusted_close").type.scale, 15)
            self.assertNotIn("target", table.column_names)
            self.assertNotIn("feature", table.column_names)

            cleaning = json.loads((output_dir / "cleaning_report.json").read_text())
            self.assertEqual(cleaning["excluded_rows"], 1)
            self.assertEqual(cleaning["imputation"], "none")
            post_validation = json.loads(
                (output_dir / "post_validation_report.json").read_text()
            )
            self.assertEqual(post_validation["status"], "PASS")
            self.assertTrue((output_dir / "lineage.jsonl").is_file())


if __name__ == "__main__":
    unittest.main()
