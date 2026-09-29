"""Vercel POST /api/fetch endpoint for the external scheduler."""

from __future__ import annotations

import hmac
import os
from http.server import BaseHTTPRequestHandler

from src.live_fetcher.operations.runtime import run_fetch

from api._http import send_json


class handler(BaseHTTPRequestHandler):
    def do_POST(self) -> None:
        supplied = self.headers.get("x-fetch-secret", "")
        expected = os.environ.get("FETCH_ENDPOINT_SECRET", "")
        if not expected or not hmac.compare_digest(supplied, expected):
            send_json(self, 401, {"status": "error", "error": "Unauthorized"})
            return
        try:
            result = run_fetch()
        except Exception:
            send_json(self, 500, {"status": "error", "error": "Internal server error"})
            return
        send_json(self, 502 if result.get("status") == "error" else 200, result)
