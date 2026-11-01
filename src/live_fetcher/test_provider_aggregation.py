from __future__ import annotations

from datetime import datetime, timedelta
import unittest
from zoneinfo import ZoneInfo
from unittest.mock import patch

from api.candles import read_candles
from src.live_fetcher.market_data.bar_ingestion import aggregate_complete_provider_bars
from src.live_fetcher.market_data.market_feed import read_series
from src.live_fetcher.market_data.yfinance_source import normalize_bars

import pandas as pd

THAI = ZoneInfo("Asia/Bangkok")
NOW = datetime(2026, 10, 16, 15, 0, tzinfo=THAI)


def provider_rows(start: datetime, minutes: int, *, symbol="ADVANC", source="yahoo_chart_1m"):
    rows = []
    for offset in range(minutes):
        stamp = start + timedelta(minutes=offset)
        price = 100 + offset
        rows.append({
            "source": source, "symbol": symbol, "timestamp": stamp.isoformat(),
            "bar_end": (stamp + timedelta(minutes=1)).isoformat(),
            "open": price, "high": price + 1, "low": price - 1,
            "close": price + .5, "volume": offset,
        })
    return rows


class ProviderAggregationTests(unittest.TestCase):
    def test_all_supported_timeframes_aggregate_only_complete_buckets(self):
        rows = provider_rows(datetime(2026, 10, 16, 10, 0, tzinfo=THAI), 30)
        for minutes, expected in ((5, 6), (10, 3), (15, 2), (30, 1)):
            with self.subTest(minutes=minutes):
                aggregated = aggregate_complete_provider_bars(rows, minutes, now=NOW)
                self.assertEqual(len(aggregated), expected)
                self.assertTrue(all(row["is_complete"] for row in aggregated))
                self.assertTrue(all(row["actual_observations"] == minutes for row in aggregated))
                self.assertTrue(all(row["coverage_ratio"] == 1 for row in aggregated))
                self.assertTrue(all(row["data_kind"] == "provider_aggregate" for row in aggregated))

    def test_incomplete_buckets_are_omitted_and_lunch_is_never_crossed(self):
        morning = provider_rows(datetime(2026, 10, 16, 12, 25, tzinfo=THAI), 5)
        afternoon = provider_rows(datetime(2026, 10, 16, 14, 0, tzinfo=THAI), 15)
        combined = morning + afternoon
        self.assertEqual(len(aggregate_complete_provider_bars(combined, 5, now=NOW)), 4)
        self.assertEqual(len(aggregate_complete_provider_bars(combined, 15, now=NOW)), 1)
        self.assertEqual(aggregate_complete_provider_bars(morning[:-1], 5, now=NOW), [])
        cross_session = provider_rows(datetime(2026, 10, 16, 12, 25, tzinfo=THAI), 5)
        self.assertEqual(aggregate_complete_provider_bars(cross_session, 10, now=NOW), [])

    def test_revisions_and_mixed_sources_fail_closed_but_auction_rows_are_ignored(self):
        rows = provider_rows(datetime(2026, 10, 16, 10, 0, tzinfo=THAI), 5)
        with self.assertRaisesRegex(ValueError, "canonicalized"):
            aggregate_complete_provider_bars(rows + [rows[0]], 5, now=NOW)
        with self.assertRaisesRegex(ValueError, "Yahoo provider bars only"):
            aggregate_complete_provider_bars(provider_rows(datetime(2026, 10, 16, 10, 0, tzinfo=THAI), 5, source="settrade_web"), 5, now=NOW)
        mixed = rows + provider_rows(datetime(2026, 10, 16, 10, 5, tzinfo=THAI), 5, symbol="KBANK")
        with self.assertRaisesRegex(ValueError, "one provider and symbol"):
            aggregate_complete_provider_bars(mixed, 5, now=NOW)
        auction = provider_rows(datetime(2026, 10, 16, 9, 56, tzinfo=THAI), 1)
        self.assertEqual(aggregate_complete_provider_bars(auction, 5, now=NOW), [])

    def test_normalized_auction_bars_do_not_break_provider_api_aggregation(self):
        trade_date = datetime(2026, 10, 19).date()
        now = datetime(2026, 10, 19, 17, 0, tzinfo=THAI)
        stamps = [datetime(2026, 10, 19, 9, 56, tzinfo=THAI)]
        stamps.extend(datetime(2026, 10, 19, 10, 0, tzinfo=THAI) + timedelta(minutes=i) for i in range(15))
        stamps.extend([
            datetime(2026, 10, 19, 13, 55, tzinfo=THAI),
            datetime(2026, 10, 19, 16, 39, tzinfo=THAI),
        ])
        frame = pd.DataFrame(
            {"Open": [100] * len(stamps), "High": [101] * len(stamps),
             "Low": [99] * len(stamps), "Close": [100.5] * len(stamps), "Volume": [10] * len(stamps)},
            index=pd.DatetimeIndex(stamps),
        )
        normalized, invalid = normalize_bars(frame, "ADVANC", received_at=now)
        self.assertEqual(invalid, 0)
        self.assertEqual(
            [row["timestamp"] for row in normalized],
            [stamp.isoformat() for stamp in stamps[1:16]],
        )
        normalized_timestamps = {row["timestamp"] for row in normalized}
        self.assertNotIn(stamps[0].isoformat(), normalized_timestamps)
        self.assertNotIn(stamps[16].isoformat(), normalized_timestamps)
        self.assertNotIn(stamps[17].isoformat(), normalized_timestamps)

        class Storage:
            def provider_bar_rows(self, symbol, *, trade_date=None):
                return normalized

            def candle_rows(self, *args, **kwargs):
                return []

        status, payload = read_candles(Storage(), {
            "symbol": ["ADVANC"], "interval": ["15m"], "date": [trade_date.isoformat()],
        }, now=now)
        self.assertEqual(status, 200)
        self.assertEqual(len(payload["candles"]), 1)
        self.assertEqual(payload["candles"][0]["actual_observations"], 15)
        self.assertEqual(payload["candles"][0]["received_at"], max(row["received_at"] for row in normalized))

    def test_api_15m_auto_reads_yahoo_only_even_when_hybrid_flag_is_off(self):
        class Storage:
            def __init__(self):
                self.fallback_reads = 0

            def provider_bar_rows(self, symbol, *, trade_date=None):
                return provider_rows(datetime(2026, 10, 16, 10, 0, tzinfo=THAI), 15, symbol=symbol)

            def candle_rows(self, *args, **kwargs):
                self.fallback_reads += 1
                return []

        storage = Storage()
        with patch("api.candles.hybrid_enabled", return_value=False):
            status, payload = read_candles(storage, {
                "symbol": ["ADVANC"], "interval": ["15m"], "date": ["2026-10-16"],
            }, now=NOW)
        self.assertEqual(status, 200)
        self.assertEqual(payload["source"], "yahoo_chart_1m")
        self.assertEqual(payload["data_kind"], "provider_aggregate")
        self.assertEqual(len(payload["candles"]), 1)
        self.assertEqual(storage.fallback_reads, 0)

    def test_api_1m_maps_quality_to_health_without_inventing_aggregate_counts(self):
        row = provider_rows(datetime(2026, 10, 16, 10, 0, tzinfo=THAI), 1)[0]
        row.update({"quality": "degraded", "received_at": "2026-10-16T03:01:00+00:00",
                    "data_kind": "provider_1m_bar", "is_complete": True})

        class Storage:
            def provider_bar_rows(self, symbol, *, trade_date=None):
                return [row]

            def candle_rows(self, *args, **kwargs):
                return []

        status, payload = read_candles(Storage(), {
            "symbol": ["ADVANC"], "interval": ["1m"], "date": ["2026-10-16"],
            "source": ["yahoo_chart_1m"],
        }, now=NOW)
        self.assertEqual(status, 200)
        self.assertEqual(payload["candles"][0]["health"], "degraded")
        self.assertEqual(payload["candles"][0]["quality_flags"], ["YAHOO_UNVERIFIED"])
        self.assertNotIn("actual_observations", payload["candles"][0])

    def test_api_auto_uses_saved_yahoo_bars_for_historical_date_when_hybrid_is_off(self):
        rows = provider_rows(datetime(2026, 10, 16, 10, 0, tzinfo=THAI), 1)

        class Storage:
            def __init__(self):
                self.snapshot_reads = 0

            def provider_bar_rows(self, symbol, *, trade_date=None):
                return rows

            def candle_rows(self, *args, **kwargs):
                self.snapshot_reads += 1
                return []

        storage = Storage()
        with patch("api.candles.hybrid_enabled", return_value=False):
            status, payload = read_candles(storage, {
                "symbol": ["ADVANC"], "interval": ["1m"], "date": ["2026-10-16"],
            }, now=NOW.replace(day=20))
        self.assertEqual(status, 200)
        self.assertEqual(payload["source"], "yahoo_chart_1m")
        self.assertEqual(payload["data_kind"], "provider_1m_bar")
        self.assertEqual(payload["candles"][0]["close"], rows[0]["close"])
        self.assertEqual(storage.snapshot_reads, 1)

    def test_api_auto_keeps_settrade_for_current_view_when_hybrid_is_off(self):
        class Storage:
            def candle_rows(self, symbol, interval, limit, trade_date, *, source):
                self.assert_source = source
                return [{"price": 101, "source_data_time": NOW.isoformat()}]

        storage = Storage()
        with patch("api.candles.hybrid_enabled", return_value=False):
            status, payload = read_candles(storage, {
                "symbol": ["ADVANC"], "interval": ["1m"],
            }, now=NOW)
        self.assertEqual(status, 200)
        self.assertEqual(storage.assert_source, "settrade_web")
        self.assertEqual(payload["source"], "settrade_web")
        self.assertEqual(payload["data_kind"], "quote_snapshot")

    def test_explicit_settrade_15m_is_empty_and_labeled_unsupported(self):
        class Storage:
            def provider_bar_rows(self, symbol, *, trade_date=None):
                return []

            def candle_rows(self, *args, **kwargs):
                raise AssertionError("15m must not query snapshot candle tables")

        status, payload = read_candles(Storage(), {
            "symbol": ["KBANK"], "interval": ["15m"], "source": ["settrade_web"],
        }, now=NOW)
        self.assertEqual(status, 200)
        self.assertEqual(payload["source"], "settrade_web")
        self.assertEqual(payload["data_kind"], "unsupported_snapshot_interval")
        self.assertEqual(payload["candles"], [])


if __name__ == "__main__":
    unittest.main()
