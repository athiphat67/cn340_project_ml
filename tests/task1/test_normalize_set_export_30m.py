import csv
import json
import tempfile
import unittest
import zipfile
from pathlib import Path

import pyarrow.parquet as parquet

from src.task1.data import sha256_file
from src.task1.intraday import load_intraday_dataset
from src.task1.normalize_set_export_30m import normalize_set_export


def _member_csv(open_price: float) -> str:
    return "\n".join(
        [
            "time,open,high,low,close,Volume",
            f"2026-08-28T09:30:00+07:00,{open_price},{open_price + 1},{open_price - 1},{open_price + 0.5},100",
            f"2026-08-28T10:00:00+07:00,{open_price + 0.5},{open_price + 1.5},{open_price},{open_price + 1},200",
        ]
    )


def _write_fixture(path: Path) -> None:
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(
            "SET_DATA_EXPORT/STOCK/BANK/SET_DLY_KBANK, 30_fixture.csv",
            _member_csv(185),
        )
        archive.writestr(
            "SET_DATA_EXPORT/STOCK/ICT/SET_DLY_ADVANC, 30_fixture.csv",
            _member_csv(170),
        )


class SetExportNormalizationTests(unittest.TestCase):
    def test_normalizes_direct_30m_members_and_writes_audit_artifacts(self):
        with tempfile.TemporaryDirectory() as directory:
            tmp_path = Path(directory)
            source = tmp_path / "SET_DATA_EXPORT.zip"
            output = tmp_path / "release"
            _write_fixture(source)

            normalize_set_export(source, output)

            frame = parquet.read_table(
                output / "master_30m_set_export.parquet"
            ).to_pandas()
            self.assertEqual(len(frame), 4)
            self.assertEqual(set(frame["symbol"]), {"ADVANC", "KBANK"})
            self.assertEqual(set(frame["interval"]), {"30m"})
            self.assertTrue(frame["is_complete"].all())
            self.assertTrue(frame["raw_record_id"].is_unique)
            self.assertEqual(
                sha256_file(output / "master_30m_set_export.parquet"),
                json.loads(
                    (output / "checksums.json").read_text(encoding="utf-8")
                )["outputs"]["master_30m_set_export.parquet"],
            )
            quality = json.loads(
                (output / "quality.json").read_text(encoding="utf-8")
            )
            self.assertEqual(quality["status"], "PASS_WITH_WARNINGS")
            self.assertFalse(quality["checks"]["source_declared_timestamp_semantics"])
            with (output / "cutoff_audit.csv").open(
                encoding="utf-8", newline=""
            ) as handle:
                self.assertEqual(len(list(csv.DictReader(handle))), 2)

            loaded, summary = load_intraday_dataset(
                output / "master_30m_set_export.parquet", timezone="Asia/Bangkok"
            )
            self.assertEqual(len(loaded), 4)
            self.assertEqual(summary.interval, "30m")


    def test_requires_exactly_one_direct_member_per_task1_symbol(self):
        with tempfile.TemporaryDirectory() as directory:
            tmp_path = Path(directory)
            source = tmp_path / "SET_DATA_EXPORT.zip"
            output = tmp_path / "release"
            with zipfile.ZipFile(source, "w") as archive:
                archive.writestr(
                    "SET_DATA_EXPORT/STOCK/BANK/SET_DLY_KBANK, 30_a.csv",
                    _member_csv(185),
                )
            with self.assertRaisesRegex(ValueError, "ADVANC"):
                normalize_set_export(source, output)
