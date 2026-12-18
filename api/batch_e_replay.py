"""Read-only local retrospective Batch E replay report for the dashboard."""

from __future__ import annotations

import json
from pathlib import Path
from http.server import BaseHTTPRequestHandler

from api._http import send_json

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_REPLAY_DIR = ROOT / "outputs/batch_e/replays"


def read_latest_replay(replay_dir: Path = DEFAULT_REPLAY_DIR) -> tuple[int, dict]:
    """Return the newest valid report; this endpoint never reads or writes a DB."""
    try:
        candidates = sorted(replay_dir.glob("*.json"), key=lambda path: (path.stat().st_mtime_ns, path.name), reverse=True)
        for candidate in candidates:
            try:
                report = json.loads(candidate.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            if (report.get("contract_version") != "cn340-two-round-v1"
                    or report.get("execution_mode") != "REPLAY_EVENT_TIME_ONLY"
                    or not isinstance(report.get("slots"), list)
                    or not isinstance(report.get("metrics"), list)):
                continue
            return 200, report
    except OSError:
        pass
    return 404, {"status": "unavailable", "reason": "No local retrospective replay report is available."}


class handler(BaseHTTPRequestHandler):
    def do_GET(self):
        status, payload = read_latest_replay()
        send_json(self, status, payload)
