import json
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from api.candles import read_candles
from src.live_fetcher.operations import server
from src.live_fetcher.operations.server import Application


def _app():
    return Application(object(), None, "fetch-secret")


class HandlerOsScopeTests(unittest.TestCase):
    def test_one_click_get_does_not_raise_os_error(self):
        from src.live_fetcher.operations import workbench
        with mock.patch.object(workbench, "read_one_click", return_value=[]), \
             mock.patch.object(workbench, "read_local_deliveries", return_value=[]):
            status, _, body = _app().handle("GET", "/api/workbench/one-click?date=2026-12-09", {})
        self.assertEqual(status, 200, body)
        self.assertIn("hosted_writes_enabled", json.loads(body))

    def test_sync_get_does_not_raise_os_error(self):
        from src.live_fetcher.operations import workbench_sync
        with mock.patch.object(workbench_sync, "read", return_value=[]):
            status, _, body = _app().handle("GET", "/api/workbench/sync?date=2026-12-09", {})
        self.assertEqual(status, 200, body)
        self.assertIn("hosted_write_enabled", json.loads(body))


class V2RouteTests(unittest.TestCase):
    def test_v2_serves_html(self):
        with tempfile.TemporaryDirectory() as folder:
            page = Path(folder) / "index.html"
            page.write_text("<!doctype html><title>v2</title>")
            with mock.patch.object(server, "V2_INDEX_PATH", page):
                status, content_type, body = _app().handle("GET", "/", {})
        self.assertEqual((status, content_type), (200, "text/html; charset=utf-8"))
        self.assertIn(b"<title>v2</title>", body)

    def test_v2_missing_file_is_503(self):
        with mock.patch.object(server, "V2_INDEX_PATH", Path("/nonexistent/index.html")):
            status, _, _ = _app().handle("GET", "/", {})
        self.assertEqual(status, 503)


class YahooOnlyCandleTests(unittest.TestCase):
    def test_yahoo_only_day_reports_yahoo_source(self):
        record = {"symbol": "ADVANC", "source": "yahoo_chart_1m", "trade_date": "2026-12-11",
                  "event_start": "2026-12-11T03:00:00+00:00", "event_end": "2026-12-11T03:01:00+00:00",
                  "received_at": "2026-12-11T09:00:00+00:00", "ingested_at": "2026-12-11T09:00:01+00:00",
                  "complete": True, "quality": "ok",
                  "fields": {"open": 1.0, "high": 2.0, "low": 0.5, "close": 1.5, "volume": 10.0}}

        class Storage:
            def pi_mt5_bars(self, *args, **kwargs):
                return []

            def read_bars(self, symbols, interval, window, received_by, *, source):
                return SimpleNamespace(records=(record,) if source == "yahoo_chart_1m" else ())

        status, payload = read_candles(Storage(), {"symbol": ["ADVANC"], "interval": ["1m"], "date": ["2026-12-11"]},
                                       now=datetime(2026, 12, 12, tzinfo=UTC), local_pi=True)
        self.assertEqual(status, 200)
        self.assertEqual(payload["source"], "yahoo_chart_1m")
        self.assertEqual(len(payload["candles"]), 1)
        self.assertEqual(payload["candles"][0]["source"], "yahoo_chart_1m")
        self.assertEqual(payload["candles"][0]["close"], 1.5)
