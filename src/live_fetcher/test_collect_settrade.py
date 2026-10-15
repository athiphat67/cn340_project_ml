from __future__ import annotations

from datetime import UTC, date, datetime
import unittest

from src.live_fetcher.operations.collect_settrade import run_session
from src.live_fetcher.prediction.trading_calendar import SetTradingCalendar


class CollectorWorkerTests(unittest.TestCase):
    def setUp(self):
        self.source = type("Source", (), {"source_id": "settrade_web"})()
        self.storage = object()
        self.calendar = SetTradingCalendar("SET", "Asia/Bangkok", "test", {2026: frozenset()})

    def test_worker_stops_session_after_block_without_fallback(self):
        calls = []

        def fetch(source, storage, *, clock):
            calls.append((source.source_id, storage))
            return {"status": "error", "batch_id": "batch", "symbols": {},
                    "recovery": {"error_category": "blocked"}}

        now = datetime(2026, 9, 29, 2, 30, tzinfo=UTC)
        result = run_session("morning", self.source, self.storage, calendar=self.calendar,
                             clock=lambda: now, sleep=lambda _seconds: None, fetch=fetch)
        self.assertEqual(result["status"], "stopped_on_source_error")
        self.assertEqual(result["error_category"], "blocked")
        self.assertEqual(calls, [("settrade_web", self.storage)])

    def test_worker_stops_after_partial_batch_latches_block(self):
        self.source.circuit_reason = "blocked"
        self.source.last_symbol_errors = {"KBANK": {"category": "blocked", "message": "HTTP 429"}}
        calls = []

        def fetch(source, _storage, *, clock):
            calls.append(source.source_id)
            return {"status": "partial", "symbols": {"ADVANC": {"status": "OK"}, "KBANK": {"status": "NO_DATA"}},
                    "recovery": {}}

        now = datetime(2026, 9, 29, 2, 30, tzinfo=UTC)
        result = run_session("morning", self.source, self.storage, calendar=self.calendar,
                             clock=lambda: now, sleep=lambda _seconds: None, fetch=fetch)
        self.assertEqual(result["status"], "stopped_on_source_error")
        self.assertEqual(result["error_category"], "blocked")
        self.assertEqual(calls, ["settrade_web"])

    def test_worker_skips_non_trading_day_without_fetching(self):
        calls = []
        holiday = SetTradingCalendar("SET", "Asia/Bangkok", "test", {2026: frozenset({date(2026, 9, 29)})})
        now = datetime(2026, 9, 29, 2, 30, tzinfo=UTC)
        result = run_session("morning", self.source, self.storage, calendar=holiday,
                             clock=lambda: now, fetch=lambda *_args, **_kwargs: calls.append(True))
        self.assertEqual(result["status"], "market_closed")
        self.assertEqual(calls, [])


if __name__ == "__main__":
    unittest.main()
