"""Authenticated Supabase Cron entry point for the free Vercel deployment."""

from __future__ import annotations

from datetime import UTC, datetime
import hmac
from http.server import BaseHTTPRequestHandler
import os

from api._http import send_json
from src.live_fetcher.operations.worker import tick


class handler(BaseHTTPRequestHandler):
    def do_POST(self) -> None:
        supplied = self.headers.get("x-fetch-secret", "")
        expected = os.environ.get("FETCH_ENDPOINT_SECRET", "")
        if not expected or not hmac.compare_digest(supplied, expected):
            send_json(self, 401, {"status": "error", "error": "Unauthorized"})
            return
        try:
            result = tick(datetime.now(UTC), set())
        except Exception:
            send_json(self, 503, {"status": "error", "error": "Clock invocation failed"})
            return
        send_json(self, 503 if result["status"] == "error" else 200, result)
