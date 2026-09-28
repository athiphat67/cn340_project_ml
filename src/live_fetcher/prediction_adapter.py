"""Map frozen Task 1--3 release outputs into the live prediction ledger."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time
import math
from typing import Any, Mapping
from uuid import uuid4
from zoneinfo import ZoneInfo


class PredictionAdapterError(ValueError):
    """A release output cannot be represented by the live contract."""


@dataclass(frozen=True)
class ModelRelease:
    task: str
    horizon: str
    model_version: str
    input_interval: str
    release_ref: str
    available: bool
    strict_before_1600: bool
    feature_cutoff: time


RELEASES = {
    ("task1", "intraday"): ModelRelease(
        "task1", "intraday", "task1-coursework-v1", "1m",
        "origin/task/1-Plan@0cbe938:src/task1/submission", True, True, time(15, 45),
    ),
    ("task1", "next_day"): ModelRelease(
        "task1", "next_day", "task1-next-day-artifact-missing", "1m",
        "No frozen Task 1 next-day artifact", False, False, time(15, 45),
    ),
    ("task2", "intraday"): ModelRelease(
        "task2", "intraday", "task2-v3-same-day-handoff-2026-09-27", "30m",
        "origin/Task2/experimentsANN@77296e3:task2_deployment_handoff_2026-09-27.zip", True, False, time(15, 50),
    ),
    ("task2", "next_day"): ModelRelease(
        "task2", "next_day", "task2-next-session-handoff-2026-09-27", "30m",
        "origin/Task2/experimentsANN@77296e3:task2_deployment_handoff_2026-09-27.zip", True, True, time(16),
    ),
    ("task3", "intraday"): ModelRelease(
        "task3", "intraday", "task3-v5.2-same-day-frozen-ridge", "1m",
        "origin/dev/athiphat-task3@fe2c37e:src/task3/deployment/v5_same_day_model.json", True, True, time(15, 59),
    ),
    ("task3", "next_day"): ModelRelease(
        "task3", "next_day", "task3-v5.3-next-day-b0", "1m",
        "origin/dev/athiphat-task3@fe2c37e:src/task3/deployment/v53_next_day_baseline.json", True, True, time(15, 59),
    ),
}


def release_for(task: str, horizon: str) -> ModelRelease:
    try:
        return RELEASES[(task, horizon)]
    except KeyError as error:
        raise PredictionAdapterError("unsupported task horizon") from error


def _time(value: str, name: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise PredictionAdapterError(f"{name} must include a timezone")
    return parsed


def _number(value: object, name: str, *, probability: bool = False) -> float:
    if isinstance(value, bool):
        raise PredictionAdapterError(f"{name} must be numeric")
    try:
        number = float(value)
    except (TypeError, ValueError) as error:
        raise PredictionAdapterError(f"{name} must be numeric") from error
    if not math.isfinite(number) or (probability and not 0 <= number <= 1):
        raise PredictionAdapterError(f"invalid {name}")
    return number


def _feature_cutoff(value: str, release: ModelRelease) -> None:
    cutoff = _time(value, "feature_cutoff_at").astimezone(ZoneInfo("Asia/Bangkok")).time().replace(tzinfo=None)
    if (release.strict_before_1600 and cutoff != release.feature_cutoff) or (
        not release.strict_before_1600 and cutoff > release.feature_cutoff
    ):
        raise PredictionAdapterError("feature cutoff does not match frozen release")


def _fields(task: str, output: Mapping[str, Any]) -> tuple[str | None, float | None, float | None]:
    if task == "task1":
        label = output["predicted_label"]
        if not isinstance(label, str) or label not in {"Even", "Odd"}:
            raise PredictionAdapterError("invalid Task 1 label")
        return label, None, _number(output["probability_odd"], "probability_odd", probability=True)
    if task == "task2":
        label = output["label"]
        if not isinstance(label, str) or label not in {"Up", "Not Up"}:
            raise PredictionAdapterError("invalid Task 2 label")
        return label, None, _number(output["probability_up"], "probability_up", probability=True)
    if task == "task3":
        value = _number(output["predicted_close"], "predicted_close")
        if value <= 0:
            raise PredictionAdapterError("predicted_close must be positive")
        return None, value, None
    raise PredictionAdapterError("unsupported task")


def prediction_and_audit(
    task: str,
    horizon: str,
    output: Mapping[str, Any],
    *,
    source: str,
    target_trade_date: str,
    scheduled_at: str,
    deadline_at: str,
    feature_cutoff_at: str,
    issued_at: str,
    fallback_reason: str | None = None,
    model_version: str | None = None,
    revision_no: int = 0,
    input_snapshot_id: str | None = None,
    error_message: str | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Return immutable prediction/audit rows without altering a model output."""
    release = release_for(task, horizon)
    if not release.available:
        raise PredictionAdapterError("frozen artifact is unavailable; use blocked_prediction_and_audit")
    if not isinstance(source, str) or not source.strip() or revision_no < 0:
        raise PredictionAdapterError("invalid source or revision")
    date.fromisoformat(target_trade_date)
    scheduled, deadline, issued = (_time(scheduled_at, "scheduled_at"), _time(deadline_at, "deadline_at"), _time(issued_at, "issued_at"))
    _feature_cutoff(feature_cutoff_at, release)
    if _time(feature_cutoff_at, "feature_cutoff_at") > issued:
        raise PredictionAdapterError("feature cutoff must not be later than issuance")
    if deadline <= scheduled:
        raise PredictionAdapterError("deadline must follow schedule")
    label, value, probability = _fields(task, output)
    symbol = str(output["symbol"])
    if symbol not in {"ADVANC", "KBANK"}:
        raise PredictionAdapterError("unsupported symbol")

    reason = fallback_reason.strip() if fallback_reason else None
    if not release.strict_before_1600:
        reason = reason or "pre-deadline input predates frozen Task 2 cutoff"
    deadline_met = issued < deadline
    status = "LATE" if not deadline_met else "PREDICTED_DEGRADED" if reason else "PREDICTED"
    prediction_id = str(uuid4())
    row = {
        "prediction_id": prediction_id,
        "symbol": symbol,
        "task": task,
        "source": source,
        "target_trade_date": target_trade_date,
        "prediction_horizon": horizon,
        "revision_no": revision_no,
        "issued_at": issued.isoformat(),
        "scheduled_at": scheduled.isoformat(),
        "deadline_at": deadline.isoformat(),
        "feature_cutoff_at": feature_cutoff_at,
        "model_version": model_version or release.model_version,
        "input_interval": release.input_interval,
        "prediction_label": label,
        "prediction_value": value,
        "prediction_probability": probability,
        "status": status,
        "input_snapshot_id": input_snapshot_id,
        "error_message": error_message,
    }
    audit = {
        "prediction_id": prediction_id,
        "quality_status": "DEGRADED" if reason else "PASS",
        "fallback_used": False,
        "fallback_reason": reason,
        "attempt_no": 1,
        "deadline_met": deadline_met,
        "feature_schema_version": release.release_ref,
        "error_message": error_message,
    }
    return row, audit


def degraded_prediction_and_audit(
    task: str,
    horizon: str,
    output: Mapping[str, Any],
    *,
    source: str,
    target_trade_date: str,
    scheduled_at: str,
    deadline_at: str,
    feature_cutoff_at: str,
    issued_at: str,
    input_interval: str,
    model_version: str,
    fallback_reason: str,
    input_snapshot_id: str | None = None,
    revision_no: int = 0,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Build a contract row when a model cannot pass its normal quality gate.

    This path is deliberately separate from ``prediction_and_audit``.  It is
    used for the approved operational fallback/bootstrap policy and never
    pretends that an unavailable peer artifact produced a valid model signal.
    """
    if task not in {"task1", "task2", "task3"} or horizon not in {"intraday", "next_day"}:
        raise PredictionAdapterError("unsupported task horizon")
    if input_interval not in {"1m", "5m", "10m", "30m"}:
        raise PredictionAdapterError("unsupported input interval")
    if not isinstance(source, str) or not source.strip() or revision_no < 0:
        raise PredictionAdapterError("invalid source or revision")
    if not isinstance(model_version, str) or not model_version.strip():
        raise PredictionAdapterError("model_version is required")
    if not isinstance(fallback_reason, str) or not fallback_reason.strip():
        raise PredictionAdapterError("fallback_reason is required")
    date.fromisoformat(target_trade_date)
    scheduled, deadline, issued = (
        _time(scheduled_at, "scheduled_at"),
        _time(deadline_at, "deadline_at"),
        _time(issued_at, "issued_at"),
    )
    _time(feature_cutoff_at, "feature_cutoff_at")
    if (deadline <= scheduled or _time(feature_cutoff_at, "feature_cutoff_at") > deadline
            or _time(feature_cutoff_at, "feature_cutoff_at") > issued):
        raise PredictionAdapterError("invalid fallback timing")
    label, value, probability = _fields(task, output)
    symbol = str(output.get("symbol", ""))
    if symbol not in {"ADVANC", "KBANK"}:
        raise PredictionAdapterError("unsupported symbol")
    deadline_met = issued < deadline
    reason = fallback_reason.strip()[:500]
    row = {
        "prediction_id": str(uuid4()),
        "symbol": symbol,
        "task": task,
        "source": source,
        "target_trade_date": target_trade_date,
        "prediction_horizon": horizon,
        "revision_no": revision_no,
        "issued_at": issued.isoformat(),
        "scheduled_at": scheduled.isoformat(),
        "deadline_at": deadline.isoformat(),
        "feature_cutoff_at": feature_cutoff_at,
        "model_version": model_version,
        "input_interval": input_interval,
        "prediction_label": label,
        "prediction_value": value,
        "prediction_probability": probability,
        "status": "PREDICTED_DEGRADED" if deadline_met else "LATE",
        "input_snapshot_id": input_snapshot_id,
        "error_message": reason,
    }
    audit = {
        "prediction_id": row["prediction_id"],
        "quality_status": "DEGRADED",
        "fallback_used": True,
        "fallback_reason": reason,
        "attempt_no": 1,
        "deadline_met": deadline_met,
        "feature_schema_version": "fallback-v1",
        "error_message": reason,
    }
    return row, audit


def blocked_prediction_and_audit(
    task: str,
    horizon: str,
    symbol: str,
    *,
    source: str,
    target_trade_date: str,
    scheduled_at: str,
    deadline_at: str,
    feature_cutoff_at: str,
    issued_at: str,
    error_message: str,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Record an unavailable release without inventing a prediction value."""
    release = release_for(task, horizon)
    if release.available or symbol not in {"ADVANC", "KBANK"} or not isinstance(source, str) or not source.strip() or not error_message.strip():
        raise PredictionAdapterError("invalid blocked prediction")
    scheduled, deadline, issued = (_time(scheduled_at, "scheduled_at"), _time(deadline_at, "deadline_at"), _time(issued_at, "issued_at"))
    if deadline <= scheduled:
        raise PredictionAdapterError("deadline must follow schedule")
    _feature_cutoff(feature_cutoff_at, release)
    date.fromisoformat(target_trade_date)
    prediction_id = str(uuid4())
    row = {
        "prediction_id": prediction_id,
        "symbol": symbol,
        "task": task,
        "source": source,
        "target_trade_date": target_trade_date,
        "prediction_horizon": horizon,
        "revision_no": 0,
        "issued_at": issued.isoformat(),
        "scheduled_at": scheduled_at,
        "deadline_at": deadline_at,
        "feature_cutoff_at": feature_cutoff_at,
        "model_version": release.model_version,
        "input_interval": release.input_interval,
        "status": "BLOCKED",
        "error_message": error_message.strip()[:500],
    }
    audit = {
        "prediction_id": prediction_id,
        "quality_status": "FAILED",
        "fallback_used": False,
        "attempt_no": 1,
        "deadline_met": issued < deadline,
        "feature_schema_version": release.release_ref,
        "error_message": error_message.strip()[:500],
    }
    return row, audit
