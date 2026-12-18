"""Vercel GET /api/capabilities endpoint."""

from __future__ import annotations

from http.server import BaseHTTPRequestHandler

from api._http import send_json
from src.live_fetcher.dashboard.catalog import dashboard_capabilities


class handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        payload=dashboard_capabilities()
        send_json(self, 200, payload)
