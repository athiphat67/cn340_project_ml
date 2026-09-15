from __future__ import annotations

import tempfile
import unittest
from datetime import date
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

from src.task3.versions5.pipeline.snapshot import (
    SnapshotSource,
    build_snapshot,
    load_development_table,
)


class SnapshotIsolationTests(unittest.TestCase):
    def test_builder_physically_separates_development_and_sealed_rows(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "source.parquet"
            pq.write_table(
                pa.table(
                    {
                        "trade_date": pa.array(
                            [date(2025, 8, 25), date(2025, 8, 26), date(2026, 9, 4)],
                            type=pa.date32(),
                        ),
                        "value": [1, 2, 3],
                    }
                ),
                source,
            )

            manifest = build_snapshot(
                [SnapshotSource(name="prices", path=source)],
                output_root=root / "snapshot",
                development_end=date(2025, 8, 25),
                sealed_start=date(2025, 8, 26),
                sealed_end=date(2026, 9, 4),
            )

            development = pq.read_table(root / "snapshot/development/prices.parquet")
            sealed = pq.read_table(root / "snapshot/sealed/prices.parquet")
            self.assertEqual(development["value"].to_pylist(), [1])
            self.assertEqual(sealed["value"].to_pylist(), [2, 3])
            self.assertEqual(manifest["sources"]["prices"]["development_rows"], 1)
            self.assertEqual(manifest["sources"]["prices"]["sealed_rows"], 2)

    def test_development_loader_rejects_sealed_paths(self):
        with tempfile.TemporaryDirectory() as tmp:
            sealed = Path(tmp) / "sealed" / "prices.parquet"
            sealed.parent.mkdir()
            pq.write_table(pa.table({"value": [1]}), sealed)

            with self.assertRaisesRegex(ValueError, "sealed"):
                load_development_table(sealed)


if __name__ == "__main__":
    unittest.main()
