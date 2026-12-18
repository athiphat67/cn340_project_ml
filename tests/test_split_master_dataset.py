import datetime as dt
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as parquet

from src.data_ingestion.master.split_master_dataset import split_master_dataset


def make_source(root: Path) -> tuple[Path, Path]:
    master_dir = root / "master-prices-v1"
    master_dir.mkdir()
    rows = []
    dates = (
        dt.date(2023, 8, 25),
        dt.date(2023, 8, 26),
        dt.date(2025, 2, 25),
        dt.date(2025, 2, 26),
        dt.date(2026, 8, 25),
    )
    for symbol in ("ADVANC", "KBANK"):
        for index, trade_date in enumerate(dates):
            rows.append(
                {
                    "trade_date": trade_date,
                    "symbol": symbol,
                    "interval": "1d",
                    "close": float(index + 1),
                }
            )
    table = pa.Table.from_pylist(rows)
    parquet_path = master_dir / "master_prices_v1.parquet"
    parquet.write_table(table, parquet_path, compression="zstd")
    manifest = {
        "status": "PASS",
        "dataset_version": "master-prices-v1",
        "output_sha256": hashlib.sha256(parquet_path.read_bytes()).hexdigest(),
    }
    (master_dir / "master_prices_v1.manifest.json").write_text(
        json.dumps(manifest), encoding="utf-8"
    )
    config = root / "default.yaml"
    config.write_text(
        """data:\n  evaluation_splits:\n    train:\n      start_date: '2023-08-25'\n      end_date_exclusive: '2023-08-26'\n    valid:\n      start_date: '2023-08-26'\n      end_date_exclusive: '2025-02-26'\n    test:\n      start_date: '2025-02-26'\n      end_date_exclusive: '2026-09-26'\n    blind_test:\n      start_date: '2026-09-26'\n""",
        encoding="utf-8",
    )
    return master_dir, config


class SplitMasterDatasetTests(unittest.TestCase):
    def test_creates_chronological_split_files_and_balanced_manifest(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            master_dir, config_path = make_source(root)
            output_dir, manifest = split_master_dataset(
                master_dir,
                config_path=config_path,
                output_root=root / "splits",
                dataset_version="master-prices-v1-splits",
                code_version="test-code",
            )

            self.assertEqual(manifest["rows_by_split"]["train"], {"KBANK": 1, "ADVANC": 1})
            self.assertEqual(manifest["rows_by_split"]["valid"], {"KBANK": 2, "ADVANC": 2})
            self.assertEqual(manifest["rows_by_split"]["test"], {"KBANK": 2, "ADVANC": 2})
            self.assertEqual(manifest["reserved_rows"], 0)
            for split in ("train", "valid", "test"):
                table = parquet.read_table(output_dir / f"{split}.parquet")
                self.assertEqual(table.schema, parquet.read_table(master_dir / "master_prices_v1.parquet").schema)
            quality = json.loads((output_dir / "split_quality.json").read_text())
            self.assertEqual(quality["status"], "PASS")
            self.assertTrue(all(quality["checks"].values()))
            self.assertTrue((output_dir / "split_checksums.json").is_file())

    def test_rejects_a_master_with_forbidden_split_column(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            master_dir, config_path = make_source(root)
            source_path = master_dir / "master_prices_v1.parquet"
            table = parquet.read_table(source_path)
            table = table.append_column("split", pa.array(["train"] * table.num_rows))
            parquet.write_table(table, source_path, compression="zstd")
            manifest = json.loads((master_dir / "master_prices_v1.manifest.json").read_text())
            manifest["output_sha256"] = hashlib.sha256(source_path.read_bytes()).hexdigest()
            (master_dir / "master_prices_v1.manifest.json").write_text(json.dumps(manifest))

            with self.assertRaisesRegex(ValueError, "Cannot split"):
                split_master_dataset(
                    master_dir,
                    config_path=config_path,
                    output_root=root / "splits",
                    dataset_version="master-prices-v1-splits",
                    code_version="test-code",
                )


if __name__ == "__main__":
    unittest.main()
