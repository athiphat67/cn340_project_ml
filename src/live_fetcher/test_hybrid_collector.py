from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import unittest
from unittest.mock import Mock, patch

import pandas as pd

from api.candles import read_candles
from src.live_fetcher import SYMBOLS
from src.live_fetcher.market_data.bar_ingestion import aggregate_bars
from src.live_fetcher.market_data.feed_policy import THAI, choose_source, load_settings
from src.live_fetcher.market_data.fetch_once import fetch_once
from src.live_fetcher.market_data.source_adapters import SourceError
from src.live_fetcher.market_data.provider_router import ProviderRouter
from src.live_fetcher.market_data.supabase_storage import StorageError, SupabaseStorage
from src.live_fetcher.market_data.yfinance_source import SOURCE, YahooSource, normalize_bars
from src.live_fetcher.operations.collect_market import main, next_window, run_continuous
from src.live_fetcher.operations.collector_host import main as host_main, check_storage
from src.live_fetcher.operations.server import build_health
from src.live_fetcher.prediction.trading_calendar import load_calendar

NOW = datetime(2026, 10, 19, 10, 30, tzinfo=THAI)


def frame(times, closes=None, volumes=None):
    n = len(times)
    return pd.DataFrame({"Open": [100] * n, "High": [105] * n, "Low": [95] * n,
                         "Close": closes or [101] * n, "Volume": volumes or [10] * n},
                        index=pd.DatetimeIndex([pd.Timestamp(t, tz=THAI) for t in times]))


def bars(symbol="ADVANC", now=NOW, count=1):
    times = [(now - timedelta(minutes=i + 1)).strftime("%Y-%m-%d %H:%M") for i in range(count)]
    return normalize_bars(frame(times), symbol, received_at=now)[0]


class MemoryBars(SupabaseStorage):
    def __init__(self):
        super().__init__("https://fixture.invalid", "fixture-only")
        self.revisions = []
        self.writes = []

    def provider_bar_rows(self, symbol, *, trade_date=None, limit=500):
        latest = {}
        for row in sorted(self.revisions, key=lambda r: r["received_at"]):
            if row["symbol"] == symbol and (not trade_date or row["trade_date"] == trade_date):
                latest[row["timestamp"]] = row
        return sorted(latest.values(), key=lambda r: r["timestamp"], reverse=True)[:limit]

    def _request(self, method, table, **kwargs):
        self.writes.append((method, table, kwargs))
        self.revisions.extend(kwargs["rows"])


class YahooBarTests(unittest.TestCase):
    def test_normalization_keeps_auction_and_afternoon_bars_and_rejects_incomplete_or_bad_values(self):
        received = NOW.replace(hour=17)
        source = frame(["2026-10-19 09:56", "2026-10-19 14:00", "2026-10-19 12:30",
                        "2026-10-19 16:39", "2026-10-19 16:40", "2026-10-19 10:00"],
                       volumes=[1, 2, 3, 4, 5, -1])
        rows, invalid = normalize_bars(source, "ADVANC", received_at=received)
        self.assertEqual([r["timestamp"][11:16] for r in rows], ["09:56", "14:00", "16:39"])
        self.assertEqual(invalid, 1)
        self.assertTrue(all(r["quality"] == "degraded" and r["data_kind"] == "provider_1m_bar" for r in rows))
        rows, _ = normalize_bars(frame(["2026-10-19 10:29", "2026-10-19 10:30"]), "ADVANC", received_at=NOW)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["bar_end"], NOW.isoformat())

    def test_ambiguous_duplicates_nan_and_naive_time_are_rejected(self):
        rows, invalid = normalize_bars(frame(["2026-10-19 10:00"] * 2), "ADVANC", received_at=NOW)
        self.assertEqual((rows, invalid), ([], 2))
        broken = frame(["2026-10-19 10:00"], closes=[float("inf")])
        self.assertEqual(normalize_bars(broken, "ADVANC", received_at=NOW)[1], 1)
        broken.index = broken.index.tz_localize(None)
        with self.assertRaises(ValueError):
            normalize_bars(broken, "ADVANC", received_at=NOW)

    def test_all_seven_tickers_and_unadjusted_parameters(self):
        history = Mock(side_effect=lambda ticker, **kwargs: frame(["2026-10-19 10:00"]))
        result = YahooSource(history=history, clock=lambda: NOW).fetch(SYMBOLS)
        self.assertEqual(set(result["bars"]), set(SYMBOLS))
        self.assertEqual({c.args[0] for c in history.call_args_list}, {s + ".BK" for s in SYMBOLS})
        self.assertFalse(result["errors"])
        for call in history.call_args_list:
            self.assertFalse(call.kwargs["auto_adjust"])
            self.assertFalse(call.kwargs["repair"])
            self.assertEqual(call.kwargs["interval"], "1m")
            self.assertEqual(call.kwargs["period"], "5d")

    def test_five_day_fetch_keeps_only_current_day_elapsed_bars(self):
        history = Mock(return_value=frame(["2026-10-16 10:00", "2026-10-19 10:00",
                                          "2026-10-19 10:29", "2026-10-19 10:30", "2026-10-20 10:00"]))
        result = YahooSource(history=history, clock=lambda: NOW).fetch(("ADVANC",))
        rows = result["bars"]["ADVANC"]
        self.assertEqual([row["timestamp"][11:16] for row in rows], ["10:00", "10:29"])
        self.assertTrue(all(row["trade_date"] == "2026-10-19" for row in rows))
        self.assertFalse(result["errors"])

    def test_previous_days_cannot_hide_missing_current_day(self):
        result = YahooSource(history=Mock(return_value=frame(["2026-10-16 16:00"])),
                             clock=lambda: NOW).fetch(("ADVANC",))
        self.assertEqual(result["bars"]["ADVANC"], [])
        self.assertEqual(result["errors"], {"ADVANC": "unavailable"})

    def test_provider_errors_are_sanitized_per_symbol(self):
        result = YahooSource(history=Mock(side_effect=ValueError("private-fixture")), clock=lambda: NOW).fetch(("ADVANC",))
        self.assertEqual(result["errors"], {"ADVANC": "provider_error"})
        self.assertNotIn("private-fixture", json.dumps(result))

    def test_rate_limit_exception_is_classified_for_longer_cooldown(self):
        class YFRateLimitError(Exception):
            pass

        result = YahooSource(history=Mock(side_effect=YFRateLimitError()), clock=lambda: NOW).fetch(("ADVANC",))
        self.assertEqual(result["errors"], {"ADVANC": "rate_limit"})

    def test_aggregate_uses_ohlc_and_per_bar_volume_without_imputation(self):
        rows = bars(now=NOW, count=5)
        aggregated = aggregate_bars(rows, 5, now=NOW)[0]
        self.assertEqual((aggregated["open"], aggregated["high"], aggregated["low"], aggregated["close"]), (100, 105, 95, 101))
        self.assertEqual(aggregated["volume"], 50)
        self.assertEqual(aggregated["actual_observations"], 5)
        self.assertEqual(aggregated["health"], "degraded")
        self.assertEqual(aggregated["data_kind"], "provider_aggregate")
        self.assertTrue(aggregated["is_complete"])
        partial = aggregate_bars(rows[:-1], 5, now=NOW)[0]
        self.assertEqual(partial["missing_observations"], 1)
        self.assertFalse(partial["is_imputed"])
        self.assertFalse(partial["is_complete"])
        self.assertEqual(aggregate_bars(rows, 5, now=NOW - timedelta(seconds=1)), [])
        with self.assertRaises(ValueError):
            aggregate_bars(rows + [rows[0]], 5, now=NOW)

    def test_changed_revisions_and_reversions_are_appended_unchanged_reads_are_idempotent(self):
        storage = MemoryBars()
        a = bars()[0]
        self.assertEqual(storage.append_provider_bars([a]), 1)
        self.assertEqual(storage.append_provider_bars([{**a, "received_at": (NOW + timedelta(minutes=1)).isoformat()}]), 0)
        b = {**a, "close": 102, "content_hash": "b" * 64, "received_at": (NOW + timedelta(minutes=2)).isoformat()}
        self.assertEqual(storage.append_provider_bars([b]), 1)
        reverted = {**a, "received_at": (NOW + timedelta(minutes=3)).isoformat()}
        self.assertEqual(storage.append_provider_bars([reverted]), 1)
        self.assertEqual(len(storage.revisions), 3)
        self.assertEqual(storage.provider_bar_rows("ADVANC")[0]["close"], 101)
        self.assertEqual(storage.append_provider_bars([b]), 0)  # an older receipt cannot overwrite a reversion
        conflict = {**reverted, "content_hash": "c" * 64}
        with self.assertRaises(StorageError):
            storage.append_provider_bars([conflict])

    def test_migration_is_private_and_append_only(self):
        sql = (Path(__file__).resolve().parents[2] / "supabase/migrations/010_yahoo_market_bars.sql").read_text()
        self.assertIn("enable row level security", sql)
        self.assertIn("security_invoker = true", sql)
        self.assertIn("revoke update, delete", sql)
        self.assertIn("primary key (source, symbol, timestamp, received_at)", sql)


class RouterTests(unittest.TestCase):
    def setUp(self):
        self.now = NOW
        self.failed = {"BBL"}
        self.primary = Mock()
        self.primary.fetch.side_effect = self.fetch
        self.fallback = Mock(circuit_reason=None)
        self.storage = Mock()
        self.storage.append_provider_bars.return_value = 1
        self.config = {**load_settings(), "retry_seconds": 60}
        self.router = ProviderRouter(self.primary, self.fallback, settings=self.config, clock=lambda: self.now)

    def fetch(self, symbols):
        return {"bars": {s: [] if s in self.failed else bars(s, self.now) for s in symbols},
                "errors": {s: "provider_error" for s in symbols if s in self.failed}, "invalid_rows": {}}

    @patch("src.live_fetcher.market_data.provider_router.fetch_once")
    def test_fallback_only_failed_symbol_and_recovery_requires_two_successes(self, fallback_fetch):
        fallback_fetch.return_value = {"symbols": {"BBL": {"status": "OK"}}}
        self.router.cycle(self.storage)
        fallback_fetch.assert_not_called()
        self.now += timedelta(minutes=1)
        self.router.cycle(self.storage)
        self.assertEqual(fallback_fetch.call_args.kwargs["symbols"], ("BBL",))
        self.failed.clear()
        self.now += timedelta(minutes=2)
        self.router.cycle(self.storage)
        self.assertTrue(self.router.state["BBL"]["fallback"])
        self.now += timedelta(minutes=1)
        self.router.cycle(self.storage)
        self.assertFalse(self.router.state["BBL"]["fallback"])

    @patch("src.live_fetcher.market_data.provider_router.fetch_once")
    def test_browser_block_is_latched_while_yahoo_continues(self, fallback_fetch):
        fallback_fetch.return_value = {"recovery": {"error_category": "blocked"}}
        self.router.state["BBL"]["fallback"] = True
        self.router.cycle(self.storage)
        self.assertTrue(self.router.browser_stopped)
        self.now += timedelta(minutes=1)
        self.router.cycle(self.storage)
        self.assertEqual(fallback_fetch.call_count, 1)
        self.assertEqual(self.primary.fetch.call_count, 2)

    @patch("src.live_fetcher.market_data.provider_router.fetch_once")
    def test_warmup_and_lunch_do_not_trigger_browser_polling(self, fallback_fetch):
        self.now = NOW.replace(hour=9, minute=56)
        self.primary.fetch.side_effect = lambda symbols: {"bars": {}, "errors": {s: "unavailable" for s in symbols}, "invalid_rows": {}}
        self.router.cycle(self.storage)
        self.assertEqual(self.router.state["BBL"]["error"], "warming_up")
        self.router.state["BBL"]["fallback"] = True
        self.now = NOW.replace(hour=12, minute=40)
        self.router.cycle(self.storage)
        fallback_fetch.assert_not_called()

    def test_cooldown_does_not_refetch_failed_symbol_each_tick(self):
        self.router.cycle(self.storage)
        self.now += timedelta(seconds=30)
        self.router.cycle(self.storage)
        self.assertNotIn("BBL", self.primary.fetch.call_args.args[0])

    def test_rate_limit_uses_five_minute_cooldown(self):
        self.primary.fetch.side_effect = lambda symbols: {"bars": {}, "errors": {s: "rate_limit" for s in symbols}, "invalid_rows": {}}
        self.router.cycle(self.storage)
        self.assertEqual(self.router.state["BBL"]["retry_at"], self.now + timedelta(minutes=5))

    def test_failed_subset_does_not_write_failure_records_for_other_symbols(self):
        source = Mock(source_id="settrade_web", api_key="")
        source.fetch_batch.side_effect = SourceError("blocked", category="blocked")
        storage = Mock(service_role_key="fixture-only")
        fetch_once(source, storage, symbols=("BBL",))
        rows = storage.upsert_observations.call_args.args[0]
        self.assertEqual([r["symbol"] for r in rows], ["BBL"])


class ScheduleAndApiTests(unittest.TestCase):
    def test_weekend_calendar_and_session_drain(self):
        calendar, config = load_calendar(), load_settings()
        weekend = NOW.replace(day=17)
        name, start, _ = next_window(weekend, calendar, config)
        self.assertEqual((name, start.day, start.strftime("%H:%M")), ("morning", 19, "09:55"))
        self.assertEqual(next_window(NOW.replace(hour=12, minute=40), calendar, config)[0], "morning")
        self.assertEqual(next_window(NOW.replace(hour=12, minute=50), calendar, config)[1].strftime("%H:%M"), "13:55")
        holiday = NOW.replace(day=23)
        self.assertNotEqual(next_window(holiday, calendar, config)[1].date(), holiday.date())

    def test_config_rejects_unsafe_poll_rate(self):
        config = {**load_settings(), "poll_seconds": 1}
        with TemporaryDirectory() as directory:
            path = Path(directory) / "config.json"
            path.write_text(json.dumps(config))
            with self.assertRaises(ValueError):
                load_settings(path)

    def test_continuous_cli_requires_explicit_writes(self):
        with patch("sys.argv", ["collect_market", "--continuous"]), self.assertRaises(SystemExit) as error:
            main()
        self.assertEqual(error.exception.code, 2)

    def test_http_host_requires_explicit_writes_and_readiness_only_reads(self):
        with patch("sys.argv", ["collector_host", "--collector", "hybrid"]), self.assertRaises(SystemExit) as error:
            host_main()
        self.assertEqual(error.exception.code, 2)
        storage = Mock()
        storage._request.return_value = []
        self.assertTrue(check_storage(storage, mode="hybrid")["ready"])
        calls = storage._request.call_args_list
        self.assertEqual(len(calls), 6)
        self.assertTrue(all(call.args[0] == "GET" for call in calls))
        self.assertEqual(calls[-1].args[1], "market_bars_1m_latest")

    def test_storage_outage_is_reported_and_retried_without_abandoning_worker(self):
        clock = [NOW]
        router = Mock()
        router.cycle.side_effect = [StorageError("fixture"), {"record_type": "collection_cycle", "status": "ok"}]
        events = []

        class StopRun(Exception):
            pass

        def on_event(event):
            events.append(event)
            if len(events) == 2:
                raise StopRun()

        with self.assertRaises(StopRun):
            run_continuous(Mock(), calendar=load_calendar(), router=router,
                           clock=lambda: clock[0], sleep=lambda s: clock.__setitem__(0, clock[0] + timedelta(seconds=s)), on_event=on_event)
        self.assertEqual([e["status"] for e in events], ["storage_error", "ok"])
        self.assertGreaterEqual(router.close_browser.call_count, 1)

    def test_session_finalization_runs_once_before_waiting_for_afternoon(self):
        current = [NOW.replace(hour=12, minute=49, second=40)]
        router = Mock(browser_stopped=False)
        router.cycle.return_value = {"record_type": "collection_cycle", "status": "ok"}
        finalize = Mock()

        class StopRun(Exception):
            pass

        def event(value):
            if value["record_type"] == "collection_wait":
                raise StopRun()

        with self.assertRaises(StopRun):
            run_continuous(Mock(), calendar=load_calendar(), router=router,
                           clock=lambda: current[0], sleep=lambda seconds: current.__setitem__(0, current[0] + timedelta(seconds=seconds)),
                           finalize=finalize, on_event=event)
        finalize.assert_called_once()
        self.assertEqual(finalize.call_args.args[1], "settrade_web")
        self.assertEqual(finalize.call_args.args[3].strftime("%H:%M"), "12:30")

    def test_yahoo_api_and_health_use_same_source_and_do_not_synthesize_snapshot_ohlc(self):
        storage = Mock()
        storage.health_rows.return_value = ([], {})
        storage.provider_bar_rows.side_effect = lambda symbol, **kwargs: bars(symbol)
        storage.candle_rows.return_value = []
        with patch.dict("os.environ", {"LIVE_MARKET_DATA_MODE": "hybrid"}):
            status, result = read_candles(storage, {"symbol": ["ADVANC"], "interval": ["1m"], "date": ["2026-10-19"]}, now=NOW)
            health = build_health(storage, now=NOW)
        self.assertEqual(status, 200)
        self.assertEqual(result["source"], SOURCE)
        self.assertEqual(health["symbols"]["ADVANC"]["source"], result["source"])
        self.assertEqual(health["symbols"]["ADVANC"]["status"], "DELAYED")
        self.assertEqual(result["candles"][0]["open"], 100)
        self.assertEqual(result["data_kind"], "provider_1m_bar")
        self.assertFalse(health["symbols"]["ADVANC"]["candle_ready"])

    def test_stale_primary_prefers_fresh_snapshot_with_separate_source(self):
        storage = Mock()
        storage.provider_bar_rows.return_value = bars(now=NOW - timedelta(minutes=30))
        storage.candle_rows.return_value = [{"price": 99, "observation_time": NOW.isoformat(), "source_data_time": NOW.isoformat()}]
        with patch.dict("os.environ", {"LIVE_MARKET_DATA_MODE": "hybrid"}):
            status, result = read_candles(storage, {"symbol": ["ADVANC"], "interval": ["1m"]}, now=NOW)
        self.assertEqual(status, 200)
        self.assertEqual(result["source"], "settrade_web")
        self.assertNotIn("open", result["candles"][0])
        self.assertEqual(result["data_kind"], "quote_snapshot")

    def test_future_source_does_not_count_as_fresh(self):
        self.assertEqual(choose_source((NOW + timedelta(minutes=1)).isoformat(), NOW.isoformat(), now=NOW), "settrade_web")


if __name__ == "__main__":
    unittest.main()
