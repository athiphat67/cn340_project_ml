from __future__ import annotations

import os
import unittest
from unittest.mock import patch

from api.clock import handler


class ClockApiTests(unittest.TestCase):
    def test_requires_secret_and_reports_job_failure(self) -> None:
        request = object.__new__(handler)
        request.headers = {"x-fetch-secret": "wrong"}
        with patch.dict(os.environ, {"FETCH_ENDPOINT_SECRET": "valid"}), \
                patch("api.clock.send_json") as send, patch("api.clock.tick") as tick:
            request.do_POST()
        self.assertEqual(send.call_args.args[1], 401)
        tick.assert_not_called()

        request.headers = {"x-fetch-secret": "valid"}
        with patch.dict(os.environ, {"FETCH_ENDPOINT_SECRET": "valid"}), \
                patch("api.clock.send_json") as send, \
                patch("api.clock.tick", return_value={"status": "error"}):
            request.do_POST()
        self.assertEqual(send.call_args.args[1], 503)


if __name__ == "__main__":
    unittest.main()
