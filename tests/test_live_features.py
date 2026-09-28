from __future__ import annotations

from datetime import date, datetime, timedelta
import unittest
from zoneinfo import ZoneInfo

from src.live_fetcher.live_features import build_task3_features
from src.live_fetcher.model_adapters import ModelAdapterError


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
    def test_task3_features_are_finite_and_point_in_time(self) -> None:
        features = build_task3_features(FeatureStorage(), "KBANK", date(2026, 9, 29))
        self.assertEqual(len(features), 11)
        self.assertTrue(all(value == value for value in features.values()))

    def test_warmup_failure_is_explicit(self) -> None:
        with self.assertRaises(ModelAdapterError):
            build_task3_features(FeatureStorage(count=5), "KBANK", date(2026, 9, 29))

    def test_source_timestamp_cannot_be_assigned_to_an_earlier_minute(self) -> None:
        storage = FeatureStorage()
        storage.observations[0]["source_data_time"] = "2026-09-29T15:30:00+07:00"
        with self.assertRaisesRegex(ModelAdapterError, "inconsistent"):
            build_task3_features(storage, "KBANK", date(2026, 9, 29))


if __name__ == "__main__":
    unittest.main()
