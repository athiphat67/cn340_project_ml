from __future__ import annotations

from datetime import UTC, datetime
import csv
from pathlib import Path
import tempfile
import unittest

from deployment_test.src.storage import (
    LOG_FIELDS,
    append_log,
    load_last_good,
    save_last_good,
    thai_iso,
)


class StorageTests(unittest.TestCase):
    def test_log_and_last_good_cache_are_written_locally(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            append_log(root / "fetch_log.csv", {"symbol": "ADVANC", "status": "OK"})
            fields = (root / "fetch_log.csv").read_text().splitlines()[0].split(",")
            self.assertEqual(tuple(fields), LOG_FIELDS)
            save_last_good(root / "cache", "ADVANC", {"latest_complete_bar_end": "2026-09-01T10:10:00+07:00"})
            cached = load_last_good(root / "cache", "ADVANC")
            self.assertEqual(cached["latest_complete_bar_end"], "2026-09-01T10:10:00+07:00")

    def test_datetime_in_observation_is_stored_as_iso8601(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            save_last_good(
                root / "cache",
                "ADVANC",
                {"latest_observation": {"timestamp": datetime(2026, 9, 2, tzinfo=UTC)}},
            )
            cached = load_last_good(root / "cache", "ADVANC")
            self.assertEqual(cached["latest_observation"]["timestamp"], "2026-09-02T00:00:00+00:00")

    def test_thai_timestamp_has_explicit_positive_seven_offset(self) -> None:
        moment = datetime(2026, 9, 2, 3, 0, tzinfo=UTC)
        self.assertEqual(thai_iso(moment), "2026-09-02T10:00:00+07:00")

    def test_existing_log_is_migrated_when_new_columns_are_added(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "fetch_log.csv"
            path.write_text("request_time,status\nold,OK\n", encoding="utf-8")
            append_log(path, {"request_time": "new", "status": "OK"})
            with path.open(newline="", encoding="utf-8") as handle:
                rows = list(csv.DictReader(handle))
            self.assertEqual(tuple(rows[0]), LOG_FIELDS)
            self.assertEqual(rows[0]["request_time"], "old")
            self.assertEqual(rows[1]["request_time_th"], "")


if __name__ == "__main__":
    unittest.main()
