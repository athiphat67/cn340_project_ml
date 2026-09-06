from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from deployment_test.src.fetch_test import _fallback_record, _record_base, run_probe
from deployment_test.src.storage import save_last_good


class FetchFallbackTests(unittest.TestCase):
    def test_uses_last_good_only_when_cache_exists(self) -> None:
        record = _record_base("ADVANC", datetime.now(UTC))
        with tempfile.TemporaryDirectory() as temporary:
            cache = Path(temporary)
            failed = _fallback_record(record.copy(), cache, "timeout")
            self.assertEqual(failed["status"], "FAILED")
            save_last_good(
                cache,
                "ADVANC",
                {
                    "latest_complete_bar_end": "2026-09-01T10:10:00+07:00",
                    "candles": [{"bar_end": "2026-09-01T10:10:00+07:00"}],
                },
            )
            recovered = _fallback_record(record.copy(), cache, "timeout")
            self.assertEqual(recovered["status"], "FALLBACK")
            self.assertTrue(recovered["fallback_used"])

    def test_observation_only_cache_is_not_valid_10m_fallback(self) -> None:
        record = _record_base("ADVANC", datetime.now(UTC))
        with tempfile.TemporaryDirectory() as temporary:
            cache = Path(temporary)
            save_last_good(cache, "ADVANC", {"latest_data_time": "2026-09-01T10:05:00+07:00", "candles": []})
            failed = _fallback_record(record, cache, "timeout")
            self.assertEqual(failed["status"], "FAILED")
            self.assertFalse(failed["fallback_used"])

    def test_probe_stops_when_preflight_is_not_clean(self) -> None:
        config = {"symbols": ["ADVANC"], "probe": {"repeat_interval_seconds": 0}}
        blocked = [{"symbol": "ADVANC", "status": "UNSUPPORTED_ENTITLEMENT"}]
        with patch("deployment_test.src.fetch_test.build_client", return_value=object()), patch(
            "deployment_test.src.fetch_test.preflight", return_value=blocked
        ), patch("deployment_test.src.fetch_test.probe_batch") as probe_batch:
            records = run_probe(config, repeats=1, force_failure=False)
        self.assertEqual(records, blocked)
        probe_batch.assert_not_called()


if __name__ == "__main__":
    unittest.main()
