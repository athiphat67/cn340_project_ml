from __future__ import annotations

import json
from pathlib import Path
import unittest

from deployment_test.src.quality import inspect_rows, normalize_values


FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
SESSIONS = [{"start": "10:00", "end": "12:30"}, {"start": "14:00", "end": "16:30"}]


class QualityTests(unittest.TestCase):
    def test_normalize_sorts_descending_provider_rows(self) -> None:
        payload = json.loads((FIXTURES / "minute_ohlcv_ok.json").read_text())
        rows, errors = normalize_values(payload, "Asia/Bangkok")
        self.assertFalse(errors)
        self.assertEqual(rows[0]["timestamp"].minute, 0)
        self.assertEqual(rows[-1]["timestamp"].minute, 9)

    def test_detects_missing_duplicate_and_invalid_ohlcv(self) -> None:
        payload = json.loads((FIXTURES / "partial_or_invalid_rows.json").read_text())
        rows, errors = normalize_values(payload, "Asia/Bangkok")
        inspection = inspect_rows(rows, interval_minutes=1, sessions=SESSIONS)
        self.assertTrue(errors)
        self.assertEqual(inspection["duplicate_count"], 1)
        self.assertEqual(inspection["missing_count"], 1)
        self.assertEqual(inspection["invalid_ohlcv_count"], 1)
        self.assertEqual(inspection["out_of_session_count"], 0)

    def test_normalizes_quote_snapshot_using_last_and_cumulative_volume(self) -> None:
        payload = {
            "data": [
                {
                    "datetime": "2026-09-01T10:09:41.987+07:00",
                    "open": 130.0,
                    "high": 131.0,
                    "low": 129.5,
                    "last": 130.5,
                    "totalVolume": 220,
                }
            ]
        }
        rows, errors = normalize_values(payload, "Asia/Bangkok")
        self.assertFalse(errors)
        self.assertEqual(rows[0]["close"], 130.5)
        self.assertEqual(rows[0]["volume"], 220.0)
        self.assertEqual(rows[0]["daily_high"], 131.0)
        self.assertTrue(rows[0]["is_snapshot"])


if __name__ == "__main__":
    unittest.main()
