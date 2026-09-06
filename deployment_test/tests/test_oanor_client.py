from __future__ import annotations

import json
import unittest
from urllib.parse import parse_qs, urlparse

from deployment_test.src.oanor_client import OanorDataError, OanorSETClient


class FakeResponse:
    def __init__(self, payload: dict) -> None:
        self.payload = payload

    def __enter__(self) -> "FakeResponse":
        return self

    def __exit__(self, *_: object) -> None:
        return None

    def read(self) -> bytes:
        return json.dumps(self.payload).encode("utf-8")


class OanorClientTests(unittest.TestCase):
    def test_fetch_quotes_uses_codes_and_normalizes_snapshot(self) -> None:
        requests = []
        payload = {
            "data": {"quotes": [{"ticker": "ADVANC", "price": 200, "volume": 123}]},
            "meta": {"timestamp": "2026-09-02T03:00:00Z"},
            "success": True,
        }
        client = OanorSETClient(
            "oanor_test_key",
            "https://example.invalid/set-api",
            1,
            opener=lambda request, **kwargs: (requests.append((request, kwargs)) or FakeResponse(payload)),
        )
        result = client.fetch_quotes(["ADVANC", "KBANK"])
        self.assertEqual(parse_qs(urlparse(requests[0][0].full_url).query)["codes"], ["ADVANC,KBANK"])
        self.assertEqual(requests[0][0].get_header("X-oanor-key"), "oanor_test_key")
        self.assertEqual(result.payload["data"][0]["symbol"], "ADVANC")
        self.assertEqual(result.payload["data"][0]["last"], 200)
        self.assertEqual(result.raw_payload, payload)

    def test_subscription_error_is_explicit(self) -> None:
        client = OanorSETClient(
            "oanor_test_key",
            "https://example.invalid/set-api",
            1,
            opener=lambda *_args, **_kwargs: FakeResponse(
                {"success": False, "error": "subscription_required"}
            ),
        )
        with self.assertRaisesRegex(OanorDataError, "subscription is required"):
            client.fetch_quotes(["ADVANC"])


if __name__ == "__main__":
    unittest.main()
