"""Read-only prediction ledger for the Vercel dashboard."""

from __future__ import annotations

from datetime import date, datetime
from http.server import BaseHTTPRequestHandler
from urllib.parse import parse_qs, urlsplit

from api._http import send_json
from src.live_fetcher.runtime import make_storage
from src.live_fetcher.supabase_storage import StorageError


class handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        selected = parse_qs(urlsplit(self.path).query).get("date", [None])[0]
        try:
            if selected is not None:
                date.fromisoformat(selected)
            rows = make_storage().prediction_rows(
                target_trade_date=selected, limit=120, include_audit=True,
            )
        except (ValueError, TypeError):
            send_json(self, 400, {"status": "error", "error": "Invalid prediction date"})
            return
        except StorageError:
            send_json(self, 503, {"status": "error", "error": "Database unavailable"})
            return

        latest: dict[tuple[str, str, str, str], dict] = {}
        for row in rows:
            key = (row["symbol"], row["task"], row["target_trade_date"], row["prediction_horizon"])
            current = latest.get(key)
            if current is None or int(row["revision_no"]) > int(current["revision_no"]):
                latest[key] = row
        results = []
        for row in latest.values():
            result = dict(row)
            result["prediction_type"] = row["prediction_horizon"]
            result["feature_cutoff"] = row["feature_cutoff_at"]
            result["generated_at"] = row["issued_at"]
            result["persisted_before_deadline"] = bool(
                row.get("created_at") and
                datetime.fromisoformat(row["created_at"].replace("Z", "+00:00"))
                < datetime.fromisoformat(row["deadline_at"].replace("Z", "+00:00"))
            )
            results.append(result)
        send_json(self, 200, {"status": "ok", "predictions": results})
