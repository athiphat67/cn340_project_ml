from __future__ import annotations

from datetime import datetime
import os
import unittest
from unittest.mock import patch
from zoneinfo import ZoneInfo

from src.live_fetcher.operations.runtime import missing_environment
from src.live_fetcher.prediction.prediction_runner import observe_prediction_slots
from src.live_fetcher.prediction.trading_calendar import load_calendar
from src.live_fetcher.operations.worker import tick


THAI = ZoneInfo("Asia/Bangkok")


class WorkerTests(unittest.TestCase):
    def test_worker_does_not_require_http_endpoint_secret(self) -> None:
        with patch.dict(os.environ, {
            "OANOR_SET_API_KEY": "key", "SUPABASE_URL": "https://example.supabase.co",
            "SUPABASE_SERVICE_ROLE_KEY": "role", "FETCH_ENDPOINT_SECRET": "",
        }):
            self.assertEqual(missing_environment(require_endpoint_secret=False), [])
            self.assertIn("FETCH_ENDPOINT_SECRET is missing", missing_environment())

    def test_market_day_fetch_and_prediction_jobs(self) -> None:
        completed: set[str] = set()
        fetched: list[str] = []
        predicted: list[tuple[tuple[str, ...], tuple[str, ...]]] = []

        def fetch():
            fetched.append("fetch")
            return {"status": "ok"}

        def predict(*, horizons, tasks):
            predicted.append((horizons, tasks))
            return {"status": "degraded", "rows_created": 2 * len(tasks), "slots_already_present": 0,
                    "expected_slots": 2 * len(tasks)}

        report = tick(datetime(2026, 9, 28, 15, 56, tzinfo=THAI), completed,
                      fetch=fetch, predict=predict)
        self.assertEqual(report["status"], "ok")
        self.assertEqual(report["fetch_status"], "ok")
        tick(datetime(2026, 9, 28, 15, 56, 5, tzinfo=THAI), completed,
             fetch=fetch, predict=predict)
        self.assertEqual(fetched, ["fetch"])
        self.assertEqual(predicted, [(("intraday",), ("task1",)),
                                     (("intraday",), ("task2",))])
        tick(datetime(2026, 9, 28, 15, 59, tzinfo=THAI), completed,
             fetch=fetch, predict=predict)
        tick(datetime(2026, 9, 28, 17, 0, tzinfo=THAI), completed,
             fetch=fetch, predict=predict)
        self.assertEqual(predicted[-2:], [(("intraday",), ("task3",)),
                                          (("next_day",), ("task1", "task2", "task3"))])

    def test_closed_day_does_not_fetch_or_predict(self) -> None:
        calls: list[str] = []
        report = tick(datetime(2026, 9, 27, 15, 59, tzinfo=THAI), set(),
                      fetch=lambda: calls.append("fetch"),
                      predict=lambda **kwargs: calls.append("predict"))
        self.assertEqual(calls, [])
        self.assertEqual(report["status"], "market_closed")

    def test_worker_exposes_missed_slots_from_later_manifest_without_writing_rows(self) -> None:
        manifest = {
            "target_trade_date": "2026-09-28",
            "expected_slots": 12,
            "observation_only": True,
            "slots": [{"state": "MISSED", "task": "task3", "symbol": "KBANK"}],
        }
        calls = []

        def predict(*, horizons, tasks):
            calls.append((horizons, tasks))
            return {
                "status": "degraded", "rows_created": 6,
                "slots_already_present": 0, "expected_slots": 6,
                "slot_manifest": [manifest],
            }

        report = tick(
            datetime(2026, 9, 28, 17, 0, tzinfo=THAI), set(),
            fetch=lambda: self.fail("fetch must not run after market close"),
            predict=predict,
        )
        self.assertEqual(calls, [(("next_day",), ("task1", "task2", "task3"))])
        self.assertEqual(report["slot_manifest"], [manifest])
        self.assertEqual(report["missed_slots"], manifest["slots"])

    def test_idle_ticks_keep_last_manifest_and_refresh_once_per_minute(self) -> None:
        class EmptyStorage:
            def prediction_rows(self, **kwargs):
                return []

        cached = {}
        completed = {"2026-09-28:next-day"}
        calls = []

        def observe(*, now):
            calls.append(now)
            return observe_prediction_slots(EmptyStorage(), now=now, calendar=load_calendar())

        first = tick(datetime(2026, 9, 28, 17, 0, tzinfo=THAI), completed,
                     predict=lambda **kwargs: self.fail("completed job must not rerun"),
                     fetch=lambda: {"status": "ok"}, observe=observe, manifest_cache=cached)
        self.assertEqual(len(calls), 1)
        self.assertTrue(first["slot_manifest"])
        self.assertTrue(all("slot_manifest_observed_at" in item for item in first["slot_manifest"]))

        second = tick(datetime(2026, 9, 28, 17, 0, 5, tzinfo=THAI), completed,
                      predict=lambda **kwargs: self.fail("completed job must not rerun"),
                      fetch=lambda: {"status": "ok"}, observe=observe,
                      manifest_cache=cached)
        self.assertEqual(second["slot_manifest"], first["slot_manifest"])
        self.assertEqual(len(calls), 1)
        third = tick(datetime(2026, 9, 28, 17, 1, tzinfo=THAI), completed,
                     predict=lambda **kwargs: self.fail("completed job must not rerun"),
                     fetch=lambda: {"status": "ok"}, observe=observe,
                     manifest_cache=cached)
        self.assertEqual(len(calls), 2)
        self.assertEqual(third["slot_manifest"][0]["slot_manifest_observed_at"], "2026-09-28T17:01:00+07:00")

    def test_fresh_observation_replaces_stale_dates_at_day_rollover(self) -> None:
        stale = {"target_trade_date": "2026-09-22", "expected_slots": 12,
                 "slots": [{"state": "MISSED"}],
                 "slot_manifest_observed_at": "2026-09-22T17:00:00+07:00"}
        cache = {"2026-09-22": stale}
        completed = {"2026-09-29:next-day"}
        fresh_dates = ("2026-09-28", "2026-09-29", "2026-09-30")

        def observe(*, now):
            return {"slot_manifest": [
                {"target_trade_date": target, "expected_slots": 12,
                 "slots": [], "slot_manifest_observed_at": now.isoformat()}
                for target in fresh_dates
            ]}

        report = tick(
            datetime(2026, 9, 29, 17, 1, tzinfo=THAI), completed,
            predict=lambda **kwargs: self.fail("completed job must not rerun"),
            fetch=lambda: {"status": "ok"}, observe=observe, manifest_cache=cache,
        )
        self.assertEqual([item["target_trade_date"] for item in report["slot_manifest"]], list(fresh_dates))
        self.assertNotIn("2026-09-22", cache)


if __name__ == "__main__":
    unittest.main()
