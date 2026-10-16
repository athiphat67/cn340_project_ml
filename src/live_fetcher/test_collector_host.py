from __future__ import annotations

import json
import threading
import unittest
from unittest.mock import Mock
from urllib.error import HTTPError
from urllib.request import urlopen

from src.live_fetcher.market_data.supabase_storage import StorageError
from src.live_fetcher.operations.collector_host import CollectorStatus, check_storage, make_server, run_worker


class CollectorHostTests(unittest.TestCase):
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
        with self.assertLogs(level="ERROR") as logs:
            run_worker(status, object(), calendar=object(), run=Mock(side_effect=ValueError("private-fixture")))
        self.assertEqual(status.snapshot()["state"], "error")
        self.assertNotIn("private-fixture", " ".join(logs.output))

    def test_readiness_checks_only_schema_access_and_reports_missing_history(self):
        storage = Mock()
        storage._request.side_effect = [[], [], [], [], StorageError("fixture")]
        result = check_storage(storage)
        self.assertFalse(result["ready"])
        self.assertEqual(result["tables"]["daily_market_history"], "unavailable")
        self.assertTrue(all(call.args[0] == "GET" for call in storage._request.call_args_list))
        self.assertTrue(all(("limit", "0") in call.kwargs["query"] for call in storage._request.call_args_list))


if __name__ == "__main__":
    unittest.main()
