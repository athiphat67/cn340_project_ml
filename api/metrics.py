"""Read-only metrics from eligible live predictions matched to SET closes."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from http.server import BaseHTTPRequestHandler
import math
from urllib.parse import parse_qs, urlsplit
from zoneinfo import ZoneInfo

from api._http import send_json
from src.live_fetcher.operations.runtime import make_storage
from src.live_fetcher.market_data.supabase_storage import StorageError
from src.live_fetcher.prediction.prediction_runner import real_model_accuracy_eligible
from src.live_fetcher.prediction.prediction_schedule import PRIMARY_SYMBOLS
from src.task1.target import close_tick_parity

ACTUAL_SOURCE = "set_web_daily"
SUPPORTED_WINDOWS = {"7", "30", "90"}
TASK1_LABELS = {0: "Even", 1: "Odd"}


def _number(value) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def _audit(row: dict):
    audit = row.get("prediction_audit")
    if isinstance(audit, list):
        return audit[0] if len(audit) == 1 else None
    return audit


def read_metrics(storage, query: dict[str, list[str]], *, today: date | None = None) -> tuple[int, dict]:
    """Return bounded verified-outcome metrics; never turn missing data into zero scores."""
    days = query.get("days", ["30"])[0]
    if days not in SUPPORTED_WINDOWS:
        return 400, {"status": "error", "error": "Invalid metrics window"}
    end = today or datetime.now(ZoneInfo("Asia/Bangkok")).date()
    start = end - timedelta(days=int(days) - 1)
    try:
        storage = storage or make_storage()
        outcomes = []
        for symbol in PRIMARY_SYMBOLS:
            rows = storage.outcome_rows(symbol, limit=500, source=ACTUAL_SOURCE)
            outcomes.extend(row for row in rows if start.isoformat() <= row.get("trade_date", "") <= end.isoformat())
        predictions = storage.prediction_rows(
            target_from=start.isoformat(), target_to=end.isoformat(), limit=500,
            include_audit=True, sort="desc",
        )
    except StorageError:
        return 503, {"status": "unavailable", "reason": "database_unavailable", "groups": []}

    actual_by_key = {
        (row.get("symbol"), row.get("trade_date"), row.get("source")): row
        for row in outcomes if row.get("source") == ACTUAL_SOURCE
    }
    latest_predictions = {}
    for row in predictions:
        slot_key = (row.get("source"), row.get("symbol"), row.get("task"), row.get("prediction_horizon"), row.get("origin_trade_date"), row.get("target_trade_date"), row.get("model_version"))
        revision_key = (int(row.get("revision_no") or 0), row.get("issued_at") or "", row.get("prediction_id") or "")
        if slot_key not in latest_predictions or revision_key > latest_predictions[slot_key][0]:
            latest_predictions[slot_key] = (revision_key, row)

    candidates = []
    for _, row in latest_predictions.values():
        audit = _audit(row)
        if not real_model_accuracy_eligible(row, audit):
            continue
        key = (row.get("symbol"), row.get("target_trade_date"), ACTUAL_SOURCE)
        actual = actual_by_key.get(key)
        if actual is None:
            continue
        task = row.get("task")
        prediction = row.get("prediction_label") if task in {"task1", "task2"} else row.get("prediction_value")
        if task == "task1":
            if prediction not in {"Even", "Odd"}:
                continue
            close = actual.get("close")
            try:
                actual_value = TASK1_LABELS[close_tick_parity(Decimal(str(close)), trade_date=actual.get("trade_date"))]
            except (InvalidOperation, TypeError, ValueError):
                continue
        elif task == "task2":
            if prediction not in {"Up", "Not Up"}:
                continue
            close, previous_close = _number(actual.get("close")), _number(actual.get("previous_close"))
            if close is None or previous_close is None or close <= 0 or previous_close <= 0:
                continue
            actual_value = "Up" if close > previous_close else "Not Up"
        elif task == "task3":
            actual_value = _number(actual.get("close"))
            prediction = _number(prediction)
            if actual_value is None or actual_value <= 0 or prediction is None or prediction <= 0:
                continue
        else:
            continue
        candidates.append((row, actual, prediction, actual_value))

    grouped: dict[tuple, list] = {}
    for (row, actual, prediction, actual_value) in candidates:
        key = (row["task"], row["symbol"], row["prediction_horizon"], row.get("model_version") or "Unknown", row.get("prediction_source") or "Unknown", row["source"], actual.get("source"))
        grouped.setdefault(key, []).append((prediction, actual_value))
    groups = []
    for (task, symbol, horizon, model, prediction_method, input_source, actual_source), samples in sorted(grouped.items()):
        group = {"task": task, "symbol": symbol, "horizon": horizon, "model_version": model,
                 "prediction_method": prediction_method, "input_source": input_source,
                 "actual_source": actual_source, "n": len(samples), "status": "available"}
        if task in {"task1", "task2"}:
            labels = ["Even", "Odd"] if task == "task1" else ["Not Up", "Up"]
            matrix = [[sum(actual == actual_label and prediction == predicted_label for prediction, actual in samples)
                       for predicted_label in labels] for actual_label in labels]
            class_f1 = {}
            for index, label in enumerate(labels):
                true_positive = matrix[index][index]
                false_positive = sum(matrix[row_index][index] for row_index in range(len(labels)) if row_index != index)
                false_negative = sum(matrix[index][column_index] for column_index in range(len(labels)) if column_index != index)
                denominator = 2 * true_positive + false_positive + false_negative
                class_f1[label] = 2 * true_positive / denominator if denominator else None
            defined_f1 = [value for value in class_f1.values() if value is not None]
            group["accuracy"] = sum(matrix[index][index] for index in range(len(labels))) / len(samples)
            group["f1_by_class"] = class_f1
            group["f1_macro"] = sum(defined_f1) / len(labels) if len(defined_f1) == len(labels) else None
            group["support_by_class"] = {label: sum(matrix[index]) for index, label in enumerate(labels)}
            group["confusion_matrix"] = {"labels": labels, "rows_are": "actual", "columns_are": "predicted", "values": matrix}
        else:
            errors = [prediction - actual for prediction, actual in samples]
            group["mae"] = sum(abs(error) for error in errors) / len(errors)
            group["rmse"] = math.sqrt(sum(error * error for error in errors) / len(errors))
        groups.append(group)

    limited = len(predictions) >= 500
    if not outcomes:
        status, reason = "unavailable", "verified_set_closes_unavailable"
    elif not groups:
        status, reason = "unavailable", "no_matched_eligible_predictions"
    elif limited:
        status, reason = "partial", "prediction_history_limit_reached"
    else:
        status, reason = "available", None
    return 200, {"status": status, "reason": reason, "window": {"from": start.isoformat(), "to": end.isoformat(), "days": int(days)},
                 "actual_source": ACTUAL_SOURCE, "eligible_prediction_rule": "LIVE peer model, healthy input, PASS audit, no fallback, on-time deadline",
                 "matched_slots": sum(item["n"] for item in groups), "groups": groups}


class handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        status, payload = read_metrics(None, parse_qs(urlsplit(self.path).query))
        send_json(self, status, payload)
