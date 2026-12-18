from __future__ import annotations

from datetime import UTC, datetime
import json
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit

from api.us_market import read_us_market
from src.live_fetcher.dashboard.catalog import dashboard_capabilities
from src.live_fetcher.operations.server import Application


class Response:
    def __init__(self, payload: dict):
        self.payload = payload

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self):
        return json.dumps(self.payload).encode()


class USMarketTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 10, 16, 20, 5, 30, tzinfo=UTC)
        self.env = {"ALPACA_API_KEY": "test-key", "ALPACA_API_SECRET": "test-secret", "DASHBOARD_US_SYMBOLS": "AAPL,MSFT"}

    def test_missing_credentials_is_explicit_and_never_calls_provider(self):
        status, payload = read_us_market({"symbol": ["AAPL"]}, environ={"DASHBOARD_US_SYMBOLS": "AAPL"}, opener=lambda *_a, **_k: self.fail("unexpected network"), now=self.now)
        self.assertEqual(status, 200)
        self.assertEqual(payload["status"], "unavailable")
        self.assertEqual(payload["reason"], "credentials_required")
        self.assertEqual(payload["bars"], [])

    def test_local_dashboard_route_returns_explicit_unavailable_state(self):
        app = Application(object(), lambda: {}, "secret")
        with patch.dict("os.environ", {"DASHBOARD_US_SYMBOLS": "AAPL"}, clear=True):
            status, content_type, body = app.handle("GET", "/api/us_market?symbol=AAPL", {})
        self.assertEqual((status, content_type), (200, "application/json; charset=utf-8"))
        payload = json.loads(body)
        self.assertEqual(payload["reason"], "credentials_required")
        self.assertEqual(payload["session"], "unknown")

    def test_requests_fixed_iex_endpoint_and_excludes_forming_bar(self):
        captured = {}
        payload = {"bars": [
            {"t": "2026-10-16T20:05:00Z", "o": 11, "h": 12, "l": 10, "c": 11, "v": 5},
            {"t": "2026-10-16T20:04:00Z", "o": 10, "h": 12, "l": 9, "c": 11, "v": 20},
        ]}

        def opener(request, timeout):
            captured["url"] = request.full_url
            captured["headers"] = dict(request.header_items())
            captured["timeout"] = timeout
            return Response(payload)

        status, result = read_us_market({"symbol": ["AAPL"]}, environ=self.env, opener=opener, now=self.now)
        self.assertEqual(status, 200)
        self.assertEqual(result["status"], "available")
        self.assertEqual(len(result["bars"]), 1)
        self.assertEqual(result["bars"][0]["source"], "alpaca_iex")
        self.assertEqual(result["timezone"], "America/New_York")
        self.assertEqual(parse_qs(urlsplit(captured["url"]).query)["feed"], ["iex"])
        self.assertEqual(parse_qs(urlsplit(captured["url"]).query)["timeframe"], ["1Min"])
        self.assertEqual(parse_qs(urlsplit(captured["url"]).query)["sort"], ["desc"])
        self.assertEqual(parse_qs(urlsplit(captured["url"]).query)["adjustment"], ["raw"])
        self.assertEqual(len(parse_qs(urlsplit(captured["url"]).query)["start"]), 1)
        self.assertEqual(captured["timeout"], 8)
        self.assertEqual(captured["headers"]["Apca-api-key-id"], "test-key")
        self.assertEqual(captured["headers"]["Apca-api-secret-key"], "test-secret")
        self.assertNotIn("test-key", json.dumps(result))
        self.assertNotIn("test-secret", json.dumps(result))

    def test_provider_entitlement_error_is_not_reported_as_empty_bars(self):
        def forbidden(*_args, **_kwargs):
            raise HTTPError("https://data.alpaca.markets", 403, "forbidden", {}, None)

        status, result = read_us_market({"symbol": ["AAPL"]}, environ=self.env, opener=forbidden, now=self.now)
        self.assertEqual(status, 502)
        self.assertEqual(result["reason"], "provider_access_denied")

    def test_malformed_duplicate_future_and_invalid_ohlc_are_rejected(self):
        valid = {"t": "2026-10-16T20:04:00Z", "o": 10, "h": 12, "l": 9, "c": 11, "v": 20}
        invalid_bars = [
            [valid, valid],
            [{**valid, "t": "2026-10-16T20:06:00Z"}],
            [{**valid, "o": True}],
            [{**valid, "h": 8}],
            [{**valid, "c": float("nan")}],
            [{**valid, "t": "2026-10-16T20:04:30Z"}],
        ]
        for bars in invalid_bars:
            status, result = read_us_market({"symbol": ["AAPL"]}, environ=self.env, opener=lambda *_a, **_k: Response({"bars": bars}), now=self.now)
            self.assertEqual(status, 502)
            self.assertEqual(result["reason"], "invalid_provider_response")

        status, result = read_us_market({"symbol": ["AAPL"]}, environ=self.env, opener=lambda *_a, **_k: Response({}), now=self.now)
        self.assertEqual(status, 502)
        self.assertEqual(result["reason"], "invalid_provider_response")

    def test_symbol_allowlist_and_catalog_configuration_are_credential_only(self):
        status, result = read_us_market({"symbol": ["MSFT"]}, environ={**self.env, "DASHBOARD_US_SYMBOLS": "AAPL"}, opener=lambda *_a, **_k: self.fail("unexpected network"), now=self.now)
        self.assertEqual(status, 400)
        self.assertEqual(result["reason"], "unsupported_symbol")
        with patch.dict("os.environ", {"DASHBOARD_US_SYMBOLS": "AAPL"}, clear=True):
            catalog = dashboard_capabilities()
        self.assertEqual(catalog["us_market"]["symbols"], ["AAPL"])
        self.assertFalse(catalog["us_market"]["configured"])
        with patch.dict("os.environ", {
            "ALPACA_API_KEY": "catalog-key", "ALPACA_API_SECRET": "catalog-secret",
            "DASHBOARD_US_SYMBOLS": "MSFT,MSFT,invalid/value",
        }, clear=True):
            configured_catalog = dashboard_capabilities()["us_market"]
        self.assertEqual(configured_catalog["symbols"], ["MSFT"])
        self.assertTrue(configured_catalog["configured"])
        self.assertNotIn("catalog-key", json.dumps(configured_catalog))
        self.assertNotIn("catalog-secret", json.dumps(configured_catalog))


if __name__ == "__main__":
    unittest.main()
