from __future__ import annotations

from datetime import datetime
import os
import unittest
from unittest.mock import patch
from zoneinfo import ZoneInfo

from src.live_fetcher.runtime import missing_environment
from src.live_fetcher.worker import tick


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


if __name__ == "__main__":
    unittest.main()
