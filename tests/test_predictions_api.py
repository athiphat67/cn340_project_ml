from __future__ import annotations

import unittest
from unittest.mock import patch

from api.predictions import handler


class PredictionsApiTests(unittest.TestCase):
    def test_latest_revision_and_delivery_time(self) -> None:
        class Storage:
            def prediction_rows(self, **_kwargs):
                base = {
                    "symbol": "ADVANC", "task": "task1",
                    "target_trade_date": "2026-09-28", "prediction_horizon": "intraday",
                    "issued_at": "2026-09-28T15:59:00+07:00",
                    "feature_cutoff_at": "2026-09-28T15:45:00+07:00",
                    "deadline_at": "2026-09-28T16:00:00+07:00",
                }
                return [
                    {**base, "revision_no": 0, "created_at": "2026-09-28T15:59:20+07:00"},
                    {**base, "revision_no": 1, "created_at": "2026-09-28T16:00:02+07:00"},
                ]

        request = object.__new__(handler)
        request.path = "/api/predictions?date=2026-09-28"
        with patch("api.predictions.make_storage", return_value=Storage()), \
                patch("api.predictions.send_json") as send:
            request.do_GET()
        status, payload = send.call_args.args[1:]
        self.assertEqual(status, 200)
        self.assertEqual(len(payload["predictions"]), 1)
        self.assertEqual(payload["predictions"][0]["revision_no"], 1)
        self.assertFalse(payload["predictions"][0]["persisted_before_deadline"])
        self.assertEqual(payload["predictions"][0]["prediction_type"], "intraday")


if __name__ == "__main__":
    unittest.main()
