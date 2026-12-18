"""Legacy Vercel prediction endpoint; two-round runtime belongs on the worker."""

from __future__ import annotations

import hmac
import os
from http.server import BaseHTTPRequestHandler

from src.live_fetcher.operations.runtime import run_predict, two_round_runtime_enabled

from api._http import send_json


class handler(BaseHTTPRequestHandler):
    def do_POST(self) -> None:
        supplied = self.headers.get("x-fetch-secret", "")
        expected = os.environ.get("FETCH_ENDPOINT_SECRET", "")
        if not expected or not hmac.compare_digest(supplied, expected):
            send_json(self, 401, {"status": "error", "error": "Unauthorized"})
            return
        try:
            if two_round_runtime_enabled():
                send_json(self, 503, {
                    "status": "disabled",
                    "error": "Two-round predictions require the persistent worker",
                })
                return
            result = run_predict()
        except Exception:
            send_json(self, 500, {"status": "error", "error": "Internal server error"})
            return
        send_json(self, 200 if result.get("status") in {"ok", "degraded"} else 503, result)
