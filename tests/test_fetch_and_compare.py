import tempfile
import unittest
import urllib.parse
from pathlib import Path

from src.data_ingestion.fetch_and_compare import (
    audit_rows,
    compare_daily,
    google_quote,
    write_new,
    yahoo_rows,
    yahoo_url,
)


class FetchAndCompareTests(unittest.TestCase):
    def test_daily_yahoo_url_keeps_daily_granularity_request(self):
        parsed = urllib.parse.urlparse(yahoo_url("KBANK.BK", "1d", 123456))
        query = urllib.parse.parse_qs(parsed.query)
        self.assertEqual(query["interval"], ["1d"])
        self.assertEqual(query["period1"], ["0"])
        self.assertEqual(query["period2"], ["123456"])
        self.assertNotIn("range", query)

    def test_yahoo_rows_and_audit_detect_quality_problems(self):
        payload = {
            "chart": {
                "error": None,
                "result": [
                    {
                        "timestamp": [1704067200, 1704067200, 1704153600],
                        "indicators": {
                            "quote": [
                                {
                                    "open": [10.0, 10.0, 10.0],
                                    "high": [11.0, 11.0, 11.0],
                                    "low": [9.0, 9.0, 9.0],
                                    "close": [10.5, 12.0, 12.0],
                                    "volume": [100, None, 0],
                                }
                            ]
                        },
                    }
                ],
            }
        }
        rows = yahoo_rows(payload)
        audit = audit_rows(rows)
        self.assertEqual(audit["rows"], 3)
        self.assertEqual(audit["complete_rows"], 2)
        self.assertEqual(audit["duplicate_timestamps"], 1)
        self.assertEqual(audit["zero_volume_rows"], 1)
        self.assertEqual(len(audit["ohlc_invariant_failures"]), 1)

    def test_compare_daily_reports_close_difference(self):
        yahoo = [
            {"trade_date": "2026-08-24", "close": 254.0},
            {"trade_date": "2026-08-25", "close": 253.0},
        ]
        set_data = [
            {"trade_date": "2026-08-24", "close": 254.0},
            {"trade_date": "2026-08-25", "close": 252.5},
        ]
        result = compare_daily(yahoo, set_data)
        self.assertEqual(result["overlap_rows"], 2)
        self.assertEqual(result["different_close_rows"], 1)
        self.assertEqual(result["max_absolute_close_difference"], 0.5)

    def test_google_quote_parses_visible_thb_value(self):
        payload = b'<div class="N6SYTe"><span><span>THB&nbsp;253.00</span></span></div>'
        self.assertEqual(google_quote(payload), 253.0)

    def test_raw_artifact_cannot_be_overwritten(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "raw.json"
            write_new(path, b"first")
            with self.assertRaises(FileExistsError):
                write_new(path, b"second")


if __name__ == "__main__":
    unittest.main()
