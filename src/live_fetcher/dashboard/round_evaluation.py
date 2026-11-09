"""Outcome validation and scoring for the versioned two-round contract."""

from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, time
from decimal import Decimal, InvalidOperation
import math
import re
from typing import Any
from zoneinfo import ZoneInfo

from ..prediction.prediction_schedule import load_round_policy, round_slots_for_date

THAI = ZoneInfo("Asia/Bangkok")
CLASS_LABELS = ("Not Up", "Up")


def _decimal(value: Any) -> Decimal | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        result = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return None
    return result if result.is_finite() else None


def _moment(value: Any) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo and parsed.utcoffset() is not None else None


def validate_round_outcome(row: dict, *, policy=None) -> tuple[dict | None, str | None]:
    """Return a normalized scoreable outcome, or a stable exclusion reason."""
    policy = policy or load_round_policy()
    if not isinstance(row, dict):
        return None, "invalid_outcome"
    contract = policy.contract_version
    try:
        trade_day = date.fromisoformat(str(row.get("trade_date", "")))
        if trade_day.isoformat() != row.get("trade_date"):
            raise ValueError
        slot = next(item for item in round_slots_for_date(trade_day, policy=policy)
                    if item.symbol == row.get("symbol") and item.task == row.get("task")
                    and item.round == row.get("round"))
    except (ValueError, StopIteration):
        return None, "invalid_slot"
    target = policy.target(slot.task, slot.round)
    provenance = row.get("provenance")
    if (row.get("contract_version") != contract
            or row.get("target_definition_id") != target.id
            or row.get("outcome_kind") != target.actual_kind):
        return None, "contract_mismatch"
    if not isinstance(provenance, dict) or not all(
        isinstance(provenance.get(key), str) and provenance[key].strip()
        for key in ("source", "received_at", "content_hash", "finality", "policy_version")
    ):
        return None, "provenance_incomplete"
    if not re.fullmatch(r"[a-fA-F0-9]{64}", provenance.get("content_hash", "")):
        return None, "provenance_incomplete"
    received = _moment(provenance.get("received_at"))
    final_time = time(12, 30) if target.actual_kind == "morning_terminal_close_1230" else time(16, 30)
    final_cutoff = datetime.combine(trade_day, final_time, tzinfo=THAI)
    if (received is None or provenance.get("finality") != "final"
            or provenance.get("policy_version") != contract
            or provenance.get("actual_approved") is not True
            or received.astimezone(THAI) <= final_cutoff
            or not provenance.get("content_hash", "").strip()):
        return None, "outcome_not_final"
    actual = _decimal(row.get("actual_value"))
    if actual is None or actual <= 0:
        return None, "invalid_actual"
    normalized = {**row, "actual_value": float(actual), "provenance": provenance}
    if slot.task == "task2":
        reference = _decimal(row.get("reference_value"))
        reference_received = _moment(provenance.get("reference_received_at"))
        reference_start = _moment(provenance.get("reference_bar_start"))
        reference_hash = provenance.get("reference_content_hash")
        start_local = reference_start.astimezone(THAI) if reference_start else None
        in_session = bool(start_local and start_local.date() == trade_day
            and start_local.second == 0 and start_local.microsecond == 0 and (
            start_local.time() == time(10, 0) if slot.round == "morning"
            else time(13, 55) <= start_local.time() < time(16, 30)))
        if (row.get("reference_kind") != target.reference_kind or reference is None or reference <= 0
                or row.get("value_label") not in CLASS_LABELS
                or provenance.get("reference_approved") is not True
                or not isinstance(provenance.get("reference_source"), str)
                or not provenance["reference_source"].strip()
                or reference_received is None
                or not in_session or provenance.get("reference_field") != "open"
                or reference_received < reference_start
                or not isinstance(reference_hash, str)
                or not re.fullmatch(r"[a-fA-F0-9]{64}", reference_hash)):
            return None, "reference_unavailable"
        expected = "Up" if actual > reference else "Not Up"
        if row.get("value_label") != expected:
            return None, "label_actual_mismatch"
        normalized["reference_value"] = float(reference)
    else:
        if row.get("reference_kind") is not None or row.get("reference_value") is not None:
            return None, "unexpected_reference"
        if row.get("value_numeric") is None or _decimal(row.get("value_numeric")) != actual:
            return None, "numeric_actual_mismatch"
        normalized["value_numeric"] = float(actual)
    return normalized, None


def build_round_outcome(*, trade_date: str, symbol: str, task: str, round_name: str,
                        actual_value: Any, provenance: dict, reference_value: Any = None,
                        reference_kind: str | None = None, policy=None) -> dict:
    """Build a scoreable outcome from reviewed evidence; never infer finality."""
    policy = policy or load_round_policy()
    target = policy.target(task, round_name)
    row = {
        "contract_version": policy.contract_version,
        "trade_date": trade_date,
        "symbol": symbol,
        "task": task,
        "round": round_name,
        "target_definition_id": target.id,
        "outcome_kind": target.actual_kind,
        "actual_value": actual_value,
        "value_label": None,
        "value_numeric": None,
        "reference_kind": reference_kind,
        "reference_value": reference_value,
        "provenance": provenance,
    }
    actual = _decimal(actual_value)
    if actual is not None and task == "task2" and reference_value is not None:
        reference = _decimal(reference_value)
        if reference is not None:
            row["value_label"] = "Up" if actual > reference else "Not Up"
    if task == "task3":
        row["value_numeric"] = actual_value
    validated, reason = validate_round_outcome(row, policy=policy)
    if reason:
        raise ValueError(f"round outcome is not scoreable: {reason}")
    return validated


def _prediction_value(row: dict) -> Any:
    if (row.get("execution_status") != "SUCCEEDED"
            or row.get("release_state") != "READY"
            or row.get("input_state") != "READY"
            or row.get("execution_mode") != "LIVE"
            or not isinstance(row.get("release_id"), str) or not row["release_id"].strip()):
        return None
    audit = row.get("audit") if isinstance(row.get("audit"), dict) else {}
    if str(audit.get("input_reason") or row.get("input_reason") or "").startswith("authorized_incomplete_inputs:"):
        return None
    if row.get("task") == "task2":
        return row.get("prediction_label") if row.get("prediction_label") in CLASS_LABELS else None
    value = _decimal(row.get("predicted_close"))
    return float(value) if value is not None and value > 0 else None


def canonical_round_attempts(attempts: list[dict], *, policy=None) -> tuple[dict, dict]:
    """Return the first structurally valid on-time LIVE output per round slot."""
    policy = policy or load_round_policy()
    candidates: dict[tuple, list[tuple]] = defaultdict(list)
    unknown: dict[tuple, str] = {}
    for row in attempts:
        if not isinstance(row, dict) or _prediction_value(row) is None:
            continue
        key = tuple(row.get(name) for name in ("contract_version", "trade_date", "symbol", "task", "round"))
        if len(key) != 5 or key[0] != policy.contract_version:
            continue
        try:
            day = date.fromisoformat(key[1])
            slot = next(item for item in round_slots_for_date(day, policy=policy)
                        if item.identity == key)
        except (TypeError, ValueError, StopIteration):
            continue
        created, issued = _moment(row.get("created_at")), _moment(row.get("issued_at"))
        if created is None:
            unknown[key] = "timing_unknown"
            continue
        deadline = slot.deadline_at
        if created.astimezone(THAI) >= deadline:
            continue
        if issued is None or issued > created or issued.astimezone(THAI) >= deadline:
            unknown[key] = "timing_unknown"
            continue
        if row.get("deadline_at") and _moment(row["deadline_at"]) != deadline:
            unknown[key] = "deadline_mismatch"
            continue
        revision = row.get("revision_no")
        try:
            revision = int(revision)
            if revision < 0 or isinstance(row.get("revision_no"), bool):
                raise ValueError
        except (ValueError, TypeError):
            unknown[key] = "invalid_revision"
            continue
        identity = row.get("attempt_id")
        if not isinstance(identity, str) or not identity:
            unknown[key] = "invalid_attempt_identity"
            continue
        candidates[key].append((created.astimezone(THAI), issued.astimezone(THAI), revision, identity, row))
    canonical = {key: min(rows, key=lambda item: item[:4])[4]
                 for key, rows in candidates.items() if key not in unknown}
    return canonical, unknown


def _classification_metrics(samples: list[dict]) -> dict:
    matrix = {actual: {predicted: 0 for predicted in CLASS_LABELS} for actual in CLASS_LABELS}
    for sample in samples:
        matrix[sample["actual"]][sample["prediction"]] += 1
    total = len(samples)
    accuracy = sum(matrix[label][label] for label in CLASS_LABELS) / total if total else None
    recalls = [matrix[label][label] / sum(matrix[label].values()) for label in CLASS_LABELS
               if sum(matrix[label].values())]
    balanced = sum(recalls) / len(recalls) if len(recalls) == 2 else None
    tp = matrix["Up"]["Up"]
    fp = matrix["Not Up"]["Up"]
    fn = matrix["Up"]["Not Up"]
    f1 = (2 * tp / (2 * tp + fp + fn)) if 2 * tp + fp + fn else None
    return {"accuracy": accuracy, "balanced_accuracy": balanced, "f1_up": f1,
            "confusion_matrix": {"labels": list(CLASS_LABELS),
                                 "rows_are": "actual", "columns_are": "predicted",
                                 "values": [[matrix[a][p] for p in CLASS_LABELS] for a in CLASS_LABELS]}}


def evaluate_rounds(attempts: list[dict], outcomes: list[dict], *, start: date | None = None,
                    end: date | None = None, symbol: str | None = None,
                    task: str | None = None, round_name: str | None = None, policy=None) -> dict:
    """Score first on-time outputs against final outcomes within exact slot identity."""
    policy = policy or load_round_policy()
    if symbol not in (None, *policy.symbols) or task not in (None, "task2", "task3") or round_name not in (None, "morning", "afternoon"):
        raise ValueError("invalid round metrics filter")
    canonical, unknown = canonical_round_attempts(attempts, policy=policy)
    outcome_map, outcome_excluded = {}, defaultdict(int)
    for raw in outcomes:
        row, reason = validate_round_outcome(raw, policy=policy)
        if reason:
            outcome_excluded[reason] += 1
        else:
            key = tuple(row[name] for name in ("contract_version", "trade_date", "symbol", "task", "round"))
            outcome_map[key] = row
    groups: dict[tuple, list[dict]] = defaultdict(list)
    coverage: dict[tuple, dict[str, int]] = defaultdict(lambda: {"slots": 0, "predictions": 0, "outcomes": 0, "scored": 0})
    excluded = defaultdict(int)
    day_texts = {row.get("trade_date") for row in (*attempts, *outcomes)
                 if isinstance(row, dict) and isinstance(row.get("trade_date"), str)
                 and len(row["trade_date"]) == 10}
    for day_text in sorted(day_texts):
        try:
            day = date.fromisoformat(day_text)
            if start and day < start or end and day > end:
                continue
            slots = round_slots_for_date(day, policy=policy)
        except (ValueError, TypeError):
            continue
        for slot in slots:
            if symbol and slot.symbol != symbol or task and slot.task != task or round_name and slot.round != round_name:
                continue
            key = slot.identity
            dim = (policy.contract_version, slot.task, slot.round, slot.symbol)
            coverage[dim]["slots"] += 1
            prediction = canonical.get(key)
            outcome = outcome_map.get(key)
            if prediction:
                coverage[dim]["predictions"] += 1
            if outcome:
                coverage[dim]["outcomes"] += 1
            if key in unknown:
                excluded[unknown[key]] += 1
                continue
            if not prediction:
                excluded["prediction_missing"] += 1
                continue
            if not outcome:
                excluded["final_outcome_missing"] += 1
                continue
            value = _prediction_value(prediction)
            release = prediction.get("release_id") or "unknown-release"
            dim_release = (*dim, release)
            groups[dim_release].append({"trade_date": slot.trade_date.isoformat(),
                "attempt_id": prediction.get("attempt_id"), "release_id": release,
                "prediction": value, "actual": outcome["value_label"] if slot.task == "task2" else outcome["actual_value"]})
            coverage[dim]["scored"] += 1
    output_groups = []
    for key, samples in sorted(groups.items()):
        contract, selected_task, selected_round, selected_symbol, release_id = key
        base = {"contract_version": contract, "task": selected_task, "round": selected_round,
                "symbol": selected_symbol, "release_id": release_id, "n": len(samples)}
        if selected_task == "task2":
            base.update(_classification_metrics([{"actual": row["actual"], "prediction": row["prediction"]} for row in samples]))
        else:
            errors = [row["prediction"] - row["actual"] for row in samples]
            base.update({"mae": sum(abs(x) for x in errors) / len(errors),
                         "rmse": math.sqrt(sum(x*x for x in errors) / len(errors))})
        base["samples"] = samples
        output_groups.append(base)
    return {"contract_version": policy.contract_version, "groups": output_groups,
            "coverage": [{"contract_version": key[0], "task": key[1], "round": key[2], "symbol": key[3], **value}
                         for key, value in sorted(coverage.items())],
            "excluded": dict(sorted(excluded.items())), "invalid_outcomes": dict(sorted(outcome_excluded.items())),
            "complete": True}
