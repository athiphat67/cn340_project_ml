"""Read-only Local-First review projection for the protected dashboard."""

from __future__ import annotations

from datetime import date, datetime
from http.server import BaseHTTPRequestHandler
import os
from urllib.parse import parse_qs, urlsplit
from zoneinfo import ZoneInfo

from api._http import send_json
from src.live_fetcher.market_data.supabase_storage import StorageError
from src.live_fetcher import LOCAL_PI_CHART_SYMBOLS, SYMBOLS
from src.live_fetcher.operations.runtime import make_storage
from src.live_fetcher.operations.workbench_evaluation import metrics_xlsx, summarize_payload


def read_review(query: dict[str, list[str]], storage=None):
    market_dates, market_from, market_through = query.get("market_date", []), query.get("market_from", []), query.get("market_through", [])
    symbols, intervals = query.get("symbol", []), query.get("interval", [])
    if market_dates or market_from or market_through or symbols or intervals:
        single_date = len(market_dates) == 1 and not market_from and not market_through
        bounded_range = not market_dates and len(market_from) == len(market_through) == 1
        if len(symbols) != 1 or len(intervals) != 1 or not (single_date or bounded_range):
            return 400, {"status": "error", "error": "Choose one market date or bounded market range, symbol and interval"}
        try:
            end = datetime.now(ZoneInfo("Asia/Bangkok")).date()
            start = date.fromisoformat(market_dates[0]) if market_dates else date.fromisoformat(market_from[0])
            through = start if market_dates else date.fromisoformat(market_through[0])
            if (start.isoformat() != (market_dates or market_from)[0] or through.isoformat() !=
                (market_dates or market_through)[0] or start > through or through > end
                or (through-start).days > 30 or symbols[0] not in SYMBOLS or intervals[0] not in {"1m", "1d"}):
                raise ValueError
            selected_storage = storage or make_storage()
            rows = []
            if symbols[0] in LOCAL_PI_CHART_SYMBOLS:
                for offset in range((through-start).days + 1):
                    day = start.fromordinal(start.toordinal() + offset)
                    rows.extend(selected_storage.local_first_market_bars(day.isoformat(), symbols[0], intervals[0]))
        except ValueError:
            return 400, {"status": "error", "error": "Invalid market chart selection"}
        except StorageError:
            return 503, {"status": "unavailable", "error": "Market chart unavailable"}
        try:
            requested_limit = int(query.get("limit", ["500"])[0])
        except (ValueError, TypeError):
            return 400, {"status": "error", "error": "Invalid market chart limit"}
        if not 1 <= requested_limit <= 500:
            return 400, {"status": "error", "error": "Invalid market chart limit"}
        rows = rows[-requested_limit:]
        return 200, {"status": "ok", "trade_date": through.isoformat(), "symbol": symbols[0],
            "interval": intervals[0], "source": "pi_securities_mt5", "candles": rows,
            "received_at": max((row.get("received_at", "") for row in rows), default=None)}
    start_values, end_values = query.get("from", []), query.get("through", [])
    if len(start_values) != 1 or len(end_values) != 1:
        return 400, {"status": "error", "error": "Choose one bounded date range"}
    try:
        start, end = date.fromisoformat(start_values[0]), date.fromisoformat(end_values[0])
        today = datetime.now(ZoneInfo("Asia/Bangkok")).date()
        if (start.isoformat() != start_values[0] or end.isoformat() != end_values[0]
            or start > end or end > today or (end-start).days > 366):
            raise ValueError
        data = (storage or make_storage()).local_first_review(start.isoformat(), end.isoformat())
    except ValueError:
        return 400, {"status": "error", "error": "Invalid review date range"}
    except StorageError:
        return 503, {"status": "unavailable", "error": "Review data unavailable"}

    summary = summarize_payload(data)
    source_times = [stamp for row in (*data["runs"], *data["attempts"],
        *data["selection_events"], *data["outcomes"]) for stamp in
        (row.get("recorded_at"), row.get("created_at"), row.get("selected_at")) if stamp]
    def timestamp_order(value):
        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()
        except (AttributeError, TypeError, ValueError, OverflowError):
            return float("-inf")
    selected_ids = {row.get("attempt_id") for row in data["selection_events"]}
    attempts = {row.get("attempt_id"): row for row in data["attempts"]}
    runs = {row.get("run_id"): row for row in data["runs"]}
    outcomes_by_slot = {}
    for outcome in data["outcomes"]:
        key = tuple(outcome.get(name) for name in ("trade_date", "round", "task", "symbol"))
        outcomes_by_slot.setdefault(key, []).append(outcome)
    latest_selection = {}
    for event in data["selection_events"]:
        key = tuple(event.get(name) for name in ("trade_date", "round", "task", "symbol"))
        if key not in latest_selection or event.get("revision_no", 0) > latest_selection[key].get("revision_no", 0):
            latest_selection[key] = event
    history = []
    for event in data["selection_events"]:
        attempt = attempts.get(event.get("attempt_id"), {})
        slot, result = attempt.get("slot") or {}, attempt.get("result") or {}
        run = runs.get(attempt.get("run_id"), {})
        related = outcomes_by_slot.get(tuple(event.get(name) for name in
            ("trade_date", "round", "task", "symbol")), [])
        is_current = latest_selection.get(tuple(event.get(name) for name in
            ("trade_date", "round", "task", "symbol"))) is event
        related.sort(key=lambda row: (
            ((row.get("outcome") or {}).get("provenance", {}).get("finality") or
                ("final" if row.get("status") == "READY" else "")) == "final",
            row.get("created_at") or ""), reverse=True)
        actual_row = related[0] if related else {}
        actual_evidence = actual_row.get("outcome") or {}
        actual_provenance = actual_evidence.get("provenance") or {}
        actual_value = actual_evidence.get("actual_value", actual_evidence.get("value_numeric"))
        actual_label = actual_evidence.get("value_label")
        if event.get("task") == "task2" and actual_label not in {"Up", "Not Up"}:
            reference = actual_evidence.get("reference_value")
            if reference is not None and actual_value is not None:
                actual_label = "Up" if float(actual_value) > float(reference) else "Not Up"
        actual = (actual_label if event.get("task") == "task2" else actual_value) if is_current else None
        actual_finality = (actual_provenance.get("finality") or ("final" if actual_row.get("status") == "READY" else "provisional" if actual_row else None)) if is_current and actual_row else None
        history.append({"selection_event_id": event.get("selection_event_id"),
            "revision_no": event.get("revision_no"), "trade_date": event.get("trade_date"),
            "round": event.get("round"), "task": event.get("task"), "symbol": event.get("symbol"),
            "attempt_id": event.get("attempt_id"), "candidate_at": event.get("candidate_at"),
            "candidate_time_source": event.get("candidate_time_source"),
            "recorded_at": event.get("recorded_at"), "mode": run.get("mode"),
            "selection_state": "current" if is_current else "superseded",
            "release_id": slot.get("release_id"), "snapshot_id": slot.get("snapshot_id"),
            "status": attempt.get("status"), "prediction": result.get("output"),
            "actual": actual, "actual_status": actual_row.get("status"), "actual_finality": actual_finality,
            "actual_source": actual_provenance.get("source") or actual_row.get("source"),
            "actual_received_at": actual_provenance.get("received_at") or actual_evidence.get("actual_received_at"),
            "actual_model": result.get("actual_model"), "input_path": result.get("input_path")})
    return 200, {"status": "ok", "updated_at": datetime.now(ZoneInfo("UTC")).isoformat(),
        "range": {"from": start.isoformat(), "through": end.isoformat()},
        "history": history, "outcomes": data["outcomes"],
        "metrics": summary["metrics"], "coverage": summary["coverage"],
        "dashboard": summary["dashboard"],
        "source_updated_at": max(source_times, key=timestamp_order, default=None),
        "source_updated_at": max((stamp for row in (*data["runs"], *data["attempts"],
            *data["selection_events"], *data["outcomes"]) for stamp in
            (row.get("recorded_at"), row.get("candidate_at"), row.get("created_at"), row.get("selected_at"))
            if stamp), default=None),
        "selected_attempt_count": len(selected_ids)}


def export_review(query: dict[str, list[str]], storage=None):
    """Build an XLSX from the same bounded, read-only review projection."""
    status, payload = read_review(query, storage)
    if status != 200:
        return status, payload
    return 200, metrics_xlsx(payload["dashboard"])


class handler(BaseHTTPRequestHandler):
    def do_GET(self):
        query = parse_qs(urlsplit(self.path).query)
        if query.get("format") == ["xlsx"]:
            status, payload = export_review(query)
            if status != 200:
                return send_json(self, status, payload)
            workbook = payload
            self.send_response(200)
            self.send_header("Content-Type", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
            through = query["through"][0]
            self.send_header("Content-Disposition", f'attachment; filename="cn340-metrics-through-{through}.xlsx"')
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Length", str(len(workbook)))
            self.end_headers()
            self.wfile.write(workbook)
            return
        status, payload = read_review(query)
        send_json(self, status, payload)

    def do_POST(self):
        send_json(self, 405, {"status": "error", "error": "Read-only endpoint"})
