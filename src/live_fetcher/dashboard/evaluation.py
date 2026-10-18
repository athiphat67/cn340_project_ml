"""Normalize, canonicalize, and score stored live prediction outputs."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal, InvalidOperation, localcontext
import math
import re
from typing import Any
from zoneinfo import ZoneInfo

from src.live_fetcher.prediction.prediction_schedule import PRIMARY_SYMBOLS, slot_for
from src.live_fetcher.prediction.prediction_runner import real_model_accuracy_eligible
from src.live_fetcher.prediction.trading_calendar import CalendarError, SetTradingCalendar, load_calendar
from src.live_fetcher.manual.mt5_import import MT5_SOURCE
from src.task1.target import close_tick_parity

ACTUAL_SOURCE = "set_web_daily"
TASK1_LABELS = {0: "Even", 1: "Odd"}
THAI = ZoneInfo("Asia/Bangkok")


def _date(value: Any) -> date | None:
    if isinstance(value, date) and not isinstance(value, datetime):
        return value
    if not isinstance(value, str):
        return None
    try:
        parsed = date.fromisoformat(value)
    except ValueError:
        return None
    return parsed if parsed.isoformat() == value else None


def _moment(value: Any) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None and parsed.utcoffset() is not None else None


def _decimal(value: Any) -> Decimal | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        result = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return None
    return result if result.is_finite() else None


def _audit(row: dict) -> dict | None:
    audit = row.get("prediction_audit")
    if isinstance(audit, list):
        return audit[0] if len(audit) == 1 and isinstance(audit[0], dict) else None
    return audit if isinstance(audit, dict) else None


def _slot(row: dict, calendar: SetTradingCalendar, *, validate_target: bool = True):
    source, task, horizon, symbol = (row.get(name) for name in
                                     ("source", "task", "prediction_horizon", "symbol"))
    origin = _date(row.get("origin_trade_date"))
    if (not all(isinstance(value, str) and value.strip() for value in (source, task, horizon, symbol))
            or symbol not in PRIMARY_SYMBOLS or task not in {"task1", "task2", "task3"}
            or horizon not in {"intraday", "next_day"} or origin is None):
        return None
    try:
        if not calendar.is_trading_day(origin):
            return None
        slot = slot_for(source=source, task=task, horizon=horizon, symbol=symbol,
                        origin=origin, calendar=calendar)
    except (CalendarError, ValueError, KeyError):
        return None
    if validate_target and row.get("target_trade_date") != slot.target_trade_date.isoformat():
        return None
    return slot


def _has_output(row: dict) -> bool:
    if row.get("task") in {"task1", "task2"}:
        return row.get("prediction_label") is not None
    if row.get("task") == "task3":
        return row.get("prediction_value") is not None
    return False


def _canonical(predictions: list[dict], calendar: SetTradingCalendar):
    buckets: dict[tuple, list[tuple]] = {}
    unknown: dict[tuple, str] = {}
    for row in predictions:
        if not isinstance(row, dict) or not _has_output(row):
            continue
        slot = _slot(row, calendar, validate_target=False)
        if slot is None:
            continue
        key = (slot.source, slot.task, slot.horizon, slot.symbol, slot.origin_trade_date)
        created = _moment(row.get("created_at"))
        if created is None:
            unknown[key] = "timing_unknown"
            continue
        # An insertion after deadline is unambiguously retrospective and cannot poison the original.
        if created.astimezone(THAI) >= slot.deadline_at:
            continue
        issued = _moment(row.get("issued_at"))
        deadline = _moment(row.get("deadline_at"))
        feature_cutoff = _moment(row.get("feature_cutoff_at"))
        if (issued is None or feature_cutoff is None or issued > created
                or feature_cutoff > issued or feature_cutoff.astimezone(THAI) > slot.feature_cutoff_at
                or issued.astimezone(THAI) >= slot.deadline_at
                or deadline is None or deadline.astimezone(THAI) != slot.deadline_at):
            unknown[key] = "timing_unknown"
            continue
        if row.get("target_trade_date") != slot.target_trade_date.isoformat():
            unknown[key] = "identity_mismatch"
            continue
        revision = row.get("revision_no")
        if isinstance(revision, bool) or not (
            isinstance(revision, int) or isinstance(revision, str) and re.fullmatch(r"0|[1-9][0-9]*", revision)
        ):
            unknown[key] = "invalid_revision"
            continue
        try:
            revision = int(revision)
        except ValueError:
            unknown[key] = "invalid_revision"
            continue
        if revision < 0:
            unknown[key] = "invalid_revision"
            continue
        prediction_id = row.get("prediction_id")
        if not isinstance(prediction_id, str) or not prediction_id:
            unknown[key] = "invalid_identity"
            continue
        buckets.setdefault(key, []).append((created.astimezone(THAI), issued.astimezone(THAI), revision, prediction_id, row))
    canonical = {}
    for key, rows in buckets.items():
        if key not in unknown:
            canonical[key] = min(rows, key=lambda item: item[:4])[4]
    return canonical, unknown


def _quality(row: dict) -> tuple[tuple[str, str] | None, str | None]:
    source, status = row.get("prediction_source"), row.get("status")
    details = row.get("input_quality_details")
    audit = _audit(row)
    if row.get("source") == MT5_SOURCE or isinstance(details, dict) and details.get("execution_mode") in {"REPLAY", "MANUAL_RECOVERY"}:
        return None, "manual_or_replay"
    if not isinstance(details, dict) or details.get("execution_mode") != "LIVE":
        return None, "unknown_execution_mode"
    if not isinstance(audit, dict):
        return None, "missing_audit"
    if (audit.get("fallback_reason") == "audit_recovered_after_partial_write"
            or row.get("fallback_reason") == "audit_recovered_after_partial_write"):
        return None, "recovered_audit"
    if audit.get("deadline_met") is not True:
        return None, "audit_deadline_invalid"
    if row.get("input_quality") not in {"healthy", "degraded"}:
        return None, "invalid_quality"
    fallback, input_quality = audit.get("fallback_used"), row.get("input_quality")
    audit_status = audit.get("quality_status")
    if source == "peer_model" and real_model_accuracy_eligible(row, audit):
        return ("peer_model", "healthy"), None
    if fallback is False and source == "peer_model" and status == "PREDICTED_DEGRADED" and input_quality == "degraded" and audit_status == "DEGRADED":
        return ("peer_model", "degraded"), None
    if fallback is True and source == "fallback" and status == "PREDICTED_DEGRADED" and input_quality in {"healthy", "degraded"} and audit_status == "DEGRADED":
        return ("fallback", input_quality), None
    if source == "baseline" and fallback is False:
        if status == "PREDICTED" and input_quality == "healthy" and audit_status == "PASS":
            return ("baseline", "healthy"), None
        if status == "PREDICTED_DEGRADED" and input_quality == "degraded" and audit_status == "DEGRADED":
            return ("baseline", "degraded"), None
    return None, "contradictory_audit"


def _actual(row: dict, task: str):
    if row.get("source") != ACTUAL_SOURCE:
        return None
    close = _decimal(row.get("close"))
    if close is None or close <= 0:
        return None
    if task == "task1":
        try:
            return TASK1_LABELS[close_tick_parity(close, trade_date=row.get("trade_date"))]
        except (InvalidOperation, TypeError, ValueError):
            return None
    if task == "task2":
        previous = _decimal(row.get("previous_close"))
        if previous is None or previous <= 0:
            return None
        return "Up" if close > previous else "Not Up"
    if task == "task3":
        return close if _float(close) is not None else None
    return None


def _float(value: Decimal) -> float | None:
    try:
        result = float(value)
    except (OverflowError, ValueError):
        return None
    return result if math.isfinite(result) else None


def _regression(samples: list[tuple[Decimal, Decimal]]) -> tuple[float | None, float | None]:
    with localcontext() as context:
        context.prec = 50
        errors = [abs(prediction - actual) for prediction, actual in samples]
        mae = _float(sum(errors, Decimal(0)) / len(errors))
        rmse_decimal = (sum((error * error for error in errors), Decimal(0)) / len(errors)).sqrt()
        return mae, _float(rmse_decimal)


def _oosr2(sse_model: Decimal, sse_b0: Decimal | None) -> tuple[float | None, str | None]:
    if sse_b0 is None:
        return None, "matching_b0_anchor_unavailable"
    if not sse_b0.is_finite() or sse_b0 <= 0:
        return None, "zero_or_invalid_b0_sse"
    return _float(Decimal(1) - sse_model / sse_b0), None


def _classification_summary(matrix: list[list[int]], labels: list[str], task: str) -> dict:
    f1, recall = {}, {}
    for index, label in enumerate(labels):
        tp = matrix[index][index]
        fp = sum(matrix[i][index] for i in range(len(labels)) if i != index)
        fn = sum(matrix[index][j] for j in range(len(labels)) if j != index)
        f1[label] = 2 * tp / (2 * tp + fp + fn) if 2 * tp + fp + fn else None
        support = tp + fn
        recall[label] = tp / support if support else None
    total = sum(sum(row) for row in matrix)
    required = ["Odd", "Up"][task == "task2"]
    return {
        "accuracy": sum(matrix[i][i] for i in range(len(labels))) / total if total else None,
        "balanced_accuracy": sum(recall.values()) / len(labels) if all(value is not None for value in recall.values()) else None,
        "recall_by_class": recall,
        "f1_by_class": f1,
        "f1_positive": f1[required],
        "f1_macro": sum(f1.values()) / len(labels) if all(value is not None for value in f1.values()) else None,
        "support_by_class": {label: sum(matrix[i]) for i, label in enumerate(labels)},
        "actual_distribution": {label: sum(matrix[i]) for i, label in enumerate(labels)},
        "predicted_distribution": {label: sum(matrix[i][j] for i in range(len(labels))) for j, label in enumerate(labels)},
        "confusion_matrix": {"labels": labels, "rows_are": "actual", "columns_are": "predicted", "values": matrix},
    }


def _summary(task: str, samples: list[dict]) -> dict:
    if task in {"task1", "task2"}:
        labels = ["Even", "Odd"] if task == "task1" else ["Not Up", "Up"]
        matrix = [[sum(s["actual_value"] == a and s["prediction_value"] == p for s in samples)
                   for p in labels] for a in labels]
        return _classification_summary(matrix, labels, task)
    errors = [s["prediction_value"] - s["actual_value"] for s in samples]
    mae, rmse = _regression([(s["prediction_value"], s["actual_value"]) for s in samples])
    sse_model = sum((error * error for error in errors), Decimal(0))
    oosr2, oosr2_reason = _oosr2(sse_model, None)
    return {"mae": mae, "rmse": rmse, "oosr2": oosr2,
            "oosr2_reason": oosr2_reason, "regression_sample_count": len(samples)}


def _series(task: str, samples: list[dict]) -> list[dict]:
    by_day: dict[str, list[dict]] = {}
    for sample in samples:
        by_day.setdefault(sample["target_trade_date"], []).append(sample)
    result, n = [], 0
    if task in {"task1", "task2"}:
        labels = ["Even", "Odd"] if task == "task1" else ["Not Up", "Up"]
        matrix = [[0, 0], [0, 0]]
        label_index = {label: index for index, label in enumerate(labels)}
        for day, records in sorted(by_day.items()):
            for record in records:
                matrix[label_index[record["actual_value"]]][label_index[record["prediction_value"]]] += 1
            n += len(records)
            result.append({"target_trade_date": day, "n": n, **_classification_summary(matrix, labels, task)})
    else:
        count, sum_abs, sum_squared = 0, Decimal(0), Decimal(0)
        with localcontext() as context:
            context.prec = 50
            for day, records in sorted(by_day.items()):
                for record in records:
                    error = record["prediction_value"] - record["actual_value"]
                    count += 1
                    sum_abs += abs(error)
                    sum_squared += error * error
                n += len(records)
                mae = _float(sum_abs / count)
                rmse = _float((sum_squared / count).sqrt())
                oosr2, oosr2_reason = _oosr2(sum_squared, None)
                result.append({"target_trade_date": day, "n": n, "mae": mae, "rmse": rmse,
                               "oosr2": oosr2, "oosr2_reason": oosr2_reason})
    return result


def _error_histogram(samples: list[dict]) -> dict:
    errors = [s["prediction_value"] - s["actual_value"] for s in samples]
    low, high = min(errors), max(errors)
    if low == high:
        return {"bins": [{"from": str(low), "to": str(high), "count": len(errors)}]}
    with localcontext() as context:
        context.prec = 50
        width = (high - low) / Decimal(10)
        counts = [0] * 10
        for error in errors:
            index = min(9, int((error - low) / width))
            counts[index] += 1
        bins = [{"from": str(low + width * index),
                 "to": str(high if index == 9 else low + width * (index + 1)), "count": count}
                for index, count in enumerate(counts)]
    return {"bins": bins}


def _identity_failure(row: Any, calendar: SetTradingCalendar) -> str | None:
    if not isinstance(row, dict):
        return "malformed_record"
    source, task, horizon, symbol = (row.get(name) for name in
                                     ("source", "task", "prediction_horizon", "symbol"))
    origin = _date(row.get("origin_trade_date"))
    if not all(isinstance(value, str) and value.strip() for value in (source, task, horizon, symbol)) or origin is None:
        return "missing_or_invalid_identity"
    if symbol not in PRIMARY_SYMBOLS or task not in {"task1", "task2", "task3"} or horizon not in {"intraday", "next_day"}:
        return "unsupported_identity"
    try:
        if not calendar.is_trading_day(origin):
            return "invalid_origin_calendar"
        slot = slot_for(source=source, task=task, horizon=horizon, symbol=symbol, origin=origin, calendar=calendar)
    except CalendarError:
        return "calendar_unavailable"
    except (ValueError, KeyError):
        return "invalid_schedule_identity"
    if row.get("target_trade_date") != slot.target_trade_date.isoformat():
        return "target_identity_mismatch"
    return None


def evaluate(predictions: list[dict], outcomes: list[dict], *, start: date | None, end: date,
             query: dict[str, list[str]], calendar: SetTradingCalendar | None = None,
             as_of: date | None = None) -> dict:
    """Return canonical, eligible, actual-matched groups and diagnostic metadata."""
    cal = calendar or load_calendar()
    closed_through = as_of or datetime.now(THAI).date()
    canonical, unknown = _canonical(predictions, cal)
    available_filters = {
        "models": sorted({row.get("model_version") for row in canonical.values()
                           if isinstance(row.get("model_version"), str) and row.get("model_version")}),
        "sources": sorted({row.get("source") for row in canonical.values()
                           if isinstance(row.get("source"), str) and row.get("source")}),
        "methods": sorted({row.get("prediction_source") for row in canonical.values()
                           if isinstance(row.get("prediction_source"), str) and row.get("prediction_source")}),
    }
    actuals = {}
    duplicate_actual_keys = set()
    for row in outcomes:
        if not isinstance(row, dict):
            continue
        day = _date(row.get("trade_date"))
        symbol, source = row.get("symbol"), row.get("source")
        key = (symbol, day, source)
        if day is None or not isinstance(symbol, str) or not symbol or source != ACTUAL_SOURCE:
            continue
        if key in actuals:
            duplicate_actual_keys.add(key)
        actuals[key] = row
    for key in duplicate_actual_keys:
        actuals.pop(key, None)

    values = {name: query.get(name, []) for name in ("scope", "include_fallback", "include_degraded", "task", "symbol", "horizon", "model", "source")}
    if any(len(v) > 1 for v in values.values()):
        raise ValueError("duplicate metrics parameter")
    scope = values["scope"][0] if values["scope"] else "model"
    if scope not in {"model", "system"}:
        raise ValueError("invalid metrics scope")
    include_fallback = values["include_fallback"][0] == "true" if values["include_fallback"] else False
    include_degraded = values["include_degraded"][0] == "true" if values["include_degraded"] else False
    for name, enabled in (("include_fallback", include_fallback), ("include_degraded", include_degraded)):
        if values[name] and values[name][0] not in {"true", "false"}:
            raise ValueError(f"invalid {name}")

    population_label = "genuine ML"
    if include_fallback:
        population_label = "ML + operational fallback"
    if include_degraded:
        population_label += " including degraded inputs"
    if scope == "system":
        population_label += " and system baselines"

    grouped: dict[tuple, list[dict]] = {}
    cells = {"peer_healthy": 0, "peer_degraded": 0, "fallback_healthy": 0, "fallback_degraded": 0, "baseline": 0}
    diagnostic_cells = dict(cells)
    excluded = {"unknown_canonical": 0, "outputless_attempt": 0, "no_on_time_output": 0,
                "quality_or_provenance": 0, "missing_actual": 0, "invalid_actual_or_prediction": 0}
    slot_details = {}
    for row in predictions:
        if not isinstance(row, dict):
            continue
        slot = _slot(row, cal, validate_target=False)
        if (slot is None or (start is not None and slot.target_trade_date < start)
                or slot.target_trade_date > end or slot.target_trade_date >= closed_through):
            continue
        key = (slot.source, slot.task, slot.horizon, slot.symbol, slot.origin_trade_date)
        slot_details.setdefault(key, {"slot": slot, "rows": []})["rows"].append(row)
    def in_selected_scope(key, row):
        source, task, horizon, symbol, _origin = key
        if values["task"] and task != values["task"][0]:
            return False
        if values["symbol"] and symbol != values["symbol"][0]:
            return False
        if values["horizon"] and horizon != values["horizon"][0]:
            return False
        if values["source"] and source != values["source"][0]:
            return False
        if values["model"] and (row is None or row.get("model_version") != values["model"][0]):
            return False
        if scope == "model" and row is not None and row.get("prediction_source") == "baseline":
            return False
        return True

    outside_scope = {"baseline_outside_model_scope": 0, "unresolved_model_filter": 0}
    closed_slot_keys = set()
    for key in slot_details:
        source, task, horizon, symbol, _origin = key
        dimensions_match = (
            (not values["task"] or task == values["task"][0])
            and (not values["symbol"] or symbol == values["symbol"][0])
            and (not values["horizon"] or horizon == values["horizon"][0])
            and (not values["source"] or source == values["source"][0])
        )
        row = canonical.get(key)
        if dimensions_match and values["model"] and row is None:
            outside_scope["unresolved_model_filter"] += 1
        elif (dimensions_match and (not values["model"] or row is not None and row.get("model_version") == values["model"][0])
              and scope == "model" and row is not None and row.get("prediction_source") == "baseline"):
            outside_scope["baseline_outside_model_scope"] += 1
        if in_selected_scope(key, row):
            closed_slot_keys.add(key)
    actual_closed_keys = set()
    for key in closed_slot_keys:
        slot = slot_details[key]["slot"]
        actual_row = actuals.get((slot.symbol, slot.target_trade_date, ACTUAL_SOURCE))
        if actual_row is not None and _actual(actual_row, slot.task) is not None:
            actual_closed_keys.add(key)
    closed_slots = len(closed_slot_keys)
    canonical_records = []
    for key in sorted(closed_slot_keys):
        slot = slot_details[key]["slot"]
        base_record = {"slot": key, "target_trade_date": slot.target_trade_date.isoformat(), "eligible": False}
        if key in unknown:
            canonical_records.append({**base_record, "reason": unknown[key]})
            excluded["unknown_canonical"] += 1
            continue
        row = canonical.get(key)
        if row is None:
            attempts = slot_details[key]["rows"]
            reason = "no_on_time_output" if any(_has_output(item) for item in attempts) else "outputless_attempt"
            canonical_records.append({**base_record, "reason": reason})
            excluded[reason] += 1
            continue
        slot = _slot(row, cal)
        if slot is None:
            canonical_records.append({**base_record, "reason": "unknown_canonical"})
            excluded["unknown_canonical"] += 1
            continue
        record = {**base_record, "prediction_id": row.get("prediction_id"),
                  "model_version": row.get("model_version"), "prediction_source": row.get("prediction_source"),
                  "input_source": row.get("source"), "eligible": False}
        audit = _audit(row)
        details = row.get("input_quality_details")
        record["prediction_evidence"] = {
            "issued_at": row.get("issued_at"), "created_at": row.get("created_at"),
            "feature_cutoff_at": row.get("feature_cutoff_at"), "deadline_at": row.get("deadline_at"),
            "execution_mode": details.get("execution_mode") if isinstance(details, dict) else None,
            "input_quality": row.get("input_quality"),
            "audit_status": audit.get("quality_status") if isinstance(audit, dict) else None,
        }
        kind, quality_reason = _quality(row)
        if kind is None:
            record["reason"] = quality_reason
            canonical_records.append(record)
            excluded["quality_or_provenance"] += 1
            continue
        method, quality = kind
        actual_row = actuals.get((row.get("symbol"), slot.target_trade_date, ACTUAL_SOURCE))
        if actual_row is None:
            record["reason"] = "missing_actual"
            canonical_records.append(record)
            excluded["missing_actual"] += 1
            continue
        actual = _actual(actual_row, row["task"])
        predicted = row.get("prediction_label") if row["task"] in {"task1", "task2"} else _decimal(row.get("prediction_value"))
        if row["task"] == "task1" and predicted not in {"Even", "Odd"}:
            actual = None
        elif row["task"] == "task2" and predicted not in {"Up", "Not Up"}:
            actual = None
        elif row["task"] == "task3" and (not isinstance(predicted, Decimal) or predicted <= 0 or _float(predicted) is None):
            actual = None
        if actual is None:
            record["reason"] = "invalid_actual_or_prediction"
            canonical_records.append(record)
            excluded["invalid_actual_or_prediction"] += 1
            continue
        cell = "baseline" if method == "baseline" else f"{'peer' if method == 'peer_model' else method}_{quality}"
        diagnostic_cells[cell] = diagnostic_cells.get(cell, 0) + 1
        record.update({"method": method, "quality": quality,
                       "prediction_value": _float(predicted) if isinstance(predicted, Decimal) else predicted,
                       "actual_value": _float(actual) if isinstance(actual, Decimal) else actual})
        if method == "baseline":
            if scope != "system":
                record["reason"] = "scope"
                canonical_records.append(record)
                excluded["quality_or_provenance"] += 1
                continue
        elif method == "fallback" and not include_fallback:
            record["reason"] = "fallback_disabled"
            canonical_records.append(record)
            excluded["quality_or_provenance"] += 1
            continue
        if quality == "degraded" and not include_degraded:
            record["reason"] = "degraded_disabled"
            canonical_records.append(record)
            excluded["quality_or_provenance"] += 1
            continue
        cells[cell] = cells.get(cell, 0) + 1
        group_key = (row["task"], row["symbol"], row["prediction_horizon"], row.get("model_version") or "Unknown", method, row.get("source") or "Unknown", ACTUAL_SOURCE)
        grouped.setdefault(group_key, []).append({"prediction_value": predicted, "actual_value": actual,
                                                   "target_trade_date": slot.target_trade_date.isoformat(),
                                                   "prediction_id": row.get("prediction_id")})
        record["eligible"] = True
        canonical_records.append(record)

    groups = []
    for (task, symbol, horizon, model, method, source, actual_source), samples in sorted(grouped.items()):
        group = {"group_id": f"g{len(groups) + 1}",
                 "task": task, "symbol": symbol, "horizon": horizon, "model_version": model,
                 "prediction_method": method, "input_source": source, "actual_source": actual_source,
                 "n": len(samples), "status": "available"}
        group.update(_summary(task, samples))
        group["series"] = _series(task, samples)
        group["scored_samples"] = [{
            "target_trade_date": sample["target_trade_date"],
            "prediction_id": sample["prediction_id"],
            "prediction": _float(sample["prediction_value"]) if isinstance(sample["prediction_value"], Decimal) else sample["prediction_value"],
            "actual": _float(sample["actual_value"]) if isinstance(sample["actual_value"], Decimal) else sample["actual_value"],
            "error": (_float(sample["prediction_value"] - sample["actual_value"])
                      if task == "task3" else int(sample["prediction_value"] != sample["actual_value"])),
        } for sample in sorted(samples, key=lambda s: (s["target_trade_date"], s["prediction_id"] or ""))]
        if task == "task3":
            group["error_histogram"] = _error_histogram(samples)
        groups.append(group)
    comparisons = []
    for index, left in enumerate(groups):
        for right in groups[index + 1:]:
            if (left["task"], left["symbol"], left["horizon"]) != (right["task"], right["symbol"], right["horizon"]):
                continue
            left_samples = grouped[(left["task"], left["symbol"], left["horizon"], left["model_version"], left["prediction_method"], left["input_source"], left["actual_source"])]
            right_samples = grouped[(right["task"], right["symbol"], right["horizon"], right["model_version"], right["prediction_method"], right["input_source"], right["actual_source"])]
            lmap = {sample["target_trade_date"]: sample for sample in left_samples}
            rmap = {sample["target_trade_date"]: sample for sample in right_samples}
            common = sorted(lmap.keys() & rmap.keys())
            ls, rs = [lmap[day] for day in common], [rmap[day] for day in common]
            comparison = {"group_a": left["group_id"], "group_b": right["group_id"], "matched_n": len(common),
                          "target_dates": common, "status": "available" if common else "no_common_targets"}
            if common:
                comparison["metrics_a"] = _summary(left["task"], ls)
                comparison["metrics_b"] = _summary(right["task"], rs)
            comparisons.append(comparison)

    unresolved_reasons = {}
    for row in predictions:
        reason = _identity_failure(row, cal)
        if reason:
            unresolved_reasons[reason] = unresolved_reasons.get(reason, 0) + 1
    return {"groups": groups, "comparisons": comparisons, "matched_slots": sum(group["n"] for group in groups),
            "closed_recorded_slots": closed_slots, "scored_slots": sum(group["n"] for group in groups),
            "actual_closed_slots": len(actual_closed_keys),
            "actual_coverage": len(actual_closed_keys) / closed_slots if closed_slots else None,
            "evaluation_coverage": sum(group["n"] for group in groups) / len(actual_closed_keys) if actual_closed_keys else None,
            "scored_counts": cells, "diagnostic_cells": diagnostic_cells,
            "diagnostic_marginals": {"fallback": diagnostic_cells["fallback_healthy"] + diagnostic_cells["fallback_degraded"],
                                      "degraded": diagnostic_cells["peer_degraded"] + diagnostic_cells["fallback_degraded"],
                                      "fallback_and_degraded_overlap": diagnostic_cells["fallback_degraded"]},
            "excluded": excluded, "population_label": population_label,
            "outside_scope": outside_scope,
            "canonical_slots": canonical_records,
            "unresolved_record_count": sum(unresolved_reasons.values()),
            "unresolved_reasons": unresolved_reasons,
            "coverage_identity_complete": not unresolved_reasons,
            "available_filters": available_filters}
