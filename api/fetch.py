"""Retired market-data endpoint; collection now runs through the Settrade worker."""

from __future__ import annotations

from http.server import BaseHTTPRequestHandler

from api._http import send_json


class handler(BaseHTTPRequestHandler):
    def do_POST(self) -> None:
        send_json(self, 410, {
            "status": "disabled",
            "error": "Market-data collection runs through the Settrade browser worker",
        })
