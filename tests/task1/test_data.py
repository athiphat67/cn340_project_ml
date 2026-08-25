import tempfile
import unittest
from pathlib import Path

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as parquet

from src.task1.data import load_master_dataset, sha256_file, validate_master_frame


def make_master_frame() -> pd.DataFrame:
    rows = []
    for symbol in ("KBANK", "ADVANC"):
        for index, trade_date in enumerate(("2020-01-02", "2020-01-03")):
            close = 100.0 + index * 0.5
            rows.append(
                {
                    "timestamp": f"{trade_date}T16:30:00+07:00",
                    "trade_date": trade_date,
                    "symbol": symbol,
                    "source": "yahoo_chart",
                    "source_symbol": f"{symbol}.BK",
                    "market": "SET",
                    "currency": "THB",
                    "interval": "1d",
                    "open": close,
                    "high": close + 1.0,
                    "low": close - 1.0,
                    "close": close,
                    "volume": 1000 + index,
                    "is_complete": True,
                    "retrieved_at": "2026-08-25T00:00:00Z",
                    "raw_record_id": f"{symbol}-{trade_date}",
                }
            )
    return pd.DataFrame(rows)


class MasterDataTests(unittest.TestCase):
    def test_validates_and_normalizes_the_approved_contract(self):
        result = validate_master_frame(make_master_frame())

        self.assertEqual(len(result), 4)
        self.assertTrue(pd.api.types.is_datetime64_any_dtype(result["trade_date"]))
        self.assertTrue(pd.api.types.is_datetime64_any_dtype(result["timestamp"]))
        self.assertEqual(result.iloc[0]["symbol"], "ADVANC")

    def test_rejects_duplicate_keys(self):
        source = make_master_frame()
        source = pd.concat([source, source.iloc[[0]]], ignore_index=True)
        with self.assertRaisesRegex(ValueError, "duplicate"):
            validate_master_frame(source)

    def test_rejects_non_boolean_or_incomplete_bars(self):
        source = make_master_frame()
        source["is_complete"] = source["is_complete"].astype(object)
        source.loc[0, "is_complete"] = "true"
        with self.assertRaisesRegex(ValueError, "boolean"):
            validate_master_frame(source)

        source = make_master_frame()
        source.loc[0, "is_complete"] = False
        with self.assertRaisesRegex(ValueError, "Incomplete"):
            validate_master_frame(source)

    def test_reads_parquet_by_signature_even_when_suffix_is_wrong(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "misnamed-attachment.json"
            parquet.write_table(pa.Table.from_pandas(make_master_frame()), path)
            checksum = sha256_file(path)

            result, summary = load_master_dataset(path, expected_sha256=checksum)

            self.assertEqual(len(result), 4)
            self.assertEqual(summary.sha256, checksum)
            self.assertEqual(summary.symbols, {"ADVANC": 2, "KBANK": 2})

    def test_rejects_non_parquet_input_before_reading(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "fake.parquet"
            path.write_text("not parquet", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "not a Parquet"):
                load_master_dataset(path)


if __name__ == "__main__":
    unittest.main()
