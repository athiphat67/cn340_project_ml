"""Read-only prediction ledger for the Vercel dashboard."""

from __future__ import annotations

from datetime import date, datetime
from http.server import BaseHTTPRequestHandler
from urllib.parse import parse_qs, urlsplit

from api._http import send_json
from src.live_fetcher import SOURCE
from src.live_fetcher.manual.mt5_import import MT5_SOURCE
from src.live_fetcher.prediction.prediction_runner import (
    observe_prediction_slots,
    real_model_accuracy_eligible,
)
from src.live_fetcher.operations.runtime import make_storage
from src.live_fetcher.market_data.supabase_storage import StorageError


def read_predictions(storage, query: dict[str, list[str]]) -> tuple[int, dict]:
    selected = query.get("date", [None])[0]
    origin_date = query.get("origin_date", [None])[0]
    source = query.get("source", [None])[0] or None
    try:
        if selected is not None:
            date.fromisoformat(selected)
        if origin_date is not None:
            date.fromisoformat(origin_date)
        if source is not None and source not in {SOURCE, MT5_SOURCE}:
            return 400, {"status": "error", "error": "Invalid prediction source"}
        storage = storage or make_storage()
        rows = storage.prediction_rows(
            target_trade_date=selected, origin_trade_date=origin_date,
            source=source, limit=500, include_audit=True,
        )
    except (ValueError, TypeError):
        return 400, {"status": "error", "error": "Invalid prediction date"}
    except StorageError:
        return 503, {"status": "error", "error": "Database unavailable"}

    latest: dict[tuple[str, str, str, str, str | None, str], dict] = {}
    for row in rows:
        key = (
            row.get("source", SOURCE), row["task"], row["prediction_horizon"],
            row["symbol"], row.get("origin_trade_date"), row["target_trade_date"],
        )
        current = latest.get(key)
        if current is None or (
            int(row.get("revision_no", 0)), row.get("issued_at", "")
        ) > (
            int(current.get("revision_no", 0)), current.get("issued_at", "")
        ):
            latest[key] = row
    results = []
    for row in latest.values():
        result = dict(row)
        audit = result.get("prediction_audit")
        if isinstance(audit, list):
            audit = audit[0] if len(audit) == 1 else None
        result["prediction_audit"] = audit
        result["prediction_type"] = row["prediction_horizon"]
        result["feature_cutoff"] = row["feature_cutoff_at"]
        result["generated_at"] = row["issued_at"]
        try:
            result["persisted_before_deadline"] = (
                datetime.fromisoformat(row["created_at"].replace("Z", "+00:00"))
                < datetime.fromisoformat(row["deadline_at"].replace("Z", "+00:00"))
            ) if row.get("created_at") and row.get("deadline_at") else None
        except (AttributeError, TypeError, ValueError):
            result["persisted_before_deadline"] = None
        result["display_kind"] = (
            row.get("status") if row.get("status") in {"BLOCKED", "FAILED"} else {
                "peer_model": "REAL_MODEL",
                "baseline": "BASELINE",
                "fallback": "FALLBACK",
            }.get(row.get("prediction_source"), "UNKNOWN")
        )
        result["real_model_accuracy_eligible"] = real_model_accuracy_eligible(row, audit)
        results.append(result)

    sources = [source] if source else [SOURCE]
    manifests = []
    manifest_times = []
    manifest_notes = []
    for input_source in sources:
        try:
            observed = observe_prediction_slots(storage, input_source=input_source)
            manifests.extend({
                **manifest,
                "source": input_source,
                "schedule_applicable": input_source == SOURCE,
            } for manifest in observed.get("slot_manifest", []))
            if observed.get("slot_manifest_observed_at"):
                manifest_times.append(observed["slot_manifest_observed_at"])
            manifest_notes.extend(observed.get("slot_manifest_notes", []))
        except Exception as error:
            manifest_notes.append(f"{input_source}: {type(error).__name__}")
    return 200, {
        "status": "ok", "predictions": results,
        "slot_manifest_observed_at": max(manifest_times, default=None),
        "slot_manifest": manifests,
        "slot_manifest_notes": manifest_notes,
    }


class handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        status, payload = read_predictions(None, parse_qs(urlsplit(self.path).query))
        send_json(self, status, payload)
