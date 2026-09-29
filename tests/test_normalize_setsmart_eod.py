import json
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

import pyarrow.parquet as parquet

from src.data_ingestion.daily.normalize_setsmart_eod import normalize_run
from src.data_ingestion.daily.normalize_yahoo_daily import parquet_schema
from src.data_ingestion.daily.validate_setsmart_eod import validate_run
from tests.test_validate_setsmart_eod import record, write_setsmart_run


class NormalizeSetsmartEodTests(unittest.TestCase):
    def normalize(self, root: Path, payloads=None):
        manifest_path = write_setsmart_run(root, payloads=payloads)
        validation_dir, _ = validate_run(
            manifest_path,
            output_root=root / "validation",
            validation_id="validation-test",
        )
        return normalize_run(
            manifest_path,
            validation_dir=validation_dir,
            output_root=root / "processed",
            normalization_id="normalization-test",
        )

    def test_canonical_table_matches_the_v1_schema_exactly(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            output_dir, manifest = self.normalize(root)

            self.assertEqual(manifest["status"], "PASS")
            self.assertEqual(manifest["summary"]["output_rows"], 4)
            table = parquet.read_table(output_dir / "KBANK.parquet")
            # Downstream tasks must not need a single code change, so the canonical
            # schema has to stay byte-for-byte the one V1 published.
            self.assertEqual(table.schema, parquet_schema())

    def test_daily_marker_is_ten_in_bangkok_and_rows_are_complete(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            output_dir, _ = self.normalize(root)

            rows = parquet.read_table(output_dir / "KBANK.parquet").to_pylist()
            self.assertEqual(
                {row["timestamp"].strftime("%H:%M") for row in rows}, {"10:00"}
            )
            self.assertTrue(all(row["is_complete"] for row in rows))
            self.assertEqual(
                {row["timestamp"].utcoffset().total_seconds() for row in rows},
                {7 * 3600},
            )

    def test_adjusted_close_comes_from_the_adjusted_flag_payload(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            output_dir, _ = self.normalize(root)

            rows = parquet.read_table(output_dir / "KBANK.parquet").to_pylist()
            self.assertTrue(all(row["adjusted_close"] is not None for row in rows))
            # Raw equals adjusted while no capital change touches the window.
            self.assertTrue(all(row["adjusted_close"] == row["close"] for row in rows))

    def test_null_trade_report_normalizes_to_zero_not_null(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            output_dir, _ = self.normalize(root)

            statistics = parquet.read_table(
                output_dir / "KBANK_statistics.parquet"
            ).to_pylist()
            # trVolume null means "no big lot traded", a known fact rather than a gap.
            self.assertTrue(all(row["tr_volume"] == Decimal(0) for row in statistics))
            self.assertTrue(all(row["tr_value"] == Decimal(0) for row in statistics))

    def test_statistics_table_joins_the_canonical_table_one_to_one(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            output_dir, _ = self.normalize(root)

            canonical = parquet.read_table(output_dir / "ADVANC.parquet").to_pylist()
            statistics = parquet.read_table(
                output_dir / "ADVANC_statistics.parquet"
            ).to_pylist()
            self.assertEqual(
                [(row["symbol"], row["trade_date"]) for row in canonical],
                [(row["symbol"], row["trade_date"]) for row in statistics],
            )

    def test_provider_decimal_tail_survives_without_rescaling(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            payloads = {
                symbol: {
                    flag: [
                        {
                            **record("2026-08-24", symbol=symbol, flag=flag),
                            # SETSMART widens a float32 to float64, so the value
                            # carries eighteen decimal places that must not be lost.
                            "volumeTurnover": 0.029999999329447746,
                        }
                    ]
                    for flag in ("N", "Y")
                }
                for symbol in ("KBANK", "ADVANC")
            }
            output_dir, _ = self.normalize(root, payloads=payloads)

            statistics = parquet.read_table(
                output_dir / "KBANK_statistics.parquet"
            ).to_pylist()
            self.assertEqual(
                statistics[0]["volume_turnover"], Decimal("0.029999999329447746")
            )

    def test_quarantined_rows_never_reach_the_normalized_release(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            payloads = {
                symbol: {
                    flag: [
                        record("2026-08-24", symbol=symbol, flag=flag),
                        record(
                            "2026-08-25",
                            symbol=symbol,
                            flag=flag,
                            low=120.0,
                            close=114.0,
                            high=121.0,
                            open_price=120.5,
                        ),
                    ]
                    for flag in ("N", "Y")
                }
                for symbol in ("KBANK", "ADVANC")
            }
            output_dir, manifest = self.normalize(root, payloads=payloads)

            self.assertEqual(manifest["summary"]["excluded_quarantine_rows"], 2)
            rows = parquet.read_table(output_dir / "KBANK.parquet").to_pylist()
            self.assertEqual([row["trade_date"].isoformat() for row in rows], ["2026-08-24"])
            cleaning = json.loads((output_dir / "cleaning_report.json").read_text())
            self.assertEqual(cleaning["imputation"], "none")
            self.assertEqual(cleaning["forward_fill"], "none")


if __name__ == "__main__":
    unittest.main()
