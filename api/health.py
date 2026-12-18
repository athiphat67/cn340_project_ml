"""Vercel GET /api/health endpoint."""

from __future__ import annotations

from http.server import BaseHTTPRequestHandler

from src.live_fetcher.operations.runtime import make_storage
from src.live_fetcher.operations.server import build_health

from api._http import send_json


class handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        try:
            payload = build_health(make_storage())
        except Exception:
            send_json(self, 503, {"status": "error", "error": "Database unavailable"})
            return
        send_json(self, 200 if payload.get("database") == "ok" else 503, payload)
