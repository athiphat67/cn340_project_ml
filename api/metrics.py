"""Read-only metrics from eligible live predictions matched to SET closes."""

from __future__ import annotations

from datetime import date, datetime, timedelta
import math
from http.server import BaseHTTPRequestHandler
from urllib.parse import parse_qs, urlsplit
from zoneinfo import ZoneInfo

from api._http import send_json
from src.live_fetcher.operations.runtime import make_storage
from src.live_fetcher.market_data.supabase_storage import IncompleteStorageRead, StorageError
from src.live_fetcher.prediction.prediction_schedule import PRIMARY_SYMBOLS
from src.live_fetcher.dashboard.evaluation import ACTUAL_SOURCE, evaluate
from src.live_fetcher.dashboard.round_evaluation import evaluate_rounds
from src.live_fetcher.prediction.prediction_schedule import load_round_policy

SUPPORTED_WINDOWS = {"7", "30", "90"}
DETAIL_PAGE_SIZE_DEFAULT = 100
DETAIL_PAGE_SIZE_MAX = 500


def _window(query: dict[str, list[str]], today: date) -> tuple[date | None, date, dict] | None:
    days_values = query.get("days", [])
    start_values = query.get("from", [])
    end_values = query.get("to", [])
    if any(values and len(values) != 1 for values in (days_values, start_values, end_values)):
        return None
    if days_values and (start_values or end_values):
        return None
    if start_values or end_values:
        if not start_values or not end_values:
            return None
        try:
            start_text, end_text = start_values[0], end_values[0]
            start, end = date.fromisoformat(start_text), date.fromisoformat(end_text)
        except ValueError:
            return None
        if start.isoformat() != start_text or end.isoformat() != end_text:
            return None
        if start > end or end > today:
            return None
        return start, end, {"from": start.isoformat(), "to": end.isoformat(), "mode": "custom", "days": None}
    if days_values:
        days = days_values[0]
        if days not in SUPPORTED_WINDOWS:
            return None
        count = int(days)
        start = today - timedelta(days=count - 1)
        return start, today, {"from": start.isoformat(), "to": today.isoformat(), "mode": "rolling", "days": count}
    return None, today, {"from": None, "to": today.isoformat(), "mode": "all_time", "days": None}


def read_metrics(storage, query: dict[str, list[str]], *, today: date | None = None) -> tuple[int, dict]:
    """Return metrics only after all prediction and actual pages have been verified complete."""
    as_of = today or datetime.now(ZoneInfo("Asia/Bangkok")).date()
    contract_values = query.get("contract_version", [])
    if contract_values:
        policy = load_round_policy()
        if len(contract_values) != 1 or contract_values[0] != policy.contract_version:
            return 400, {"status": "error", "error": "Unsupported contract version"}
        return _read_round_metrics(storage, query, today=as_of)
    selected_window = _window(query, as_of)
    if selected_window is None:
        return 400, {"status": "error", "error": "Invalid metrics window"}
    try:
        page = _single_int(query, "page", 1, minimum=1)
        page_size = _single_int(query, "page_size", DETAIL_PAGE_SIZE_DEFAULT, minimum=1)
    except ValueError:
        return 400, {"status": "error", "error": "Invalid detail pagination"}
    if page_size > DETAIL_PAGE_SIZE_MAX:
        return 400, {"status": "error", "error": "Invalid detail pagination"}
    start, end, window = selected_window
    start_text = start.isoformat() if start else None
    end_text = end.isoformat()
    try:
        storage = storage or make_storage()
        outcomes = []
        for symbol in PRIMARY_SYMBOLS:
            outcomes.extend(storage.complete_outcome_rows(
                symbol, source=ACTUAL_SOURCE, trade_from=start_text, trade_to=end_text,
            ))
        # Read raw revisions before date filtering so a bad stored target cannot hide the canonical original.
        predictions = storage.complete_prediction_rows(target_from=None, target_to=None)
    except IncompleteStorageRead:
        return 200, {
            "status": "incomplete", "reason": "history_read_incomplete", "complete": False,
            "window": window, "groups": [], "matched_slots": 0,
        }
    except StorageError:
        return 503, {
            "status": "unavailable", "reason": "database_unavailable", "complete": False,
            "window": window, "groups": [], "matched_slots": 0,
        }

    try:
        evaluation = evaluate(predictions, outcomes, start=start, end=end, query=query, as_of=as_of)
    except ValueError:
        return 400, {"status": "error", "error": "Invalid metrics filter"}
    groups = evaluation["groups"]
    ledger = sorted(evaluation["canonical_slots"], key=lambda row: (
        row.get("target_trade_date") or "", *(str(part) for part in row.get("slot", ()))
    ))
    detail_total = len(ledger)
    page_count = math.ceil(detail_total / page_size) if detail_total else 0
    start_index = (page - 1) * page_size
    detail_rows = [{key: value for key, value in row.items() if key != "slot"} | {
        "source": row["slot"][0], "task": row["slot"][1], "horizon": row["slot"][2],
        "symbol": row["slot"][3], "origin_trade_date": row["slot"][4].isoformat(),
    } for row in ledger[start_index:start_index + page_size]]
    detail_page = {"page": page, "page_size": page_size, "total": detail_total,
                   "pages": page_count, "has_more": start_index + page_size < detail_total,
                   "rows": detail_rows}
    filter_options = {
        "tasks": ["task2", "task3"], "symbols": list(PRIMARY_SYMBOLS),
        "horizons": ["intraday", "next_day"], "scopes": ["model", "system"],
        **evaluation["available_filters"],
    }

    if not outcomes:
        status, reason = "unavailable", "verified_set_closes_unavailable"
    elif not groups:
        status, reason = "unavailable", "no_matched_eligible_predictions"
    else:
        status, reason = "available", None
    return 200, {"status": status, "reason": reason, "complete": True, "window": window,
                 "actual_source": ACTUAL_SOURCE, "eligible_prediction_rule": "healthy peer uses real_model_accuracy_eligible; degraded/fallback populations add independent audited gates",
                 "population_label": evaluation["population_label"], "scope": query.get("scope", ["model"])[0],
                 "scored_counts": evaluation["scored_counts"], "excluded": evaluation["excluded"],
                 "diagnostic_cells": evaluation["diagnostic_cells"],
                 "diagnostic_marginals": evaluation["diagnostic_marginals"],
                 "outside_scope": evaluation["outside_scope"],
                 "closed_recorded_slots": evaluation["closed_recorded_slots"],
                 "actual_closed_slots": evaluation["actual_closed_slots"],
                 "actual_coverage": evaluation["actual_coverage"],
                 "evaluation_coverage": evaluation["evaluation_coverage"],
                 "scored_slots": evaluation["scored_slots"],
                 "matched_slots": evaluation["matched_slots"], "groups": groups,
                 "comparisons": evaluation["comparisons"],
                 "detail_scored_total": evaluation["matched_slots"],
                 "detail_ledger_total": detail_total, "detail_pagination": detail_page,
                 "read_counts": {"prediction_rows": len(predictions), "outcome_rows": len(outcomes)},
                 "unresolved_record_count": evaluation["unresolved_record_count"],
                 "unresolved_reasons": evaluation["unresolved_reasons"],
                 "unresolved_record_scope": "all_complete_raw_prediction_history",
                 "coverage_identity_complete": evaluation["coverage_identity_complete"],
                 "coverage_identity_scope": "all_complete_raw_prediction_history",
                 "coverage_identity_limitation": None if evaluation["coverage_identity_complete"] else
                    "Some raw prediction records lack a trustworthy supported slot identity and are not in the closed-slot denominator.",
                 "persistence_evidence": "on_time_persisted_record_only",
                 "delivery_verified": False,
                 "filter_options": filter_options}


def _read_round_metrics(storage, query: dict[str, list[str]], *, today: date) -> tuple[int, dict]:
    """Round-specific metrics never join against legacy daily outcomes."""
    selected_window = _window(query, today)
    if selected_window is None:
        return 400, {"status": "error", "error": "Invalid metrics window"}
    start, end, window = selected_window
    def one(name: str):
        values = query.get(name, [])
        if len(values) > 1:
            raise ValueError
        return values[0] if values else None
    try:
        symbol, task, round_name = one("symbol"), one("task"), one("round")
        if symbol not in (None, "ADVANC", "KBANK") or task not in (None, "task2", "task3") or round_name not in (None, "morning", "afternoon"):
            raise ValueError
        storage = storage or make_storage()
        policy = load_round_policy()
        filters = dict(contract_version=policy.contract_version,
                       trade_from=start.isoformat() if start else None,
                       trade_to=end.isoformat(), symbol=symbol, task=task, round_name=round_name)
        attempts = storage.complete_prediction_round_read(storage.prediction_round_attempts,
            identity=lambda row: row.get("attempt_id"), **filters)
        outcomes = storage.complete_prediction_round_read(storage.prediction_round_outcomes,
            identity=lambda row: (row.get("contract_version"), row.get("trade_date"), row.get("symbol"), row.get("task"), row.get("round")),
            **filters)
        evaluation = evaluate_rounds(attempts, outcomes, start=start, end=end,
                                     symbol=symbol, task=task, round_name=round_name, policy=policy)
    except ValueError:
        return 400, {"status": "error", "error": "Invalid round metrics filter"}
    except IncompleteStorageRead:
        return 200, {"status": "incomplete", "reason": "history_read_incomplete", "complete": False,
                     "contract_version": load_round_policy().contract_version, "window": window,
                     "groups": [], "coverage": []}
    except StorageError:
        return 503, {"status": "unavailable", "reason": "database_unavailable", "complete": False,
                     "contract_version": load_round_policy().contract_version, "window": window,
                     "groups": [], "coverage": []}
    has_rows = bool(attempts or outcomes)
    return 200, {"status": "available" if evaluation["groups"] else "unavailable",
                 "reason": None if evaluation["groups"] else
                    ("no_final_round_outcomes" if not outcomes else "no_matched_round_predictions"),
                 "complete": True, "contract_version": evaluation["contract_version"],
                 "window": window, "round_aware": True,
                 "persistence_evidence": "on_time_recorded_output_and_final_outcome",
                 "groups": evaluation["groups"], "coverage": evaluation["coverage"],
                 "excluded": evaluation["excluded"], "invalid_outcomes": evaluation["invalid_outcomes"],
                 "attempt_count": len(attempts), "outcome_count": len(outcomes),
                 "data_present": has_rows}


def _single_int(query: dict[str, list[str]], key: str, default: int, *, minimum: int) -> int:
    values = query.get(key, [])
    if len(values) > 1:
        raise ValueError("duplicate pagination parameter")
    if not values:
        return default
    value = values[0]
    if not isinstance(value, str) or not value.isdigit():
        raise ValueError("invalid pagination parameter")
    parsed = int(value)
    if parsed < minimum:
        raise ValueError("invalid pagination parameter")
    return parsed


class handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        status, payload = read_metrics(None, parse_qs(urlsplit(self.path).query))
        send_json(self, status, payload)
