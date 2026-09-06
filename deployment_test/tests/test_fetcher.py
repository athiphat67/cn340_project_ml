from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
import tempfile
import unittest
from zoneinfo import ZoneInfo

from deployment_test.src.fetcher import (
    _candle_record,
    _missing_candle_symbols,
    _next_schedule,
    _observation_from_quote,
    _quality_rows,
    _recalculate_volume_deltas,
)
from deployment_test.src.quality import inspect_rows


class FetcherTests(unittest.TestCase):
    def test_next_schedule_uses_wall_clock_minute_boundary(self) -> None:
        timezone = ZoneInfo("Asia/Bangkok")
        before = datetime(2026, 9, 2, 15, 0, 1, tzinfo=timezone)
        after = datetime(2026, 9, 2, 15, 0, 4, tzinfo=timezone)
        self.assertEqual(_next_schedule(before, 3).isoformat(), "2026-09-02T15:00:03+07:00")
        self.assertEqual(_next_schedule(after, 3).isoformat(), "2026-09-02T15:01:03+07:00")

    def test_require_candle_gate_reports_only_missing_symbols(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "candles.csv"
            path.write_text("symbol\nADVANC\n", encoding="utf-8")
            self.assertEqual(_missing_candle_symbols(path, ["ADVANC", "KBANK"]), ["KBANK"])

    def test_cumulative_volume_is_converted_to_deltas_and_handles_reset(self) -> None:
        rows = [
            {"observation_time": datetime(2026, 9, 2, 10, minute, tzinfo=ZoneInfo("Asia/Bangkok")), "source_volume": volume}
            for minute, volume in ((0, 100), (1, 103), (2, 101))
        ]
        _recalculate_volume_deltas(rows, previous_volume=None)
        self.assertEqual([row["volume_delta"] for row in rows], [100, 3, 101])

    def test_quote_becomes_one_minute_observation(self) -> None:
        observation, errors = _observation_from_quote(
            {
                "symbol": "ADVANC",
                "last": 200,
                "totalVolume": 123,
                "datetime": "2026-09-02T10:05:42+07:00",
            },
            requested_at=datetime(2026, 9, 2, 3, 5, tzinfo=UTC),
            received_at=datetime(2026, 9, 2, 3, 5, 43, tzinfo=UTC),
            latency_ms=120,
            raw_hash="abc",
            timezone_name="Asia/Bangkok",
        )
        self.assertFalse(errors)
        self.assertEqual(observation["observation_time"], "2026-09-02T10:05:00+07:00")
        self.assertEqual(observation["data_delay_seconds"], 1.0)

    def test_observation_ledger_can_be_quality_checked(self) -> None:
        rows = [
            {
                "_source_time": datetime(2026, 9, 2, 3, 5, tzinfo=UTC),
                "price": 200.0,
                "volume_delta": 3.0,
            }
        ]
        inspection = inspect_rows(
            _quality_rows(rows),
            interval_minutes=1,
            sessions=[{"start": "09:30", "end": "12:30"}],
        )
        self.assertEqual(inspection["row_count"], 1)
        self.assertEqual(inspection["invalid_ohlcv_count"], 0)

    def test_candle_record_matches_master_dataset_fields(self) -> None:
        record = _candle_record(
            {
                "timestamp": "2026-09-02T10:00:00+07:00",
                "bar_end": "2026-09-02T10:10:00+07:00",
                "open": 200.0,
                "high": 201.0,
                "low": 199.0,
                "close": 200.5,
                "volume": 12.0,
                "is_complete": True,
            },
            symbol="ADVANC",
            retrieved_at=datetime(2026, 9, 2, 3, 11, tzinfo=UTC),
            raw_file="capture.json",
            raw_hash="abc",
            sessions=[{"start": "09:30", "end": "12:30"}],
        )
        self.assertEqual(record["interval"], "10m")
        self.assertEqual(record["trade_date"], "2026-09-02")
        self.assertTrue(record["is_set_trading_window"])
        self.assertEqual(set(record), {
            "timestamp", "bar_end", "trade_date", "symbol", "source", "source_symbol", "market",
            "currency", "interval", "open", "high", "low", "close", "volume", "tick_volume",
            "spread", "session", "is_set_trading_window", "is_complete", "timezone_verified",
            "session_verified", "source_timezone", "retrieved_at", "raw_record_id", "raw_file", "raw_sha256",
        })


if __name__ == "__main__":
    unittest.main()
