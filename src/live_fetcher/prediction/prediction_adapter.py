"""Map active Task 2/3 release outputs into the live prediction ledger."""

from __future__ import annotations

from datetime import date, datetime
import math
from typing import Any, Mapping
from uuid import uuid4
from .prediction_schedule import (
    ModelRelease,
    RELEASES,
    ScheduleError,
    THAI,
    release_for as _release_for,
)


class PredictionAdapterError(ValueError):
    """A release output cannot be represented by the live contract."""


def validate_round_result(task: str, result):
    """Validate owner outputs without deriving labels, thresholds, or substitute prices."""
    from .model_adapters import Task2Result, Task3Result

    def finite(value):
        return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)

    if task == "task2" and isinstance(result, Task2Result):
        if result.label in {"Up", "Not Up"} and (result.probability_up is None or (
                finite(result.probability_up) and 0 <= result.probability_up <= 1)):
            return result
    if task == "task3" and isinstance(result, Task3Result):
        if finite(result.predicted_close) and result.predicted_close > 0:
            return result
    raise PredictionAdapterError("invalid_round_output")


def release_for(task: str, horizon: str) -> ModelRelease:
    try:
        return _release_for(task, horizon)
    except ScheduleError as error:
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
    cutoff = _time(value, "feature_cutoff_at").astimezone(THAI).time().replace(tzinfo=None)
    if (release.strict_before_1600 and cutoff != release.feature_cutoff) or (
        not release.strict_before_1600 and cutoff > release.feature_cutoff
    ):
        raise PredictionAdapterError("feature cutoff does not match frozen release")


def _fields(task: str, output: Mapping[str, Any]) -> tuple[str | None, float | None, float | None]:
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
    prediction_source: str = "peer_model",
    input_quality: str = "healthy",
    input_quality_details: Mapping[str, Any] | None = None,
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
    if prediction_source not in {"peer_model", "baseline", "fallback"}:
        raise PredictionAdapterError("invalid prediction_source")
    if input_quality not in {"healthy", "degraded", "invalid", "unknown"}:
        raise PredictionAdapterError("invalid input_quality")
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
    if input_quality != "healthy" and not reason:
        reason = f"input_quality={input_quality}"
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
        "prediction_source": prediction_source,
        "input_quality": "degraded" if reason and input_quality == "healthy" else input_quality,
        "input_quality_details": dict(input_quality_details or {}),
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
    input_quality: str = "unknown",
    input_quality_details: Mapping[str, Any] | None = None,
    feature_schema_version: str = "fallback-v1",
    input_snapshot_id: str | None = None,
    revision_no: int = 0,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Build a contract row when a model cannot pass its normal quality gate.

    This path is deliberately separate from ``prediction_and_audit``.  It is
    used for the approved operational fallback/bootstrap policy and never
    pretends that an unavailable peer artifact produced a valid model signal.
    """
    if task not in {"task2", "task3"} or horizon not in {"intraday", "next_day"}:
        raise PredictionAdapterError("unsupported task horizon")
    if input_interval not in {"1m", "5m", "10m", "30m"}:
        raise PredictionAdapterError("unsupported input interval")
    if not isinstance(source, str) or not source.strip() or revision_no < 0:
        raise PredictionAdapterError("invalid source or revision")
    if not isinstance(model_version, str) or not model_version.strip():
        raise PredictionAdapterError("model_version is required")
    if input_quality not in {"healthy", "degraded", "invalid", "unknown"}:
        raise PredictionAdapterError("invalid input_quality")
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
        "prediction_source": "fallback",
        "input_quality": input_quality,
        "input_quality_details": dict(input_quality_details or {}),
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
        "feature_schema_version": feature_schema_version,
        "error_message": reason,
    }
    return row, audit


def blocked_fallback_and_audit(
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
    input_interval: str,
    reason: str,
    input_quality: str,
    input_quality_details: Mapping[str, Any],
    input_snapshot_id: str,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Represent a due slot when even its approved fallback has no value.

    BLOCKED is permitted by the existing predictions contract without a
    fabricated label/value, and the fallback source keeps it out of accuracy.
    """
    if task not in {"task2", "task3"} or horizon not in {"intraday", "next_day"}:
        raise PredictionAdapterError("unsupported blocked fallback slot")
    if symbol not in {"ADVANC", "KBANK"} or input_interval not in {"1m", "5m", "10m", "30m"}:
        raise PredictionAdapterError("invalid blocked fallback identity")
    if input_quality not in {"healthy", "degraded", "invalid", "unknown"} or not reason.strip():
        raise PredictionAdapterError("invalid blocked fallback reason or quality")
    date.fromisoformat(target_trade_date)
    scheduled, deadline, issued = (
        _time(scheduled_at, "scheduled_at"),
        _time(deadline_at, "deadline_at"),
        _time(issued_at, "issued_at"),
    )
    _time(feature_cutoff_at, "feature_cutoff_at")
    if deadline <= scheduled:
        raise PredictionAdapterError("deadline must follow schedule")
    error = reason.strip()[:500]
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
        "scheduled_at": scheduled.isoformat(),
        "deadline_at": deadline.isoformat(),
        "feature_cutoff_at": feature_cutoff_at,
        "model_version": f"fallback-{task}-{horizon}-unavailable-v1",
        "prediction_source": "fallback",
        "input_quality": input_quality,
        "input_quality_details": dict(input_quality_details),
        "input_interval": input_interval,
        "prediction_label": None,
        "prediction_value": None,
        "prediction_probability": None,
        "status": "BLOCKED",
        "input_snapshot_id": input_snapshot_id,
        "error_message": error,
    }
    audit = {
        "prediction_id": prediction_id,
        "quality_status": "FAILED",
        "fallback_used": False,
        "fallback_reason": error,
        "attempt_no": 1,
        "deadline_met": issued < deadline,
        "feature_schema_version": release_for(task, horizon).release_ref,
        "error_message": error,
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
        "prediction_source": "peer_model",
        "input_quality": "invalid",
        "input_quality_details": {},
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
