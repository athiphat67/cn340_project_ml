from __future__ import annotations

from datetime import date, datetime, timedelta
import unittest
from zoneinfo import ZoneInfo

from src.live_fetcher.prediction.live_features import build_task3_features
from src.live_fetcher.prediction.model_adapters import ModelAdapterError


THAI = ZoneInfo("Asia/Bangkok")


class FeatureStorage:
    def __init__(self, count: int = 20) -> None:
        self.outcomes = [
            {"trade_date": (date(2026, 9, 28) - timedelta(days=count - index)).isoformat(), "close": 100 + index}
            for index in range(count)
        ]
        start = datetime(2026, 9, 29, 15, 29, tzinfo=THAI)
        self.observations = [
            {
                "observation_time": (start + timedelta(minutes=index)).isoformat(),
                "price": 120 + index * 0.1,
            }
            for index in range(30)
        ]

    def outcome_rows(self, symbol: str, *, limit: int = 120, before_date=None, retrieved_before=None):
        return self.outcomes[-limit:]

    def candle_rows(self, symbol: str, interval: str, limit: int = 500, trade_date: str | None = None, received_before=None):
        return self.observations[-limit:]


class LiveFeatureTests(unittest.TestCase):
    def test_quote_snapshots_are_not_promoted_to_candles(self) -> None:
        with self.assertRaisesRegex(ModelAdapterError, "true one-minute OHLCV bars"):
            build_task3_features(FeatureStorage(), "KBANK", date(2026, 9, 29))

    def test_warmup_failure_is_explicit(self) -> None:
        with self.assertRaises(ModelAdapterError):
            build_task3_features(FeatureStorage(count=5), "KBANK", date(2026, 9, 29))

    def test_quote_only_storage_cannot_pass_the_ohlcv_contract(self) -> None:
        storage = FeatureStorage()
        storage.observations[0]["source_data_time"] = "2026-09-29T15:30:00+07:00"
        with self.assertRaisesRegex(ModelAdapterError, "lack bar_end"):
            build_task3_features(storage, "KBANK", date(2026, 9, 29))


if __name__ == "__main__":
    unittest.main()
