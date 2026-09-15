from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
import unittest
from zoneinfo import ZoneInfo

from deployment_test.src.candles import build_closed_candles
from deployment_test.src.quality import normalize_values


class CandleTests(unittest.TestCase):
    def test_only_complete_ten_minute_candle_is_returned(self) -> None:
        fixture = Path(__file__).resolve().parents[1] / "fixtures" / "minute_ohlcv_ok.json"
        rows, errors = normalize_values(json.loads(fixture.read_text()), "Asia/Bangkok")
        self.assertFalse(errors)
        retrieved_at = datetime(2026, 9, 1, 10, 10, tzinfo=ZoneInfo("Asia/Bangkok"))
        candles = build_closed_candles(rows, candle_minutes=10, retrieved_at=retrieved_at)
        self.assertEqual(len(candles), 1)
        self.assertEqual(candles[0]["open"], 296.0)
        self.assertEqual(candles[0]["close"], 301.0)

    def test_partial_candle_is_excluded(self) -> None:
        fixture = Path(__file__).resolve().parents[1] / "fixtures" / "minute_ohlcv_ok.json"
        rows, _ = normalize_values(json.loads(fixture.read_text()), "Asia/Bangkok")
        retrieved_at = datetime(2026, 9, 1, 10, 9, tzinfo=ZoneInfo("Asia/Bangkok"))
        self.assertEqual(build_closed_candles(rows, candle_minutes=10, retrieved_at=retrieved_at), [])


if __name__ == "__main__":
    unittest.main()
