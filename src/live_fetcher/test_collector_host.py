from __future__ import annotations

import json
import threading
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch
from unittest.mock import Mock
from urllib.error import HTTPError
from urllib.request import urlopen
from zoneinfo import ZoneInfo

from src.live_fetcher.market_data.feed_policy import load_settings
from src.live_fetcher.market_data.provider_router import ProviderRouter
from src.live_fetcher.market_data.supabase_storage import StorageError, SupabaseStorage
from src.live_fetcher.operations.collect_market import (
    _cycle_attempt_rows, _load_attempt_successes, _scheduled_slot, build_router, run_continuous,
)
from src.live_fetcher.operations.collector_host import CollectorStatus, check_storage, make_server, run_worker
from src.live_fetcher import SYMBOLS
from src.live_fetcher.prediction.trading_calendar import CalendarError, load_calendar


class CollectorHostTests(unittest.TestCase):
    def test_default_hybrid_router_factory_provides_aware_clocks_without_network(self):
        router = build_router()
        primary_now = router.primary.clock()
        fallback_now = router.fallback._clock()
        history = router.primary._history_since("ADVANC")
        minute_time = fallback_now.replace(second=0, microsecond=0)
        router.fallback._validate_source_time("ADVANC", minute_time)

        self.assertTrue(callable(router.clock))
        self.assertTrue(callable(router.primary.clock))
        self.assertTrue(callable(router.fallback._clock))
        self.assertIsNotNone(primary_now.utcoffset())
        self.assertIsNotNone(fallback_now.utcoffset())
        self.assertIsNotNone(history["start"].utcoffset())
        self.assertEqual(history["interval"], "1m")
        self.assertFalse(history["auto_adjust"])
        self.assertFalse(history["prepost"])

    def test_health_reports_worker_stop_without_restarting_source(self):
        status = CollectorStatus()
        server = make_server(status, host="127.0.0.1", port=0)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base = f"http://127.0.0.1:{server.server_port}"
        try:
            with urlopen(base + "/health", timeout=2) as response:
                self.assertEqual(json.load(response)["state"], "starting")
            status.observe({"record_type": "collection_wait", "next_start": "fixture"})
            with urlopen(base + "/health", timeout=2) as response:
                self.assertEqual(json.load(response)["state"], "waiting")
            status.finish("stopped_on_source_error")
            with self.assertRaises(HTTPError) as error:
                urlopen(base + "/health", timeout=2)
            self.assertEqual(error.exception.code, 503)
            with urlopen(base + "/livez", timeout=2) as response:
                self.assertEqual(response.status, 200)
                self.assertEqual(json.load(response)["collector_state"], "stopped_on_source_error")
            status.finish("retry_exhausted", failure=RuntimeError("private failure text"))
            with self.assertRaises(HTTPError) as error:
                urlopen(base + "/health", timeout=2)
            self.assertEqual(error.exception.code, 503)
            health = json.loads(error.exception.read())
            self.assertEqual(health["state"], "retry_exhausted")
            self.assertEqual(health["last_failure_type"], "RuntimeError")
            self.assertNotIn("private failure text", json.dumps(health))
            with urlopen(base + "/livez", timeout=2) as response:
                live = json.load(response)
                self.assertEqual(live["process_status"], "running")
                self.assertEqual(live["collector_state"], "retry_exhausted")
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)

    def test_worker_exposes_counts_without_credentials_or_market_payloads(self):
        status = CollectorStatus()

        def run(_storage, *, calendar, on_event):
            on_event({"record_type": "collection_cycle", "status": "partial", "symbols_ok": 1,
                      "symbols_error": 1, "candles_upserted": 2, "SUPABASE_SERVICE_ROLE_KEY": "must-not-leak"})
            self.assertEqual(status.snapshot()["state"], "collecting")
            return {"status": "stopped_on_source_error"}

        run_worker(status, object(), calendar=object(), run=run)
        result = status.snapshot()
        self.assertEqual(result["state"], "stopped_on_source_error")
        self.assertEqual(result["symbols_ok"], 1)
        self.assertIsNotNone(result["last_success_at"])
        self.assertNotIn("must-not-leak", json.dumps(result))

    def test_runtime_exception_is_sanitized(self):
        status = CollectorStatus()
        calls = []
        delays = []

        def run(_storage, *, calendar, on_event):
            calls.append(1)
            if len(calls) == 1:
                raise ValueError("private-fixture")
            return {"status": "stopped_on_source_error"}

        with self.assertLogs(level="ERROR") as logs:
            run_worker(status, object(), calendar=object(), run=run, retry_sleep=delays.append)
        self.assertEqual(status.snapshot()["state"], "stopped_on_source_error")
        self.assertEqual(len(calls), 2)
        self.assertEqual(delays, [5])
        self.assertEqual(status.snapshot()["restart_count"], 1)
        self.assertNotIn("private-fixture", " ".join(logs.output))

    def test_retries_use_capped_exponential_backoff(self):
        status = CollectorStatus()
        delays = []
        calls = []

        def run(_storage, *, calendar, on_event):
            calls.append(1)
            if len(calls) < 5:
                raise RuntimeError("fixture")
            return {"status": "stopped_on_source_error"}

        run_worker(status, object(), calendar=object(), run=run,
                   retry_sleep=delays.append, max_retry_delay_seconds=12)
        self.assertEqual(delays, [5, 10, 12, 12])
        self.assertEqual(status.snapshot()["restart_count"], 4)
        self.assertEqual(status.snapshot()["state"], "stopped_on_source_error")

    def test_retry_exhaustion_is_terminal_and_records_sanitized_failure(self):
        status = CollectorStatus()
        delays = []
        calls = []

        def always_fail(_storage, *, calendar, on_event):
            calls.append(1)
            raise RuntimeError("private failure text")

        with self.assertLogs(level="ERROR") as logs:
            run_worker(status, object(), calendar=object(), run=always_fail,
                       retry_sleep=delays.append, max_retries=2)

        result = status.snapshot()
        self.assertEqual(len(calls), 3)  # Initial attempt plus two retries.
        self.assertEqual(delays, [5, 10])
        self.assertEqual(result["state"], "retry_exhausted")
        self.assertEqual(result["restart_count"], 2)
        self.assertEqual(result["last_failure_type"], "RuntimeError")
        self.assertIsNotNone(datetime.fromisoformat(result["last_failure_at"]))
        self.assertIsNone(result["next_retry_at"])
        self.assertNotIn("private failure text", " ".join(logs.output))

    def test_hybrid_retry_reuses_router_and_preserves_provider_and_browser_circuits(self):
        now = datetime(2026, 10, 21, 3, 0, tzinfo=timezone.utc)
        primary = Mock()
        primary.fetch.return_value = {
            "bars": {}, "errors": {"ADVANC": "rate_limit"},
            "invalid_rows": {}, "batch_error": "rate_limit",
        }
        fallback = Mock()
        router = ProviderRouter(primary, fallback, settings=load_settings(), clock=lambda: now)
        router.state["ADVANC"]["fallback"] = True
        routes_seen = []
        delays = []
        status = CollectorStatus(mode="hybrid")

        class Storage:
            def append_provider_bars(self, _rows):
                return 0

        def failed_then_recovered(storage, *, calendar, on_event, router):
            routes_seen.append(router)
            if len(routes_seen) == 1:
                with patch("src.live_fetcher.market_data.provider_router.fetch_once", return_value={
                    "recovery": {"error_category": "blocked"}, "symbols": {},
                }):
                    router.cycle(storage, now=now)
                self.assertTrue(router.browser_stopped)
                self.assertGreater(router.provider_retry_at, now)
                raise RuntimeError("injected post-cycle failure")

            self.assertIsNone(status.snapshot().get("next_retry_at"))
            self.assertIs(router, routes_seen[0])
            self.assertTrue(router.browser_stopped)
            self.assertGreater(router.provider_retry_at, now)
            result = router.cycle(storage, now=now)
            self.assertTrue(result["browser_circuit_open"])
            self.assertEqual(primary.fetch.call_count, 1)
            return {"status": "stopped_on_source_error"}

        with patch("src.live_fetcher.operations.collect_market.build_router", return_value=router), \
             patch("src.live_fetcher.operations.collect_market.run_continuous", failed_then_recovered):
            run_worker(status, Storage(), calendar=object(), mode="hybrid", retry_sleep=delays.append)

        self.assertEqual(delays, [5])
        self.assertEqual(len(routes_seen), 2)
        self.assertEqual(status.snapshot()["restart_count"], 1)
        self.assertIsNone(status.snapshot()["next_retry_at"])

    def test_hybrid_router_constructor_failure_is_sanitized_and_retried(self):
        constructed_router = ProviderRouter(Mock(), Mock(), settings=load_settings())
        factory_calls = []
        delays = []

        def factory():
            factory_calls.append(1)
            if len(factory_calls) == 1:
                raise RuntimeError("private constructor detail")
            return constructed_router

        def finish(_storage, *, calendar, on_event, router):
            self.assertIs(router, constructed_router)
            return {"status": "stopped_on_source_error"}

        status = CollectorStatus(mode="hybrid")
        with patch("src.live_fetcher.operations.collect_market.build_router", side_effect=factory), \
             patch("src.live_fetcher.operations.collect_market.run_continuous", finish), \
             self.assertLogs(level="ERROR") as logs:
            run_worker(status, object(), calendar=object(), mode="hybrid",
                       retry_sleep=delays.append)

        self.assertEqual(len(factory_calls), 2)
        self.assertEqual(delays, [5])
        self.assertEqual(status.snapshot()["restart_count"], 1)
        self.assertEqual(status.snapshot()["state"], "stopped_on_source_error")
        self.assertNotIn("private constructor detail", " ".join(logs.output))

    def test_calendar_failure_remains_terminal_without_retry(self):
        status = CollectorStatus()
        delays = []
        run = Mock(side_effect=CalendarError("calendar fixture"))
        run_worker(status, object(), calendar=object(), run=run, retry_sleep=delays.append)
        self.assertEqual(status.snapshot()["state"], "calendar_unavailable")
        self.assertEqual(run.call_count, 1)
        self.assertEqual(delays, [])

    def test_readiness_checks_only_schema_access_and_reports_missing_history(self):
        storage = Mock()
        storage._request.side_effect = [[], [], [], [], [], [], StorageError("fixture")]
        result = check_storage(storage, mode="hybrid")
        self.assertFalse(result["ready"])
        self.assertEqual(result["tables"]["market_collection_attempts"], "unavailable")
        self.assertTrue(all(call.args[0] == "GET" for call in storage._request.call_args_list))
        self.assertTrue(all(("limit", "0") in call.kwargs["query"] for call in storage._request.call_args_list))

    def test_attempt_rows_cover_success_zero_failure_skip_and_no_attempt_safely(self):
        now = "2026-10-21T03:00:00+00:00"
        result = {"symbols": {
            "ADVANC": {"status": "OK", "source": "yahoo_chart_1m"},
            "KBANK": {"status": "OK", "source": "yahoo_chart_1m"},
            "BBL": {"status": "NO_DATA", "source": "yahoo_chart_1m", "primary_error": "rate_limit"},
            "KTB": {"status": "NO_DATA", "source": "yahoo_chart_1m", "primary_error": "raw secret token"},
            "SCB": {"status": "NO_DATA", "source": "yahoo_chart_1m"},
            "TRUE": {"status": "OK", "source": "settrade_web"},
            "TTB": {"status": "NO_DATA", "source": "settrade_web"},
        }}
        attempted = {symbol: set() for symbol in SYMBOLS}
        attempted["ADVANC"].add("yahoo_chart_1m")
        attempted["KBANK"].add("yahoo_chart_1m")
        attempted["BBL"].add("yahoo_chart_1m")
        attempted["TRUE"].add("settrade_web")
        attempted["TRUE"].add("yahoo_chart_1m")
        attempted["TTB"].add("settrade_web")
        counts = {("yahoo_chart_1m", "ADVANC"): 2,
                  ("yahoo_chart_1m", "TRUE"): 1,
                  ("settrade_web", "TRUE"): 2}
        previous_bbl_success = "2026-10-20T08:00:00+00:00"
        last_success = {
            ("yahoo_chart_1m", "KBANK"): "2026-10-20T09:00:00+00:00",
            ("yahoo_chart_1m", "BBL"): previous_bbl_success,
            ("settrade_web", "TTB"): previous_bbl_success,
        }
        rows = _cycle_attempt_rows(result, job_id="collector-prod", scheduled_at=now,
            started_at=now, finished_at=now, attempted_sources=attempted,
            skipped_sources={
                "KTB": {"yahoo_chart_1m": "provider_cooldown"},
            },
            source_outcomes={
                ("ADVANC", "yahoo_chart_1m"): "success",
                ("KBANK", "yahoo_chart_1m"): "success",
                ("BBL", "yahoo_chart_1m"): "rate_limit",
                ("TRUE", "yahoo_chart_1m"): "success",
                ("TRUE", "settrade_web"): "success",
                ("TTB", "settrade_web"): "transient",
            }, cycle_failure=None, yahoo_persistence_completed=True,
            write_counts=counts, last_success=last_success)
        by_key = {(row["source"], row["symbol"]): row for row in rows}
        self.assertEqual(by_key[("yahoo_chart_1m", "ADVANC")]["status"], "SUCCESS")
        self.assertEqual(by_key[("yahoo_chart_1m", "ADVANC")]["records_written"], 2)
        self.assertEqual(by_key[("yahoo_chart_1m", "KBANK")]["status"], "SUCCESS_ZERO_RECORDS")
        self.assertEqual(by_key[("yahoo_chart_1m", "KBANK")]["last_success_at"], now)
        self.assertEqual(by_key[("yahoo_chart_1m", "BBL")]["error_details"], {"category": "rate_limit"})
        self.assertEqual(by_key[("yahoo_chart_1m", "BBL")]["last_success_at"], previous_bbl_success)
        self.assertEqual(by_key[("yahoo_chart_1m", "KTB")]["status"], "SKIPPED")
        self.assertEqual(by_key[("yahoo_chart_1m", "KTB")]["error_details"], {"category": "provider_cooldown"})
        self.assertEqual(by_key[("hybrid", "SCB")]["status"], "NO_ATTEMPT")
        self.assertEqual(by_key[("settrade_web", "TRUE")]["status"], "SUCCESS")
        self.assertEqual(by_key[("yahoo_chart_1m", "TRUE")]["status"], "SUCCESS")
        self.assertEqual(by_key[("settrade_web", "TTB")]["status"], "FAILED")
        self.assertEqual(by_key[("settrade_web", "TTB")]["last_success_at"], previous_bbl_success)
        self.assertNotIn("raw secret token", json.dumps(rows))

    def test_partial_yahoo_429_logs_only_symbols_returned_by_provider(self):
        from datetime import datetime, timedelta, timezone

        from src.live_fetcher.operations.collect_market import _tracked_router_cycle

        now = datetime(2026, 10, 21, 3, 0, tzinfo=timezone.utc)

        class Primary:
            def fetch(self, symbols):
                return {"bars": {"ADVANC": [{"source": "yahoo_chart_1m", "symbol": "ADVANC"}]},
                        "errors": {"KBANK": "rate_limit"},
                        "invalid_rows": {}, "batch_error": "rate_limit"}

        class Router:
            primary = Primary()
            fallback = Mock(fetch_batch=Mock())
            browser_stopped = True
            provider_retry_at = now + timedelta(minutes=5)
            state = {symbol: {"fallback": False, "retry_at": None} for symbol in SYMBOLS}

            def cycle(self, storage, *, now):
                self.primary.fetch(SYMBOLS)
                return {"status": "partial", "symbols": {symbol: {"status": "NO_DATA", "source": "yahoo_chart_1m"}
                                                               for symbol in SYMBOLS}}

        class Storage:
            def reset_cycle_write_counts(self):
                pass

            def cycle_write_counts(self):
                return {}

        _, attempted, skipped, _, outcomes, failure, yahoo_persisted = _tracked_router_cycle(
            Router(), Storage(), now=now)
        self.assertIsNone(failure)
        self.assertFalse(yahoo_persisted)
        self.assertEqual(outcomes[("ADVANC", "yahoo_chart_1m")], "success")
        self.assertEqual(outcomes[("KBANK", "yahoo_chart_1m")], "rate_limit")
        self.assertEqual(attempted["ADVANC"], {"yahoo_chart_1m"})
        self.assertEqual(attempted["KBANK"], {"yahoo_chart_1m"})
        self.assertTrue(all(not attempted[symbol] for symbol in SYMBOLS[2:]))
        self.assertEqual(skipped, {
            symbol: {"yahoo_chart_1m": "provider_cooldown"} for symbol in SYMBOLS[2:]
        })

    def test_settrade_failure_categories_are_preserved_without_error_text(self):
        from datetime import datetime, timezone
        from types import SimpleNamespace

        from src.live_fetcher.operations.collect_market import _tracked_router_cycle

        categories = ("blocked", "malformed", "transient", "inactive", "stale", "circuit_open")
        symbols = SYMBOLS[:len(categories)]
        now = datetime(2026, 10, 21, 3, 0, tzinfo=timezone.utc)

        class Primary:
            def fetch(self, _symbols):
                return {"bars": {}, "errors": {}, "invalid_rows": {}, "batch_error": None}

        class Fallback:
            last_symbol_errors = {symbol: {"category": category, "message": "secret text"}
                                  for symbol, category in zip(symbols, categories)}

            def fetch_batch(self, _symbols):
                return SimpleNamespace(observations={}, errors={})

        class Router:
            primary = Primary()
            fallback = Fallback()
            browser_stopped = False
            provider_retry_at = None
            state = {}

            def cycle(self, _storage, *, now):
                self.primary.fetch(SYMBOLS)
                self.fallback.fetch_batch(symbols)
                return {"status": "partial", "symbols": {}}

        class Storage:
            def reset_cycle_write_counts(self):
                pass

            def cycle_write_counts(self):
                return {}

        _, attempted, _, _, outcomes, failure, yahoo_persisted = _tracked_router_cycle(
            Router(), Storage(), now=now)
        self.assertIsNone(failure)
        self.assertFalse(yahoo_persisted)
        for symbol, category in zip(symbols, categories):
            self.assertEqual(attempted[symbol], {"settrade_web"})
            self.assertEqual(outcomes[(symbol, "settrade_web")], category)
        rows = _cycle_attempt_rows(
            {"symbols": {}}, job_id="collector-test", scheduled_at=now.isoformat(),
            started_at=now.isoformat(), finished_at=now.isoformat(),
            attempted_sources=attempted, skipped_sources={}, source_outcomes=outcomes,
            cycle_failure=None, yahoo_persistence_completed=False,
            write_counts={}, last_success={},
        )
        encoded = json.dumps(rows)
        self.assertNotIn("secret text", encoded)
        for category in categories:
            self.assertIn(category, encoded)

    def test_restart_restores_last_success_from_persisted_attempt_rows(self):
        storage = Mock()
        def attempt_rows(_job_id, *, source, symbol, limit, latest_success):
            self.assertEqual(limit, 1)
            self.assertTrue(latest_success)
            if source == "yahoo_chart_1m" and symbol == "ADVANC":
                return [{"source": source, "symbol": symbol,
                         "last_success_at": "2026-10-20T10:00:00+07:00"}]
            return [{"source": source, "symbol": symbol, "last_success_at": None}]
        storage.collection_attempt_rows.side_effect = attempt_rows
        restored = _load_attempt_successes(storage, "collector-prod")
        self.assertEqual(restored[("yahoo_chart_1m", "ADVANC")], "2026-10-20T10:00:00+07:00")
        self.assertEqual(storage.collection_attempt_rows.call_count, 3 * len(SYMBOLS))

    def test_source_success_and_storage_failure_are_logged_independently(self):
        now = "2026-10-21T03:00:00+00:00"
        previous_settrade_success = "2026-10-20T08:00:00+00:00"
        rows = _cycle_attempt_rows(
            {"symbols": {"ADVANC": {"status": "NO_DATA", "source": "hybrid"}}},
            job_id="collector-prod", scheduled_at=now, started_at=now, finished_at=now,
            attempted_sources={"ADVANC": {"yahoo_chart_1m", "settrade_web"}},
            skipped_sources={}, source_outcomes={
                ("ADVANC", "yahoo_chart_1m"): "success",
                ("ADVANC", "settrade_web"): "success",
            }, cycle_failure="storage_error",
            yahoo_persistence_completed=True,
            # Settrade's observation upsert succeeded, but its later candle
            # upsert failed, so these rows do not prove full persistence.
            write_counts={("yahoo_chart_1m", "ADVANC"): 3,
                          ("settrade_web", "ADVANC"): 1},
            last_success={("settrade_web", "ADVANC"): previous_settrade_success},
        )
        by_source = {row["source"]: row for row in rows}
        self.assertEqual(by_source["yahoo_chart_1m"]["status"], "SUCCESS")
        self.assertEqual(by_source["yahoo_chart_1m"]["last_success_at"], now)
        self.assertEqual(by_source["settrade_web"]["status"], "FAILED")
        self.assertEqual(by_source["settrade_web"]["records_written"], 1)
        self.assertEqual(by_source["settrade_web"]["error_details"], {"category": "storage_error"})
        self.assertEqual(by_source["settrade_web"]["last_success_at"], previous_settrade_success)

    def test_yahoo_empty_append_completed_before_settrade_failure_is_zero_record_success(self):
        from datetime import datetime, timezone
        from types import SimpleNamespace

        from src.live_fetcher.operations.collect_market import _tracked_router_cycle

        now = datetime(2026, 10, 21, 3, 0, tzinfo=timezone.utc)

        class Primary:
            def fetch(self, _symbols):
                return {"bars": {"ADVANC": []}, "errors": {}, "invalid_rows": {}}

        class Fallback:
            def fetch_batch(self, _symbols):
                return SimpleNamespace(observations={"ADVANC": object()})

        class Router:
            primary = Primary()
            fallback = Fallback()
            browser_stopped = False
            provider_retry_at = None
            state = {}

            def cycle(self, storage, *, now):
                self.primary.fetch(("ADVANC",))
                storage.append_provider_bars([])
                self.fallback.fetch_batch(("ADVANC",))
                storage.upsert_observations([{"source": "settrade_web", "symbol": "ADVANC"}])
                raise StorageError("private storage details")

        class Storage:
            count = 0

            def reset_cycle_write_counts(self):
                self.count = 0

            def append_provider_bars(self, _rows):
                return 0

            def upsert_observations(self, rows):
                self.count += len(rows)

            def cycle_write_counts(self):
                return {("settrade_web", "ADVANC"): self.count}

        result, attempted, skipped, counts, outcomes, failure, yahoo_persisted = _tracked_router_cycle(
            Router(), Storage(), now=now)
        prior = "2026-10-20T08:00:00+00:00"
        rows = _cycle_attempt_rows(
            result, job_id="collector-test", scheduled_at=now.isoformat(),
            started_at=now.isoformat(), finished_at=now.isoformat(),
            attempted_sources=attempted, skipped_sources=skipped,
            source_outcomes=outcomes, cycle_failure="storage_error",
            yahoo_persistence_completed=yahoo_persisted, write_counts=counts,
            last_success={("yahoo_chart_1m", "ADVANC"): prior,
                          ("settrade_web", "ADVANC"): prior},
        )
        by_source = {row["source"]: row for row in rows if row["symbol"] == "ADVANC"}
        self.assertIsNone(failure)
        self.assertEqual(result["status"], "storage_error")
        self.assertTrue(yahoo_persisted)
        self.assertEqual(by_source["yahoo_chart_1m"]["status"], "SUCCESS_ZERO_RECORDS")
        self.assertEqual(by_source["yahoo_chart_1m"]["last_success_at"], now.isoformat())
        self.assertEqual(by_source["settrade_web"]["status"], "FAILED")
        self.assertEqual(by_source["settrade_web"]["records_written"], 1)
        self.assertEqual(by_source["settrade_web"]["last_success_at"], prior)

    def test_unexpected_cycle_error_persists_sanitized_attempts_then_stops(self):
        now = datetime(2026, 10, 21, 3, 0, 17, tzinfo=timezone.utc)

        class Primary:
            def fetch(self, symbols):
                raise ValueError("private database token")

        class Fallback:
            def fetch_batch(self, symbols):
                raise AssertionError("unexpected fallback")

            def close(self):
                pass

        class Router:
            primary = Primary()
            fallback = Fallback()
            browser_stopped = True
            provider_retry_at = None
            state = {}

            def cycle(self, storage, *, now):
                return self.primary.fetch(SYMBOLS)

            def close_browser(self):
                pass

        class Storage:
            batches = []

            def collection_attempt_rows(self, *_args, **_kwargs):
                return []

            def reset_cycle_write_counts(self):
                pass

            def cycle_write_counts(self):
                return {}

            def upsert_collection_attempts(self, rows):
                self.batches.append(rows)

        storage = Storage()
        ticks = iter((now, now + timedelta(seconds=1)))
        with patch("src.live_fetcher.operations.collect_market.ATTEMPT_JOB_ID", "collector-test"):
            with self.assertRaisesRegex(ValueError, "private database token"):
                run_continuous(storage, calendar=load_calendar(), router=Router(),
                               settings=load_settings(), clock=lambda: next(ticks),
                               sleep=lambda _seconds: None)
        self.assertEqual(len(storage.batches), 1)
        self.assertEqual(len(storage.batches[0]), len(SYMBOLS))
        self.assertTrue(all(row["status"] == "FAILED" for row in storage.batches[0]))
        self.assertTrue(all(row["error_details"] == {"category": "collector_error"}
                            for row in storage.batches[0]))
        self.assertNotIn("private database token", json.dumps(storage.batches))

    def test_worker_persists_one_slot_batch_and_carries_last_success_after_restart(self):
        now = datetime(2026, 10, 21, 3, 0, 17, tzinfo=timezone.utc)
        previous_success = "2026-10-20T10:00:00+07:00"

        class Primary:
            def fetch(self, symbols):
                return {"bars": {}, "errors": {"ADVANC": "rate_limit"},
                        "invalid_rows": {}, "batch_error": "rate_limit"}

        class Fallback:
            def fetch_batch(self, symbols):
                raise AssertionError("fallback should not run before its failure threshold")

            def close(self):
                pass

        router = ProviderRouter(Primary(), Fallback(), settings=load_settings(), clock=lambda: now)
        storage = SupabaseStorage("https://example.supabase.co", "service-secret", opener=Mock())
        storage.collection_attempt_rows = Mock(return_value=[{
            "source": "yahoo_chart_1m", "symbol": "ADVANC", "last_success_at": previous_success,
        }])
        storage._request = Mock(return_value=None)

        class StopAfterCycle(Exception):
            pass

        events = []

        def observe(event):
            events.append(event)
            raise StopAfterCycle()

        clock_values = iter((now, now + timedelta(seconds=1)))
        with patch("src.live_fetcher.operations.collect_market.ATTEMPT_JOB_ID", "collector-test"):
            with self.assertRaises(StopAfterCycle):
                run_continuous(
                    storage, calendar=load_calendar(), router=router,
                    settings=load_settings(), clock=lambda: next(clock_values),
                    sleep=lambda _seconds: None, on_event=observe,
                )

        self.assertEqual(storage._request.call_count, 1)
        call = storage._request.call_args
        self.assertEqual(call.args[:2], ("POST", "market_collection_attempts"))
        rows = call.kwargs["rows"]
        by_key = {(row["source"], row["symbol"]): row for row in rows}
        self.assertEqual(len(rows), len(SYMBOLS))
        self.assertEqual(by_key[("yahoo_chart_1m", "ADVANC")]["status"], "FAILED")
        self.assertEqual(by_key[("yahoo_chart_1m", "ADVANC")]["last_success_at"], previous_success)
        self.assertEqual(by_key[("yahoo_chart_1m", "KBANK")]["status"], "SKIPPED")
        self.assertEqual(by_key[("yahoo_chart_1m", "KBANK")]["error_details"], {"category": "provider_cooldown"})
        self.assertEqual(by_key[("yahoo_chart_1m", "ADVANC")]["scheduled_at"],
                         "2026-10-21T03:00:00+00:00")
        self.assertEqual(events[0]["attempt_log_status"], "persisted")

    def test_scheduled_slot_is_floor_aligned_but_not_before_session_open(self):
        now = datetime(2026, 10, 21, 3, 0, 17, tzinfo=timezone.utc)
        thai = ZoneInfo("Asia/Bangkok")
        start = datetime(2026, 10, 21, 9, 55, tzinfo=thai)
        self.assertEqual(_scheduled_slot(now, start, 180), "2026-10-21T03:00:00+00:00")
        start = datetime(2026, 10, 21, 10, 1, tzinfo=thai)
        self.assertEqual(_scheduled_slot(now, start, 180), "2026-10-21T03:01:00+00:00")

    def test_collection_attempts_are_written_as_one_idempotent_batch(self):
        storage = SupabaseStorage("https://example.supabase.co", "service-secret", opener=Mock())
        storage._request = Mock(return_value=None)
        rows = [{"job_id": "collector-prod", "source": "hybrid", "symbol": symbol,
                 "scheduled_at": "2026-10-21T03:00:00+00:00", "started_at": None,
                 "finished_at": None, "last_success_at": None, "status": "NO_ATTEMPT",
                 "records_written": 0, "error_details": {}} for symbol in SYMBOLS]
        storage.upsert_collection_attempts(rows)
        self.assertEqual(storage._request.call_count, 1)
        self.assertEqual(storage._request.call_args.args[:2], ("POST", "market_collection_attempts"))
        self.assertIn(("on_conflict", "job_id,source,symbol,scheduled_at"), storage._request.call_args.kwargs["query"])
        self.assertEqual(len(storage._request.call_args.kwargs["rows"]), len(SYMBOLS))

    def test_latest_success_query_is_source_symbol_scoped_and_skips_nulls(self):
        storage = SupabaseStorage("https://example.supabase.co", "service-secret", opener=Mock())
        storage._request = Mock(return_value=[])
        storage.collection_attempt_rows("collector-prod", source="yahoo_chart_1m",
                                         symbol="ADVANC", limit=1, latest_success=True)
        query = storage._request.call_args.kwargs["query"]
        self.assertIn(("source", "eq.yahoo_chart_1m"), query)
        self.assertIn(("symbol", "eq.ADVANC"), query)
        self.assertIn(("last_success_at", "not.is.null"), query)
        self.assertIn(("order", "last_success_at.desc"), query)
        self.assertIn(("limit", "1"), query)

    def test_cycle_write_counts_only_rows_after_successful_storage_calls(self):
        storage = SupabaseStorage("https://example.supabase.co", "service-secret", opener=Mock())
        storage._request = Mock(return_value=None)
        storage.upsert_observations([{"source": "settrade_web", "symbol": "ADVANC"}])
        storage.upsert_candles([{"source": "settrade_web", "symbol": "ADVANC"}], table="candles_5m")
        self.assertEqual(storage.cycle_write_counts(), {("settrade_web", "ADVANC"): 2})
        storage.reset_cycle_write_counts()
        storage._request.side_effect = StorageError("secret token must not be logged")
        with self.assertRaises(StorageError):
            storage.upsert_observations([{"source": "settrade_web", "symbol": "KBANK"}])
        self.assertEqual(storage.cycle_write_counts(), {})


if __name__ == "__main__":
    unittest.main()
