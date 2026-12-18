"""Build and persist the active daily prediction slots.

The runner is intentionally independent from any one peer model.  A configured
model adapter may return a real output; an unavailable adapter follows the
approved, explicitly-audited last-good/bootstrap fallback policy instead.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field, replace
from datetime import UTC, date, datetime, time, timedelta
import hashlib
import json
import logging
import math
from typing import Any, Callable, Mapping, Protocol
from uuid import uuid4

LOG = logging.getLogger(__name__)

from .. import SOURCE
from ..market_data.contracts import DataKind, DataQuality, LogicalSlotIdentity, RuntimeDataContract, worst_quality
from .live_features import build_task3_features
from .model_adapters import ModelAdapterError
from ..manual.mt5_import import MT5_SOURCE
from .prediction_adapter import (
    PredictionAdapterError,
    blocked_fallback_and_audit,
    degraded_prediction_and_audit,
    prediction_and_audit,
)
from .prediction_schedule import (
    HORIZONS,
    PRIMARY_SYMBOLS,
    TASKS,
    THAI,
    PredictionSlot,
    ScheduleError,
    due_selection,
    previous_trading_day,
    release_for,
    slot_for,
    slot_state,
    slots_for_origin,
    slots_for_target_date,
)
from ..market_data.supabase_storage import StorageError, SupabaseStorage
from .trading_calendar import SetTradingCalendar, load_calendar


class PredictionRunError(RuntimeError):
    """The active prediction run cannot be represented safely."""


class ModelInputRejected(ModelAdapterError):
    """The model was not invoked because its live input contract failed."""

    failure_category = "input_quality_gate_failure"


class PredictionProvider(Protocol):
    def predict(self, context: "PredictionContext") -> Mapping[str, Any]: ...


@dataclass(frozen=True)
class PredictionContext:
    task: str
    horizon: str
    symbol: str
    origin_trade_date: str
    target_trade_date: str
    scheduled_at: str
    deadline_at: str
    feature_cutoff_at: str
    issued_at: str
    latest_price: float | None
    last_bar_end: str
    features: Mapping[str, Any]
    last_bar_complete: bool
    input_quality: str
    input_quality_details: Mapping[str, Any]
    calendar_dates: tuple[str, ...]
    latest_observation: Mapping[str, Any] | None
    previous_prediction: Mapping[str, Any] | None
    input_source: str
    input_contract: RuntimeDataContract


def _aware(moment: datetime) -> datetime:
    if moment.tzinfo is None:
        raise PredictionRunError("runner clock must be timezone-aware")
    return moment.astimezone(THAI)


def _calendar_dates(calendar: SetTradingCalendar, origin: date) -> tuple[str, ...]:
    """Materialize known trading dates for the Task 3 calendar adapter."""
    dates: list[str] = []
    start = date(origin.year, 1, 1)
    end = date(origin.year, 12, 31)
    current = start
    while current <= end:
        if calendar.is_trading_day(current):
            dates.append(current.isoformat())
        current += timedelta(days=1)
    return tuple(dates)


def _snapshot_id(context: PredictionContext) -> str:
    payload = {
        "task": context.task,
        "horizon": context.horizon,
        "symbol": context.symbol,
        "origin_trade_date": context.origin_trade_date,
        "target_trade_date": context.target_trade_date,
        "feature_cutoff_at": context.feature_cutoff_at,
        "latest_price": context.latest_price,
        "last_bar_end": context.last_bar_end,
        "latest_observation": context.latest_observation,
        "input_source": context.input_source,
        "features": dict(context.features),
        "input_quality": context.input_quality,
        "input_quality_details": dict(context.input_quality_details),
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True, default=str, separators=(",", ":")).encode()).hexdigest()


def _numeric(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) and result > 0 else None


def _slot_key(slot: PredictionSlot) -> tuple[str, str, str, str, str]:
    return (
        slot.source, slot.task, slot.horizon, slot.symbol,
        slot.origin_trade_date.isoformat(),
    )


def _matches_slot(row: Mapping[str, Any], slot: PredictionSlot) -> bool:
    return (
        row.get("source", SOURCE) == slot.source
        and row.get("task") == slot.task
        and row.get("prediction_horizon") == slot.horizon
        and row.get("symbol") == slot.symbol
        and row.get("target_trade_date") == slot.target_trade_date.isoformat()
        and row.get("origin_trade_date") in {None, slot.origin_trade_date.isoformat()}
    )


def _slot_manifest(
    storage: SupabaseStorage,
    *,
    target_dates: set[date],
    calendar: SetTradingCalendar,
    source: str,
    now: datetime,
    attempted: set[tuple[str, str, str, str, str]],
    dry_run: bool,
    execution_mode: str | None = None,
    run_id: str | None = None,
) -> list[dict[str, Any]]:
    """Read-only reconciliation of expected identities against stored rows."""
    manifests: list[dict[str, Any]] = []
    for target in sorted(target_dates):
        entry: dict[str, Any] = {
            "target_trade_date": target.isoformat(),
            "slot_manifest_observed_at": now.isoformat(),
            "expected_slots": len(TASKS) * len(PRIMARY_SYMBOLS) * len(HORIZONS),
            "observation_only": True,
            "missed_semantics": (
                "manual recovery has no scheduled slot; absence is unknown"
                if source == MT5_SOURCE
                else "no stored row observed after deadline; scheduler invocation is unknown"
            ),
        }
        if execution_mode is not None:
            entry["execution_mode"] = execution_mode
        if run_id is not None:
            entry["run_id"] = run_id
        try:
            expected = slots_for_target_date(target, calendar=calendar, source=source)
        except Exception as error:
            entry.update({
                "status": "CALENDAR_UNAVAILABLE",
                "error": f"{type(error).__name__}: {error}",
                "slots": [],
            })
            manifests.append(entry)
            continue

        stored: list[Mapping[str, Any]] = []
        storage_error: str | None = None
        if hasattr(storage, "prediction_rows"):
            try:
                stored = storage.prediction_rows(
                    target_trade_date=target.isoformat(), source=source,
                    limit=500, include_audit=False,
                )
            except Exception as error:
                storage_error = type(error).__name__

        counts: dict[str, int] = {}
        slot_rows: list[dict[str, str]] = []
        for slot in expected:
            matches = [row for row in stored if _matches_slot(row, slot)]
            present = bool(matches)
            key = _slot_key(slot)
            if present:
                state = "PRESENT"
            elif key in attempted and dry_run:
                state = "SIMULATED"
            elif source == MT5_SOURCE:
                state = "UNKNOWN"
            elif storage_error or not hasattr(storage, "prediction_rows") or key in attempted:
                state = "UNKNOWN"
            else:
                state = slot_state(slot, now=now, present=False)
            counts[state] = counts.get(state, 0) + 1
            item = slot.as_dict(state=state)
            if present:
                latest = max(matches, key=lambda row: int(row.get("revision_no", 0)))
                if latest.get("status"):
                    item["prediction_status"] = str(latest["status"])
            slot_rows.append(item)
        entry.update({
            "status": "STORAGE_UNAVAILABLE" if storage_error else "OBSERVED",
            "state_counts": counts,
            "slots": slot_rows,
        })
        if storage_error:
            entry["error"] = storage_error
        manifests.append(entry)
    return manifests


def observe_prediction_slots(
    storage: SupabaseStorage,
    *,
    now: datetime | None = None,
    calendar: SetTradingCalendar | None = None,
    input_source: str = SOURCE,
) -> dict[str, Any]:
    """Read the current target-date slot grid without running or writing predictions."""
    observed_at = _aware(now or datetime.now(UTC)).astimezone(THAI)
    calendar = calendar or load_calendar()
    origin = observed_at.astimezone(THAI).date()
    targets = {origin}
    notes: list[str] = []
    try:
        targets.add(calendar.next_trading_day(origin))
    except Exception as error:
        notes.append(f"next_target_unavailable: {type(error).__name__}")
    try:
        targets.add(previous_trading_day(origin, calendar))
    except Exception as error:
        notes.append(f"prior_target_unavailable: {type(error).__name__}")
    return {
        "slot_manifest_observed_at": observed_at.isoformat(),
        "slot_manifest": _slot_manifest(
            storage,
            target_dates=targets,
            calendar=calendar,
            source=input_source,
            now=observed_at,
            attempted=set(),
            dry_run=False,
        ),
        "slot_manifest_notes": notes,
        "manifest_only": True,
    }


def _fallback_output(context: PredictionContext) -> tuple[dict[str, Any], str]:
    prior = context.previous_prediction or {}
    if context.task == "task2":
        if prior.get("prediction_label") not in {"Up", "Not Up"}:
            raise PredictionRunError("Task 2 has no valid prior prediction for fallback")
        label = prior["prediction_label"]
        probability = prior.get("prediction_probability")
        if not isinstance(probability, (int, float)) or not 0 <= probability <= 1:
            raise PredictionRunError("Task 2 prior prediction has no valid probability")
        reason = "model_or_feature_unavailable; last_valid_prediction"
        return {"symbol": context.symbol, "label": label, "probability_up": probability}, reason
    value = _numeric(prior.get("prediction_value"))
    if value is None:
        raise PredictionRunError(f"{context.symbol} Task 3 has no valid prior prediction for fallback")
    reason = f"model_or_feature_unavailable; last_valid_prediction={prior.get('issued_at', 'unknown')}"
    return {"symbol": context.symbol, "predicted_close": value}, reason


def real_model_accuracy_eligible(prediction: Mapping[str, Any], audit: Mapping[str, Any] | None) -> bool:
    """Strict inclusion gate for live peer-model accuracy populations."""
    details = prediction.get("input_quality_details")
    return bool(
        isinstance(details, Mapping)
        and details.get("execution_mode") == "LIVE"
        and prediction.get("prediction_source") == "peer_model"
        and prediction.get("status") == "PREDICTED"
        and prediction.get("input_quality") == "healthy"
        and isinstance(audit, Mapping)
        and audit.get("quality_status") == "PASS"
        and audit.get("fallback_used") is False
        and audit.get("deadline_met") is True
    )


def _execution_mode(input_source: str, dry_run: bool) -> str:
    if dry_run:
        return "REPLAY"
    return "MANUAL_RECOVERY" if input_source == MT5_SOURCE else "LIVE"


def _provider_output(provider: PredictionProvider | Callable[[PredictionContext], Mapping[str, Any]], context: PredictionContext) -> Mapping[str, Any]:
    if hasattr(provider, "predict"):
        return provider.predict(context)  # type: ignore[union-attr]
    return provider(context)


def _validate_model_input(context: PredictionContext) -> None:
    """Fail closed unless the peer release's required input is verified.

    None of the currently mounted live adapters documents tolerance for
    degraded polling snapshots. Task 3 next-day B0 needs a verified close bar;
    the other releases need a feature snapshot as well.
    """
    if context.task == "task3":
        try:
            context.input_contract.require(DataKind.TRUE_1M_BAR)
        except ValueError as error:
            raise ModelInputRejected(str(error)) from error
        if not context.last_bar_complete:
            raise ModelInputRejected("Task 3 requires a verified complete final 1-minute bar")
    if context.input_quality != "healthy":
        raise ModelInputRejected(f"model input quality is {context.input_quality}")
    if not (context.task == "task3" and context.horizon == "next_day") and not context.features:
        raise ModelInputRejected(f"{context.task} {context.horizon} feature snapshot is unavailable")


def _context_for(
    storage: SupabaseStorage,
    *,
    task: str,
    horizon: str,
    symbol: str,
    origin: date,
    target: date,
    issued: datetime,
    calendar: SetTradingCalendar,
    input_source: str = SOURCE,
) -> PredictionContext:
    slot = slot_for(
        source=input_source, task=task, horizon=horizon, symbol=symbol,
        origin=origin, calendar=calendar,
    )
    if target != slot.target_trade_date:
        raise PredictionRunError("requested target date differs from the SET schedule")
    cutoff = min(slot.feature_cutoff_at, issued)
    if input_source == MT5_SOURCE:
        latest = storage.latest_manual_mt5_bar(
            symbol, trade_date=origin.isoformat(), cutoff_at=cutoff.isoformat(),
        )
        latest_price = _numeric(latest.get("close")) if latest else None
    else:
        latest = storage.latest_observation(
            symbol, cutoff_at=cutoff.isoformat(),
            received_before=cutoff.isoformat(),
            source=input_source,
        )
        latest_price = _numeric(latest.get("price")) if latest else None
    last_bar_end = datetime.combine(origin, time.min, tzinfo=THAI).isoformat()
    if latest and input_source == MT5_SOURCE and latest.get("bar_end"):
        last_bar_end = str(latest["bar_end"])
    elif latest and latest.get("observation_time"):
        try:
            observed = datetime.fromisoformat(str(latest["observation_time"]).replace("Z", "+00:00"))
            if observed.tzinfo is None:
                raise ValueError("observation_time has no timezone")
            last_bar_end = (observed.astimezone(THAI) + timedelta(minutes=1)).isoformat()
        except (TypeError, ValueError):
            last_bar_end = datetime.combine(origin, time.min, tzinfo=THAI).isoformat()
    try:
        previous = storage.latest_prediction(
            symbol, task, horizon, issued_before=issued.isoformat(), source=input_source,
        )
    except TypeError:  # Backward-compatible lightweight test/replay storage.
        previous = storage.latest_prediction(symbol, task, horizon, issued_before=issued.isoformat())
    features: Mapping[str, Any] = {}
    input_quality = "unknown"
    input_quality_details: Mapping[str, Any] = {}
    feature_reason = {
        "task2": "requires_frozen_30m_feature_snapshot_and_official_close_history",
        "task3": "requires_verified_complete_1m_ohlc_and_history",
    }[task]
    if latest and input_source == MT5_SOURCE:
        # The storage method queries interval=1m; manual provenance is still
        # carried separately and never implies a live or official source.
        bar_kind = DataKind.TRUE_1M_BAR
        latest_end = str(latest.get("bar_end", ""))
        bar_end = datetime.fromisoformat(latest_end.replace("Z", "+00:00")).astimezone(THAI)
        reasons = []
        if latest.get("is_complete") is not True:
            reasons.append("manual_bar_incomplete")
        if latest.get("timezone_verified") is not True:
            reasons.append("manual_bar_timezone_unverified")
        if latest.get("is_set_trading_window") is not True:
            reasons.append("manual_bar_outside_set_continuous_session")
        if task == "task3":
            if latest_price is None:
                reasons.append("task3_bar_close_not_positive")
            if bar_end.date() != origin:
                reasons.append("task3_bar_date_mismatch")
            elif bar_end > cutoff:
                reasons.append("task3_bar_after_feature_cutoff")
            else:
                if horizon == "next_day" and bar_end != slot.feature_cutoff_at:
                    reasons.append("task3_next_day_anchor_not_at_15_59")
                if cutoff - bar_end > timedelta(minutes=15):
                    reasons.append("task3_bar_stale_over_15_minutes")
        last_complete = not reasons
        input_contract = RuntimeDataContract(
            kind=bar_kind, provenance=MT5_SOURCE,
            source_data_time=datetime.fromisoformat(latest_end.replace("Z", "+00:00")),
            quality=DataQuality.HEALTHY if last_complete else DataQuality.INVALID,
        )
        input_quality = input_contract.quality.value
        input_quality_details = {
            "provider": "mt5", "source_type": "manual_import", "is_live": False,
            "feature_snapshot": "unavailable", "source_data_time": latest_end,
            "raw_sha256": latest.get("raw_sha256"),
            "reason": ";".join(reasons) or None,
        }
    elif latest:
        source_time = datetime.fromisoformat(str(latest["source_data_time"]).replace("Z", "+00:00"))
        input_contract = RuntimeDataContract(
            kind=DataKind.QUOTE_SNAPSHOT, provenance=input_source,
            source_data_time=source_time, quality=DataQuality.DEGRADED,
            received_time=(datetime.fromisoformat(str(latest["received_time"]).replace("Z", "+00:00"))
                           if latest.get("received_time") else None),
        )
        input_quality = input_contract.quality.value
        input_quality_details = {
            "source": input_source,
            "reason": "quote_snapshot_is_not_a_confirmed_complete_1m_ohlc_bar",
            "feature_snapshot": "unavailable",
            "feature_snapshot_reason": feature_reason,
            "source_data_time": latest.get("source_data_time"),
            "observation_time": latest.get("observation_time"),
        }
    else:
        input_contract = RuntimeDataContract(
            kind=DataKind.UNKNOWN, provenance=input_source, source_data_time=cutoff,
            quality=DataQuality.UNKNOWN,
        )
        input_quality_details = {
            "source": input_source,
            "feature_snapshot": "unavailable",
            "feature_snapshot_reason": feature_reason,
            "reason": "no_successful_observation_at_or_before_feature_cutoff",
        }
    if task == "task3" and horizon == "intraday" and hasattr(storage, "outcome_rows") and hasattr(storage, "candle_rows"):
        try:
            features = build_task3_features(
                storage, symbol, origin, cutoff=cutoff.time(), received_before=cutoff.isoformat(),
                source=input_source,
            )
            input_quality = worst_quality(input_quality, "healthy").value
            input_quality_details = {**input_quality_details, "feature_snapshot": "validated"}
        except StorageError:
            raise
        except Exception as error:
            # The caller records the unavailable feature snapshot through the
            # model adapter fallback; no future data is fetched here.
            features = {}
            input_quality = "invalid" if isinstance(error, ModelAdapterError) else "unknown"
            input_quality_details = {
                **input_quality_details,
                "feature_snapshot_error": (
                    str(error)[:240] if isinstance(error, ModelAdapterError)
                    else type(error).__name__
                ),
            }
    return PredictionContext(
        task=task,
        horizon=horizon,
        symbol=symbol,
        origin_trade_date=origin.isoformat(),
        target_trade_date=slot.target_trade_date.isoformat(),
        scheduled_at=slot.scheduled_at.isoformat(),
        deadline_at=slot.deadline_at.isoformat(),
        feature_cutoff_at=cutoff.isoformat(),
        issued_at=issued.isoformat(),
        latest_price=latest_price,
        last_bar_end=last_bar_end,
        features=features,
        last_bar_complete=(input_contract.kind is DataKind.TRUE_1M_BAR
                           and input_contract.quality is DataQuality.HEALTHY),
        input_quality=input_quality,
        input_quality_details=input_quality_details,
        calendar_dates=_calendar_dates(calendar, origin),
        latest_observation=latest,
        previous_prediction=previous,
        input_source=input_source,
        input_contract=input_contract,
    )


def run_prediction_batch(
    storage: SupabaseStorage,
    *,
    now: datetime | None = None,
    origin_trade_date: date | None = None,
    providers: Mapping[tuple[str, str], PredictionProvider | Callable[[PredictionContext], Mapping[str, Any]]] | None = None,
    calendar: SetTradingCalendar | None = None,
    dry_run: bool = False,
    horizons: tuple[str, ...] = HORIZONS,
    tasks: tuple[str, ...] = TASKS,
    revise: bool = False,
    input_source: str = SOURCE,
    execution_mode: str | None = None,
) -> dict[str, Any]:
    """Create selected prediction slots; a repeated job never overwrites a row.

    ``dry_run`` executes the complete contract without writing either ledger.
    This is the pre-market verification path used when SET is closed.
    """
    clock = _aware(now or datetime.now(UTC))
    calendar = calendar or load_calendar()
    origin = origin_trade_date or clock.date()
    if not calendar.is_trading_day(origin):
        raise PredictionRunError(f"origin date is not a known SET trading day: {origin}")
    if input_source not in {SOURCE, MT5_SOURCE}:
        raise PredictionRunError("unsupported prediction input source")
    if set(tasks) - set(TASKS):
        raise PredictionRunError("unsupported prediction task selection")
    mode = execution_mode or _execution_mode(input_source, dry_run)
    if mode not in {"LIVE", "REPLAY", "MANUAL_RECOVERY"}:
        raise PredictionRunError("unsupported prediction execution mode")
    if ((mode == "REPLAY") != dry_run
            or (mode == "LIVE" and input_source != SOURCE)
            or (mode == "MANUAL_RECOVERY" and input_source != MT5_SOURCE)):
        raise PredictionRunError("execution mode does not match source and persistence intent")
    try:
        requested_slots = slots_for_origin(
            origin, calendar=calendar, source=input_source,
            horizons=horizons, tasks=tasks, symbols=PRIMARY_SYMBOLS,
        )
    except ScheduleError as error:
        raise PredictionRunError("unsupported prediction schedule selection") from error
    slots_by_key = {
        (slot.horizon, slot.task, slot.symbol): slot for slot in requested_slots
    }
    providers = providers or {}
    rows: list[dict[str, Any]] = []
    audits: list[dict[str, Any]] = []
    errors: list[str] = []
    run_id = str(uuid4())
    completed_writes = 0

    def persist_slot(row: dict[str, Any], audit: dict[str, Any], slot: PredictionSlot) -> bool:
        nonlocal completed_writes
        details = dict(row.get("input_quality_details") or {})
        details.update({"execution_mode": mode, "run_id": run_id})
        row["input_quality_details"] = details
        if dry_run:
            return True
        try:
            storage.insert_prediction(row)
            storage.insert_prediction_audit(audit, task=slot.task)
        except Exception as error:
            errors.append(
                f"{slot.source}/{slot.task}/{slot.horizon}/{slot.symbol}: "
                f"persistence outcome unknown ({type(error).__name__})"
            )
            generated_slots.add(_slot_key(slot))
            return False
        completed_writes += 1
        return True

    skipped = 0
    generated_slots: set[tuple[str, str, str, str, str]] = set()
    for horizon in horizons:
        target = slots_by_key[(horizon, tasks[0], PRIMARY_SYMBOLS[0])].target_trade_date
        try:
            existing_rows = (
                storage.prediction_rows(
                target_trade_date=target.isoformat(), source=input_source,
                limit=500, include_audit=True,
            )
                if not dry_run and hasattr(storage, "prediction_rows") else []
            )
        except Exception as error:
            for task in tasks:
                for symbol in PRIMARY_SYMBOLS:
                    slot = slots_by_key[(horizon, task, symbol)]
                    generated_slots.add(_slot_key(slot))
                    errors.append(
                        f"{slot.source}/{task}/{horizon}/{symbol}: "
                        f"slot lookup outcome unknown ({type(error).__name__})"
                    )
            continue
        for task in tasks:
            for symbol in PRIMARY_SYMBOLS:
                slot = slots_by_key[(horizon, task, symbol)]
                slot_identity = LogicalSlotIdentity(
                    task, horizon, symbol, origin.isoformat(), source=input_source,
                )
                slot_target = slot.target_trade_date
                slot_rows = [
                    item for item in existing_rows
                    if item.get("symbol") == slot_identity.symbol
                    and item.get("task") == slot_identity.task
                    and item.get("prediction_horizon") == slot_identity.horizon
                    and item.get("target_trade_date") == slot_target.isoformat()
                    and item.get("source", SOURCE) == slot_identity.source
                    # Null origin is a pre-M4 row. The target/horizon pair is
                    # enough to recover that scheduled slot without backfilling it.
                    and item.get("origin_trade_date") in {None, slot_identity.origin_trade_date}
                ]
                same_source_row = max(
                    slot_rows, key=lambda item: int(item.get("revision_no", 0)), default=None,
                )
                prior_row = same_source_row
                if same_source_row and not revise:
                    prior_row = same_source_row
                    if not prior_row.get("prediction_audit"):
                        committed_at = prior_row.get("created_at")
                        deadline_met = bool(
                            committed_at and datetime.fromisoformat(committed_at.replace("Z", "+00:00"))
                            < datetime.fromisoformat(prior_row["deadline_at"].replace("Z", "+00:00"))
                        )
                        status = prior_row.get("status")
                        prediction_source = prior_row.get("prediction_source")
                        model_version = prior_row.get("model_version") or ""
                        if prediction_source in {"peer_model", "baseline", "fallback"}:
                            fallback_used = prediction_source == "fallback"
                            provenance_unknown = False
                        else:
                            fallback_used = model_version.startswith("fallback-")
                            provenance_unknown = not fallback_used
                        # Recovery cannot establish that the original audit passed
                        # or that the prediction met its delivery deadline.
                        quality_status = "FAILED" if status in {"FAILED", "BLOCKED"} else "DEGRADED"
                        recovery_reason = "audit_recovered_after_partial_write"
                        recovery_error = "Original audit was missing; delivery time cannot be established"
                        if provenance_unknown:
                            recovery_reason += "; prediction_provenance_unknown"
                            recovery_error += "; persisted prediction provenance is unknown"
                        try:
                            storage.insert_prediction_audit({
                            "prediction_id": prior_row["prediction_id"],
                            "quality_status": quality_status,
                            "fallback_used": fallback_used,
                            "fallback_reason": recovery_reason,
                            "attempt_no": 2,
                            "deadline_met": deadline_met,
                            "feature_schema_version": "audit-recovery-v1",
                            "error_message": recovery_error,
                            }, task=slot.task)
                        except Exception as error:
                            generated_slots.add(_slot_key(slot))
                            errors.append(
                                f"{slot.source}/{task}/{horizon}/{symbol}: "
                                f"audit recovery outcome unknown ({type(error).__name__})"
                            )
                            continue
                    skipped += 1
                    continue
                slot_issued = _aware(datetime.now(UTC)) if now is None else clock
                slot_cutoff = min(slot.feature_cutoff_at, slot_issued)
                slot_scheduled = slot.scheduled_at
                slot_deadline = slot.deadline_at
                try:
                    context = _context_for(
                        storage,
                        task=task,
                        horizon=horizon,
                        symbol=symbol,
                        origin=origin,
                        target=slot_target,
                        issued=slot_issued,
                        calendar=calendar,
                        input_source=input_source,
                    )
                    snapshot_id = _snapshot_id(context)
                except StorageError as error:
                    generated_slots.add(_slot_key(slot))
                    errors.append(
                        f"{slot.source}/{task}/{horizon}/{symbol}: "
                        f"input read outcome unknown ({type(error).__name__})"
                    )
                    continue
                except Exception as error:
                    detail = f"{type(error).__name__}: {error}"[:240]
                    quality = "invalid" if isinstance(error, (ValueError, TypeError)) else "unknown"
                    row, audit = blocked_fallback_and_audit(
                        task,
                        horizon,
                        symbol,
                        source=input_source,
                        target_trade_date=slot_target.isoformat(),
                        scheduled_at=slot_scheduled.isoformat(),
                        deadline_at=slot_deadline.isoformat(),
                        feature_cutoff_at=slot_cutoff.isoformat(),
                        issued_at=slot_issued.isoformat(),
                        input_interval=release_for(task, horizon).input_interval,
                        reason=f"input_context_or_snapshot_unavailable: {detail}",
                        input_quality=quality,
                        input_quality_details={
                            "source": input_source,
                            "reason": "input_context_or_snapshot_unavailable",
                            "failure_category": "invalid_input_context",
                            "error": detail,
                        },
                        input_snapshot_id=None,
                    )
                    if prior_row:
                        row["revision_no"] = int(prior_row["revision_no"]) + 1
                        row["supersedes_prediction_id"] = prior_row["prediction_id"]
                    row["origin_trade_date"] = slot_identity.origin_trade_date
                    rows.append(row)
                    audits.append(audit)
                    generated_slots.add(_slot_key(slot))
                    persist_slot(row, audit, slot)
                    continue
                provider = providers.get((task, horizon))
                try:
                    if provider is None:
                        raise ModelAdapterError("no model adapter configured")
                    _validate_model_input(context)
                    output = dict(_provider_output(provider, context))
                    output.setdefault("symbol", symbol)
                    if output["symbol"] != symbol:
                        raise PredictionAdapterError("model output symbol does not match requested slot")
                    context = replace(context, issued_at=(
                        _aware(datetime.now(UTC)) if now is None else clock
                    ).isoformat())
                    row, audit = prediction_and_audit(
                        task,
                        horizon,
                        output,
                        source=input_source,
                        target_trade_date=context.target_trade_date,
                        scheduled_at=context.scheduled_at,
                        deadline_at=context.deadline_at,
                        feature_cutoff_at=context.feature_cutoff_at,
                        issued_at=context.issued_at,
                        input_snapshot_id=snapshot_id,
                        fallback_reason=("polling-derived input; minute OHLCV parity unverified"
                                         if task == "task3" and input_source == SOURCE else "pre-deadline partial 30m input"
                                         if task == "task2" and horizon == "intraday" else None),
                        model_version=output.get("model_version"),
                        prediction_source=str(output.get("prediction_source", "peer_model")),
                        input_quality=context.input_quality,
                        input_quality_details=context.input_quality_details,
                    )
                except Exception as error:
                    failure_category = (
                        "model_output_invalid" if isinstance(error, PredictionAdapterError)
                        else getattr(error, "failure_category", "model_or_artifact_failure")
                    )
                    context = replace(context, input_quality_details={
                        **context.input_quality_details,
                        "model_failure_category": failure_category,
                        "model_error_type": type(error).__name__,
                    })
                    try:
                        output, reason = _fallback_output(context)
                        context = replace(context, issued_at=(
                            _aware(datetime.now(UTC)) if now is None else clock
                        ).isoformat())
                        row, audit = degraded_prediction_and_audit(
                            task,
                            horizon,
                            output,
                            source=input_source,
                            target_trade_date=context.target_trade_date,
                            scheduled_at=context.scheduled_at,
                            deadline_at=context.deadline_at,
                            feature_cutoff_at=context.feature_cutoff_at,
                            issued_at=context.issued_at,
                            input_interval=release_for(task, horizon).input_interval,
                            model_version=f"fallback-{task}-{horizon}-v1",
                            fallback_reason=f"{reason}; cause={type(error).__name__}",
                            input_quality=context.input_quality,
                            input_quality_details=context.input_quality_details,
                            feature_schema_version=release_for(task, horizon).release_ref,
                            input_snapshot_id=snapshot_id,
                        )
                    except PredictionRunError as fallback_error:
                        context = replace(context, issued_at=(
                            _aware(datetime.now(UTC)) if now is None else clock
                        ).isoformat())
                        row, audit = blocked_fallback_and_audit(
                            task,
                            horizon,
                            symbol,
                            source=input_source,
                            target_trade_date=context.target_trade_date,
                            scheduled_at=context.scheduled_at,
                            deadline_at=context.deadline_at,
                            feature_cutoff_at=context.feature_cutoff_at,
                            issued_at=context.issued_at,
                            input_interval=release_for(task, horizon).input_interval,
                            reason=f"approved_fallback_unavailable: {fallback_error}",
                            input_quality=context.input_quality,
                            input_quality_details=context.input_quality_details,
                            input_snapshot_id=snapshot_id,
                        )
                if prior_row:
                    row["revision_no"] = int(prior_row["revision_no"]) + 1
                    row["supersedes_prediction_id"] = prior_row["prediction_id"]
                row["origin_trade_date"] = slot_identity.origin_trade_date
                rows.append(row)
                audits.append(audit)
                generated_slots.add(_slot_key(slot))
                persist_slot(row, audit, slot)

    counts: dict[str, int] = {}
    for row in rows:
        counts[row["status"]] = counts.get(row["status"], 0) + 1
    status = "error" if errors else "degraded" if any(
        counts.get(name, 0) for name in ("PREDICTED_DEGRADED", "LATE", "BLOCKED")
    ) else "ok"
    manifest_targets = {origin, *(slot.target_trade_date for slot in requested_slots)}
    manifest_notes: list[str] = []
    try:
        manifest_targets.add(previous_trading_day(origin, calendar))
    except ScheduleError as error:
        manifest_notes.append(f"prior_target_unavailable: {error}")
    observed_at = clock if now is not None else _aware(datetime.now(UTC))
    manifest = _slot_manifest(
        storage,
        target_dates=manifest_targets,
        calendar=calendar,
        source=input_source,
        now=observed_at,
        attempted=generated_slots,
        dry_run=dry_run,
        execution_mode=mode,
        run_id=run_id,
    )
    target_trade_dates = {
        horizon: slot_for(
            source=input_source, task=TASKS[0], horizon=horizon,
            symbol=PRIMARY_SYMBOLS[0], origin=origin, calendar=calendar,
        ).target_trade_date.isoformat()
        for horizon in HORIZONS
    }
    return {
        "status": status,
        "run_id": run_id,
        "dry_run": dry_run,
        "execution_mode": mode,
        "origin_trade_date": origin.isoformat(),
        "target_trade_dates": target_trade_dates,
        "expected_slots": len(horizons) * len(tasks) * len(PRIMARY_SYMBOLS),
        "rows_created": len(rows) if dry_run else completed_writes,
        "slots_already_present": skipped,
        "status_counts": counts,
        "errors": errors,
        "slot_manifest_observed_at": observed_at.isoformat(),
        "slot_manifest": manifest,
        "slot_manifest_notes": manifest_notes,
        "predictions": rows if dry_run else None,
        "audits": audits if dry_run else None,
    }


@dataclass(frozen=True)
class RoundAttempt:
    slot: Any
    release_state: str
    release_id: str | None
    release_reason: str | None
    input_reason: str | None
    reason: str | None
    input_state: str
    execution_status: str
    prediction: Any
    observed_at: datetime
    snapshot_id: str | None
    execution_mode: str
    event_cutoff_at: datetime | None = None
    receipt_cutoff_at: datetime | None = None

    def as_dict(self) -> dict:
        return {**self.slot.as_dict(), "release_state": self.release_state,
                "release_id": self.release_id, "release_reason": self.release_reason,
                "input_reason": self.input_reason, "reason": self.reason,
                "input_state": self.input_state, "execution_status": self.execution_status,
                "prediction": asdict(self.prediction) if self.prediction is not None else None,
                "observed_at": self.observed_at.isoformat(), "snapshot_id": self.snapshot_id,
                "execution_mode": self.execution_mode,
                "result_availability": "LOCAL_ONLY" if self.prediction is not None else "NONE",
                "persisted": False, "real_model_accuracy_eligible": False}


@dataclass
class RoundRunState:
    """Process-local snapshots and uncertain writes, reconciled with the durable ledger."""

    snapshots: dict = field(default_factory=dict)
    prepared: dict = field(default_factory=dict)
    successes: dict = field(default_factory=dict)
    attempts: list[RoundAttempt] = field(default_factory=list)
    execution_mode: str | None = None
    pending_writes: dict = field(default_factory=dict)
    persisted_successes: dict = field(default_factory=dict)


def _round_moment(value: Any) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return result if result.tzinfo is not None and result.utcoffset() is not None else None


def _round_success_is_on_time(row: dict, slot: Any) -> bool:
    created, issued, deadline = (_round_moment(row.get(key)) for key in ("created_at", "issued_at", "deadline_at"))
    return bool(
        row.get("contract_version") == slot.contract_version
        and row.get("trade_date") == slot.trade_date.isoformat()
        and row.get("symbol") == slot.symbol and row.get("task") == slot.task
        and row.get("round") == slot.round
        and row.get("execution_status") == "SUCCEEDED"
        and row.get("release_state") == "READY" and row.get("input_state") == "READY"
        and row.get("execution_mode") == "LIVE" and isinstance(row.get("release_id"), str)
        and bool(row["release_id"].strip()) and created is not None and issued is not None
        and deadline == slot.deadline_at and issued <= created
        and issued.astimezone(THAI) < slot.deadline_at and created.astimezone(THAI) < slot.deadline_at
        and ((slot.task == "task2" and row.get("prediction_label") in {"Up", "Not Up"})
             or (slot.task == "task3" and _numeric(row.get("predicted_close")) is not None))
    )


def _stored_round_row(row: dict, slot: Any) -> dict:
    eligible = _round_success_is_on_time(row, slot)
    audit = row.get("audit") if isinstance(row.get("audit"), dict) else {}
    warning = audit.get("input_reason")
    degraded = isinstance(warning, str) and warning.startswith("authorized_incomplete_inputs:")
    prediction = None
    if eligible:
        prediction = ({"label": row["prediction_label"], "probability_up": row.get("probability_up")}
                      if slot.task == "task2" else {"predicted_close": row["predicted_close"],
                          "model_metadata": audit.get("model_metadata"),
                          "input_warning": audit.get("prediction_warning")})
    return {**slot.as_dict(), "attempt_id": row.get("attempt_id"), "request_key": row.get("request_key"),
            "revision_no": row.get("revision_no"), "audit": audit,
            "source_provenance": audit.get("source_provenance"),
            "model_metadata": audit.get("model_metadata"),
            "prediction_label": row.get("prediction_label"), "probability_up": row.get("probability_up"),
            "predicted_close": row.get("predicted_close"),
            "release_state": row.get("release_state"), "release_id": row.get("release_id"),
            "release_reason": row.get("release_reason"), "input_state": row.get("input_state"),
            "execution_status": row.get("execution_status"), "execution_mode": row.get("execution_mode"),
            "issued_at": row.get("issued_at"), "created_at": row.get("created_at"),
            "prediction": prediction, "persisted": True,
            "input_quality": "DEGRADED" if degraded else "READY" if row.get("input_state") == "READY" else None,
            "input_warning": warning if degraded else None,
            "result_availability": "PERSISTED_ON_TIME" if eligible else
                "LATE_OR_UNVERIFIED" if row.get("execution_status") == "SUCCEEDED" else "NONE",
            "real_model_accuracy_eligible": eligible and not degraded}


def _deferred_live_row(request: dict, slot: Any) -> dict:
    """Expose a real, cutoff-checked inference retained for a later approved dispatch."""
    attempt = request["attempt"]
    audit = attempt.get("audit") if isinstance(attempt.get("audit"), dict) else {}
    warning = audit.get("input_reason")
    degraded = isinstance(warning, str) and warning.startswith("authorized_incomplete_inputs:")
    output = ({"label": attempt.get("prediction_label"), "probability_up": attempt.get("probability_up")}
              if slot.task == "task2" else {"predicted_close": attempt.get("predicted_close")})
    return {**request["slot"], **attempt, "attempt_id": request["attempt_id"],
        "request_key": request["request_key"], "snapshot_id": attempt.get("input_snapshot_id"),
        "source_provenance": audit.get("source_provenance"), "prediction": output,
        "persisted": True, "input_quality": "DEGRADED" if degraded else "READY",
        "input_warning": warning if degraded else None, "result_availability": "AWAITING_HOSTED_APPROVAL",
        "real_model_accuracy_eligible": False, "hosted_delivery": "HELD_FOR_APPROVAL",
        "canonical_request": request}


def _round_write_request(attempt: RoundAttempt, state: RoundRunState, *, queued_at: str,
                         request_key: str, attempt_id: str) -> dict:
    slot = attempt.slot
    saved = state.snapshots.get(slot.identity)
    snapshot = saved[1] if saved else None
    coverage = ([{"source": source, "symbol": symbol, "records": count}
                 for source, symbol, count in snapshot.coverage] if snapshot else [])
    provenance = ([{"source": record.source, "symbol": record.symbol,
                    "trade_date": record.trade_date, "event_start": record.event_start.isoformat(),
                    "event_end": record.event_end.isoformat(), "quality": record.quality,
                    "received_at": record.received_at.isoformat(), "ingested_at": record.ingested_at.isoformat(),
                    "content_hash": record.content_hash, "revision_id": record.revision_id,
                    "revision_no": record.revision_no} for record in snapshot.records] if snapshot else [])
    prediction = attempt.prediction
    attempt_payload = {
        "release_id": attempt.release_id, "release_state": attempt.release_state,
        "release_reason": attempt.release_reason, "input_state": attempt.input_state,
        "execution_status": attempt.execution_status, "execution_mode": attempt.execution_mode,
        "event_cutoff_at": (attempt.event_cutoff_at or slot.event_cutoff_at).isoformat(),
        "receipt_cutoff_at": (attempt.receipt_cutoff_at or slot.receipt_cutoff_at).isoformat(),
        "inference_start_at": slot.inference_start_at.isoformat(), "deadline_at": slot.deadline_at.isoformat(),
        "issued_at": attempt.observed_at.isoformat(), "input_snapshot_id": attempt.snapshot_id,
        "audit": {"snapshot_id": attempt.snapshot_id, "coverage": coverage,
                  "source_provenance": provenance, "execution_mode": attempt.execution_mode,
                  "reason": attempt.reason, "input_reason": attempt.input_reason,
                  "model_metadata": getattr(prediction, "model_metadata", None),
                  "prediction_warning": getattr(prediction, "input_warning", None),
                  "recovery": {"generated_at": attempt.observed_at.isoformat(),
                               "outbox_queued_at": queued_at,
                               "request_key_is_stable": True}},
        "prediction_label": getattr(prediction, "label", None),
        "probability_up": getattr(prediction, "probability_up", None),
        "predicted_close": getattr(prediction, "predicted_close", None),
    }
    slot_payload = {**slot.as_dict(), "readiness_state": attempt.release_state,
                    "readiness_reason": attempt.release_reason}
    return {"request_key": request_key, "attempt_id": attempt_id,
            "slot": slot_payload, "attempt": attempt_payload}


def _attempt_from_request(request: dict, slot: Any) -> RoundAttempt:
    """Rebuild the original local result from its durable RPC envelope."""
    from .model_adapters import Task2Result, Task3Result

    values = request["attempt"]
    audit = values.get("audit") or {}
    prediction = None
    if values.get("prediction_label") is not None:
        prediction = Task2Result(values["prediction_label"], values.get("probability_up"))
    elif values.get("predicted_close") is not None:
        prediction = Task3Result(float(values["predicted_close"]),
                                 input_warning=audit.get("prediction_warning"),
                                 model_metadata=audit.get("model_metadata"))
    observed = _round_moment(values.get("issued_at"))
    if observed is None:
        raise PredictionRunError("durable attempt has no valid original generated timestamp")
    return RoundAttempt(slot, values["release_state"], values.get("release_id"),
        values.get("release_reason"), audit.get("input_reason"), audit.get("reason"),
        values.get("input_state", "UNKNOWN"), values["execution_status"], prediction,
        observed, values.get("input_snapshot_id"), values["execution_mode"],
        _round_moment(values.get("event_cutoff_at")), _round_moment(values.get("receipt_cutoff_at")))


def _public_round_attempt(attempt: RoundAttempt, *, persistence_unknown: bool = False) -> dict:
    row = attempt.as_dict()
    if persistence_unknown:
        row.update({"prediction": None, "persisted": False,
                    "result_availability": "PERSISTENCE_UNKNOWN", "real_model_accuracy_eligible": False})
    return row


def record_round_request(storage, request):
    """Read back exact results before acknowledging; a timeout never triggers inference."""
    reader = getattr(storage, "find_prediction_round_attempt", None)
    if callable(reader):
        existing = reader(request)
        if existing is not None:
            return existing
    try:
        saved = storage.record_prediction_round_attempt(request)
    except StorageError:
        if callable(reader):
            existing = reader(request)
            if existing is not None:
                return existing
        raise
    if callable(reader):
        saved = reader(request)
        if saved is None:
            raise StorageError("prediction acknowledgement has no database readback")
    return saved


def run_round_batch(*, registry=None, provider=None, state: RoundRunState | None = None, storage=None,
                    outbox=None,
                    policy=None, trade_date: date | None = None, rounds: tuple[str, ...] | None = None,
                    execution_mode: str = "LIVE", now: datetime | None = None,
                    slot_keys: tuple[tuple, ...] | None = None, on_slot=None,
                    defer_delivery: bool = False) -> dict:
    """Run readiness-first and durably append every live attempt before exposing results.

    A supplied clock/date is exclusively an offline replay facility. In LIVE, the
    clock is sampled for each slot and after preparation, inference, and persistence.
    Replay remains local and never reads or writes the production ledger.
    """
    from .input_snapshot import SnapshotError, build_snapshot
    from .durable_outbox import DurablePredictionOutbox
    from .model_adapters import ReleaseRegistry, ReleaseState
    from .prediction_adapter import validate_round_result
    from .prediction_schedule import load_round_policy, round_slots_for_date

    if execution_mode not in {"LIVE", "REPLAY"}:
        raise PredictionRunError("unsupported round execution mode")
    if execution_mode == "LIVE" and (now is not None or trade_date is not None):
        raise PredictionRunError("live round execution requires the real clock and date")
    if execution_mode == "LIVE" and storage is None and not defer_delivery:
        raise PredictionRunError("live round execution requires durable storage")
    if now is not None:
        now = _aware(now)

    def clock():
        return now if now is not None else datetime.now(UTC).astimezone(THAI)

    policy = policy or load_round_policy()
    registry = registry if registry is not None else ReleaseRegistry()
    state = state if state is not None else RoundRunState()
    if state.execution_mode is not None and state.execution_mode != execution_mode:
        raise PredictionRunError("round retry state cannot mix LIVE and REPLAY")
    state.execution_mode = execution_mode
    if execution_mode == "LIVE" and (not isinstance(outbox, DurablePredictionOutbox) or not outbox.verified):
        raise PredictionRunError("live round execution requires a verified persistent prediction outbox")
    day = trade_date or clock().date()
    if rounds is not None and (not rounds or len(set(rounds)) != len(rounds)
                              or not set(rounds) <= {timing.name for timing in policy.timings}):
        raise PredictionRunError("unsupported round selection")
    slots = tuple(slot for slot in round_slots_for_date(day, policy=policy)
                  if rounds is None or slot.round in rounds)
    if slot_keys is not None:
        if not slot_keys or not set(slot_keys) <= {slot.identity for slot in slots}:
            raise PredictionRunError("invalid slot selection")
        slots = tuple(slot for slot in slots if slot.identity in slot_keys)
    rows: list[dict] = []
    reused = 0
    rows_created = 0
    rows_reconciled = 0
    latest_by_identity = {}
    ledger_read_failed = False
    if execution_mode == "LIVE" and not defer_delivery:
        try:
            existing = storage.complete_prediction_round_read(
                storage.prediction_round_attempts, identity=lambda row: row.get("attempt_id"),
                contract_version=policy.contract_version, trade_from=day.isoformat(),
                trade_to=day.isoformat(), symbol=None, task=None, round_name=None)
            for saved in existing:
                identity = tuple(saved.get(key) for key in
                                 ("contract_version", "trade_date", "symbol", "task", "round"))
                current = latest_by_identity.get(identity)
                if current is None or int(saved.get("revision_no", -1)) > int(current.get("revision_no", -1)):
                    latest_by_identity[identity] = saved
        except StorageError:
            # A read outage must not block independent slots; the outbox remains authoritative.
            ledger_read_failed = True
    reported = 0
    def report_new_rows():
        nonlocal reported
        while reported < len(rows):
            row = rows[reported]
            reported += 1
            if on_slot is not None:
                try:
                    on_slot(row)
                except Exception:
                    LOG.exception("Per-slot reporting failed")

    for slot in slots:
        report_new_rows()
        moment = clock()
        try:
            durable_request = outbox.get_pending(slot.identity) if execution_mode == "LIVE" else None
        except Exception as error:
            rows.append({**slot.as_dict(), "execution_status": "UNRESOLVED",
                "persistence_status": "OUTBOX_UNAVAILABLE", "result_availability": "PERSISTENCE_UNKNOWN",
                "reason": f"outbox_read_failed:{type(error).__name__}", "prediction": None,
                "persisted": False, "real_model_accuracy_eligible": False})
            continue
        staged = state.pending_writes.get(slot.identity)
        if durable_request is not None:
            attempt = _attempt_from_request(durable_request, slot)
            staged = (durable_request, attempt, True)
        elif staged is None:
            staged = None
        if staged is not None:
            request, attempt, submitted = staged
            if durable_request is None:
                try:
                    outbox.enqueue(slot.identity, request, queued_at=clock().isoformat())
                except Exception as error:
                    rows.append(_public_round_attempt(attempt, persistence_unknown=True))
                    rows[-1].update({"persistence_status": "OUTBOX_UNAVAILABLE",
                                     "reason": f"outbox_write_failed:{type(error).__name__}"})
                    continue
            state.pending_writes[slot.identity] = (request, attempt, True)
            if defer_delivery:
                rows.append(_deferred_live_row(request, slot))
                continue
            try:
                saved = record_round_request(storage, request)
                if (saved.get("attempt_id") != request["attempt_id"]
                        or _round_moment(saved.get("created_at")) is None):
                    raise StorageError("round attempt RPC returned incomplete persistence evidence")
                outbox.acknowledge(request["request_key"], acknowledged_at=clock().isoformat(),
                                   persisted_row=saved)
            except Exception as error:
                rows.append(_public_round_attempt(attempt, persistence_unknown=True))
                rows[-1].update({"persistence_status": "UNRESOLVED",
                                 "reason": f"persistence_failed:{type(error).__name__}"})
                continue
            state.pending_writes.pop(slot.identity, None)
            stored = _stored_round_row(saved, slot)
            rows.append(stored)
            latest_by_identity[slot.identity] = saved
            if not submitted:
                rows_created += 1
            else:
                rows_reconciled += 1
            if stored["result_availability"] == "PERSISTED_ON_TIME":
                state.persisted_successes[slot.identity] = stored
            reused += 1
            continue
        if slot.identity in state.persisted_successes:
            rows.append(state.persisted_successes[slot.identity])
            reused += 1
            continue
        if execution_mode == "LIVE":
            saved = latest_by_identity.get(slot.identity)
            if saved and _round_success_is_on_time(saved, slot):
                stored = _stored_round_row(saved, slot)
                state.persisted_successes[slot.identity] = stored
                rows.append(stored)
                reused += 1
                continue
        if execution_mode == "LIVE" and slot.identity not in latest_by_identity:
            confirmed = outbox.latest_confirmed(slot.identity)
            if confirmed is not None:
                request, evidence = confirmed
                saved = {**request["slot"], **request["attempt"], **evidence,
                         "attempt_id": request["attempt_id"], "request_key": request["request_key"]}
                stored = _stored_round_row(saved, slot)
                latest_by_identity[slot.identity] = saved
                if stored["result_availability"] == "PERSISTED_ON_TIME":
                    state.persisted_successes[slot.identity] = stored
                rows.append(stored)
                reused += 1
                continue
        if slot.identity in state.successes:
            rows.append(state.successes[slot.identity].as_dict())
            reused += 1
            continue
        claim = None
        if execution_mode == "LIVE":
            try:
                claim = outbox.reserve(slot.identity, claimed_at=clock().isoformat())
            except Exception as error:
                rows.append({**slot.as_dict(), "execution_status": "UNRESOLVED",
                    "persistence_status": "OUTBOX_UNAVAILABLE", "result_availability": "PERSISTENCE_UNKNOWN",
                    "reason": f"outbox_claim_failed:{type(error).__name__}", "prediction": None,
                    "persisted": False, "real_model_accuracy_eligible": False})
                continue
            if claim is None:
                rows.append({**slot.as_dict(), "execution_status": "UNRESOLVED",
                    "persistence_status": "INFERENCE_CLAIM_UNRESOLVED",
                    "result_availability": "PERSISTENCE_UNKNOWN",
                    "reason": "inference_claim_exists_without_durable_result", "prediction": None,
                    "persisted": False, "real_model_accuracy_eligible": False})
                continue
        readiness = registry.resolve(slot, policy)
        prior = latest_by_identity.get(slot.identity) if execution_mode == "LIVE" else None
        if (prior and readiness.state.value in {"PENDING_HANDOFF", "BLOCKED"}
                and prior.get("release_state") == readiness.state.value
                and prior.get("release_reason") == readiness.reason
                and prior.get("execution_status") == "SCHEDULED"
                and prior.get("input_state") == "UNKNOWN"):
            rows.append(_stored_round_row(prior, slot))
            reused += 1
            continue
        release, adapter = readiness.release, readiness.adapter
        reason = readiness.reason
        input_reason = None
        input_state, execution, output, snapshot = "UNKNOWN", "SCHEDULED", None, None
        event_cutoff_at = slot.event_cutoff_at
        receipt_cutoff_at = slot.receipt_cutoff_at
        if moment >= slot.deadline_at:
            execution, reason = "DEADLINE_MISSED", "deadline_expired"
        elif readiness.state == ReleaseState.READY and moment >= slot.preparation_at:
            event_cutoff_at = datetime.combine(day, release.event_cutoff, tzinfo=THAI)
            receipt_cutoff_at = datetime.combine(day, release.receipt_cutoff, tzinfo=THAI)
            if moment < slot.receipt_cutoff_at:
                reason = "awaiting_receipt_cutoff"
            else:
                try:
                    saved = state.snapshots.get(slot.identity)
                    if saved is not None:
                        saved_release, snapshot = saved
                        if saved_release != release:
                            raise SnapshotError("frozen_snapshot_release_changed")
                    else:
                        if provider is None:
                            raise SnapshotError("input_provider_missing")
                        snapshot = build_snapshot(provider, slot, release.inputs,
                            event_cutoff_at=datetime.combine(day, release.event_cutoff, tzinfo=THAI),
                            receipt_cutoff_at=datetime.combine(day, release.receipt_cutoff, tzinfo=THAI))
                        state.snapshots[slot.identity] = (release, snapshot)
                    input_state, reason = "READY", None
                except Exception as error:
                    input_state = "BLOCKED"
                    reason = str(error) if isinstance(error, SnapshotError) else f"input_read_failed:{type(error).__name__}"
                    input_reason = reason
                moment = clock()
                if moment >= slot.deadline_at:
                    execution, reason = "DEADLINE_MISSED", "deadline_expired"
                elif input_state == "READY" and moment >= slot.inference_start_at:
                    try:
                        cached = state.prepared.get(slot.identity)
                        prepared = cached[1] if cached and cached[0] == snapshot.snapshot_id else adapter.prepare(snapshot, release)
                        if clock() >= slot.deadline_at:
                            execution, reason = "DEADLINE_MISSED", "preparation_exceeded_deadline"
                        else:
                            output = validate_round_result(slot.task, adapter.predict(prepared, slot))
                            input_reason = getattr(output, "input_warning", None)
                            if snapshot is not None and any(r.quality != "healthy" for r in snapshot.records):
                                sources = ",".join(sorted({r.source for r in snapshot.records if r.quality != "healthy"}))
                                warning = f"authorized_incomplete_inputs: degraded source evidence ({sources})"
                                input_reason = f"{input_reason}; {warning}" if input_reason else warning
                            execution = "SUCCEEDED"
                            if clock() >= slot.deadline_at:
                                execution, reason, output = "LATE", "inference_exceeded_deadline", None
                    except SnapshotError as error:
                        input_state, execution, output = "BLOCKED", "FAILED", None
                        reason = input_reason = str(error)
                    except Exception as error:
                        execution, output, reason = "FAILED", None, f"adapter_failed:{type(error).__name__}"
                elif input_state == "READY":
                    reason = "awaiting_inference_start"
        observed_at = clock()
        if execution == "SUCCEEDED" and observed_at >= slot.deadline_at:
            execution, reason, output = "LATE", "inference_exceeded_deadline", None
        attempt = RoundAttempt(slot, readiness.state.value,
            getattr(release, "release_id", None), readiness.reason, input_reason, reason, input_state, execution,
            output, observed_at, snapshot.snapshot_id if snapshot is not None else None, execution_mode,
            event_cutoff_at, receipt_cutoff_at)
        state.attempts.append(attempt)
        if execution_mode == "REPLAY":
            if execution == "SUCCEEDED":
                state.successes[slot.identity] = attempt
            rows.append(attempt.as_dict())
            continue
        queued_at = clock().isoformat()
        request = _round_write_request(attempt, state, queued_at=queued_at,
            request_key=claim["request_key"], attempt_id=claim["attempt_id"])
        state.pending_writes[slot.identity] = (request, attempt, False)
        try:
            outbox.enqueue(slot.identity, request, queued_at=queued_at)
        except Exception as error:
            rows.append({**attempt.as_dict(), "persistence_status": "OUTBOX_UNAVAILABLE",
                "result_availability": "PERSISTENCE_UNKNOWN", "prediction": None,
                "persisted": False, "real_model_accuracy_eligible": False,
                "reason": f"outbox_write_failed:{type(error).__name__}"})
            continue
        state.pending_writes[slot.identity] = (request, attempt, True)
        if defer_delivery:
            rows.append(_deferred_live_row(request, slot))
            continue
        try:
            saved = record_round_request(storage, request)
            if (saved.get("attempt_id") != request["attempt_id"]
                    or _round_moment(saved.get("created_at")) is None):
                raise StorageError("round attempt RPC returned incomplete persistence evidence")
            outbox.acknowledge(request["request_key"], acknowledged_at=clock().isoformat(),
                               persisted_row=saved)
        except Exception as error:
            rows.append(_public_round_attempt(attempt, persistence_unknown=True))
            rows[-1].update({"persistence_status": "UNRESOLVED",
                             "reason": f"persistence_failed:{type(error).__name__}"})
            continue
        state.pending_writes.pop(slot.identity, None)
        stored = _stored_round_row(saved, slot)
        rows.append(stored)
        latest_by_identity[slot.identity] = saved
        rows_created += 1
        if stored["result_availability"] == "PERSISTED_ON_TIME":
            state.persisted_successes[slot.identity] = stored
    report_new_rows()
    unresolved = execution_mode == "LIVE" and not defer_delivery and any(
        not (row.get("execution_status") == "SUCCEEDED" and row.get("persisted") is True
             and row.get("result_availability") == "PERSISTED_ON_TIME") for row in rows)
    return {"status": ("market_closed" if not slots else "PARTIAL_FAILURE" if unresolved else
                        "PENDING_HOSTED_APPROVAL" if defer_delivery else "ok"),
            "contract_version": policy.contract_version, "trade_date": day.isoformat(),
            "expected_slots": len(slots), "slots": rows,
            "outputs_produced": sum(row["prediction"] is not None for row in rows),
            "outputs_reused": reused, "rows_created": rows_created, "rows_reconciled": rows_reconciled,
            "persistence": ("LOCAL_REPLAY" if execution_mode == "REPLAY" else
                            "DURABLE_LOCAL_OUTBOX_AWAITING_APPROVAL" if defer_delivery else "DURABLE_OUTBOX_RPC"),
            "ledger_read_failed": ledger_read_failed}
