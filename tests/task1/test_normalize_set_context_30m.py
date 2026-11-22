import json
import tempfile
import unittest
import zipfile
from pathlib import Path

import pyarrow.parquet as parquet

from src.task1.normalize_set_context_30m import normalize_set_context


def _csv(base: float) -> str:
    return "\n".join(
        [
            "time,open,high,low,close",
            f"2026-08-28T09:30:00+07:00,{base},{base + 1},{base - 1},{base + .5}",
            f"2026-08-28T10:00:00+07:00,{base + .5},{base + 1.5},{base},{base + 1}",
        ]
    )


class SetContextNormalizationTests(unittest.TestCase):
    def test_normalizes_all_required_direct_context_members(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source, output = root / "source.zip", root / "release"
            with zipfile.ZipFile(source, "w") as archive:
                archive.writestr("SET_DATA_EXPORT/INDEX/SET_DLY_SET, 30_a.csv", _csv(100))
                archive.writestr("SET_DATA_EXPORT/INDEX/SET_DLY_SET50, 30_a.csv", _csv(90))
                archive.writestr("SET_DATA_EXPORT/SECTOR/SET_DLY_BANK, 30_a.csv", _csv(500))
                archive.writestr("SET_DATA_EXPORT/SECTOR/SET_DLY_ICT, 30_a.csv", _csv(300))

            normalize_set_context(source, output)

            frame = parquet.read_table(
                output / "market_context_30m_set_export.parquet"
            ).to_pandas()
            self.assertEqual(len(frame), 8)
            self.assertEqual(set(frame["context_symbol"]), {"SET", "SET50", "BANK", "ICT"})
            self.assertTrue(frame["raw_record_id"].is_unique)
            quality = json.loads((output / "quality.json").read_text(encoding="utf-8"))
            self.assertEqual(quality["release_status"], "PROVISIONAL_ONLY")
            self.assertEqual(quality["checks"]["duplicate_keys"], 0)


if __name__ == "__main__":
    unittest.main()
