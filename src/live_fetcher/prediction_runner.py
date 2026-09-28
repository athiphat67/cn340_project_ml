"""Build and persist the twelve daily prediction slots.

The runner is intentionally independent from any one peer model.  A configured
model adapter may return a real output; an unavailable adapter follows the
approved, explicitly-audited last-good/bootstrap fallback policy instead.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, time, timedelta
import hashlib
import json
import math
from typing import Any, Callable, Mapping, Protocol
from uuid import uuid4
from zoneinfo import ZoneInfo

from . import SOURCE, TIMEZONE
from .live_features import build_task3_features
from .model_adapters import ModelAdapterError
from .prediction_adapter import (
    PredictionAdapterError,
    degraded_prediction_and_audit,
    prediction_and_audit,
)
from .supabase_storage import SupabaseStorage
from .trading_calendar import SetTradingCalendar, load_calendar


THAI = ZoneInfo(TIMEZONE)
PRIMARY_SYMBOLS = ("ADVANC", "KBANK")
TASKS = ("task1", "task2", "task3")
HORIZONS = ("intraday", "next_day")
TASK_CUTOFFS = {"task1": time(15, 45), "task2": time(15, 50), "task3": time(15, 59)}
NEXT_DAY_CUTOFFS = {"task1": time(15, 45), "task2": time(16), "task3": time(16, 40)}
INTRADAY_SCHEDULE = {"task1": time(15, 46), "task2": time(15, 55), "task3": time(15, 59)}
TASK_INTERVALS = {"task1": "1m", "task2": "30m", "task3": "1m"}


class PredictionRunError(RuntimeError):
    """The twelve-slot run cannot be represented safely."""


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
    calendar_dates: tuple[str, ...]
    latest_observation: Mapping[str, Any] | None
    previous_prediction: Mapping[str, Any] | None


def _aware(moment: datetime) -> datetime:
    if moment.tzinfo is None:
        raise PredictionRunError("runner clock must be timezone-aware")
    return moment.astimezone(THAI)


def _at(day: date, moment: time) -> datetime:
    return datetime.combine(day, moment, tzinfo=THAI)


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
        "features": dict(context.features),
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


def _fallback_output(context: PredictionContext) -> tuple[dict[str, Any], str]:
    prior = context.previous_prediction or {}
    if context.task == "task1":
        label = prior.get("prediction_label") if prior.get("prediction_label") in {"Even", "Odd"} else "Even"
        probability = prior.get("prediction_probability")
        probability = float(probability) if isinstance(probability, (int, float)) and 0 <= probability <= 1 else 0.5
        reason = "model_or_feature_unavailable; bootstrap_neutral_task1" if not prior else "model_or_feature_unavailable; last_valid_prediction"
        return {"symbol": context.symbol, "predicted_label": label, "probability_odd": probability}, reason
    if context.task == "task2":
        label = prior.get("prediction_label") if prior.get("prediction_label") in {"Up", "Not Up"} else "Not Up"
        probability = prior.get("prediction_probability")
        probability = float(probability) if isinstance(probability, (int, float)) and 0 <= probability <= 1 else 0.5
        reason = "model_or_feature_unavailable; bootstrap_neutral_task2" if not prior else "model_or_feature_unavailable; last_valid_prediction"
        return {"symbol": context.symbol, "label": label, "probability_up": probability}, reason
    value = _numeric(prior.get("prediction_value")) or _numeric(context.latest_price)
    if value is None:
        raise PredictionRunError(f"{context.symbol} Task 3 has no positive price for fallback")
    if prior:
        reason = f"model_or_feature_unavailable; last_valid_prediction={prior.get('issued_at', 'unknown')}"
    else:
        observed_at = (context.latest_observation or {}).get("observation_time", "unknown")
        reason = f"model_or_feature_unavailable; latest_oanor_price_at={observed_at}"
    return {"symbol": context.symbol, "predicted_close": value}, reason


def _provider_output(provider: PredictionProvider | Callable[[PredictionContext], Mapping[str, Any]], context: PredictionContext) -> Mapping[str, Any]:
    if hasattr(provider, "predict"):
        return provider.predict(context)  # type: ignore[union-attr]
    return provider(context)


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
) -> PredictionContext:
    limit = TASK_CUTOFFS[task] if horizon == "intraday" else NEXT_DAY_CUTOFFS[task]
    cutoff = min(_at(origin, limit), issued)
    latest = storage.latest_observation(
        symbol, cutoff_at=cutoff.isoformat(),
        received_before=cutoff.isoformat(),
    )
    latest_price = _numeric(latest.get("price")) if latest else None
    last_bar_end = _at(origin, time.min).isoformat()
    if latest and latest.get("observation_time"):
        try:
            observed = datetime.fromisoformat(str(latest["observation_time"]).replace("Z", "+00:00"))
            if observed.tzinfo is None:
                raise ValueError("observation_time has no timezone")
            last_bar_end = (observed.astimezone(THAI) + timedelta(minutes=1)).isoformat()
        except (TypeError, ValueError):
            last_bar_end = _at(origin, time.min).isoformat()
    scheduled = _at(origin, INTRADAY_SCHEDULE[task] if horizon == "intraday" else time(17))
    deadline = _at(origin, time(16)) if horizon == "intraday" else _at(target, time(9, 30))
    previous = storage.latest_prediction(symbol, task, horizon, issued_before=issued.isoformat())
    features: Mapping[str, Any] = {}
    if task == "task3" and horizon == "intraday" and hasattr(storage, "outcome_rows") and hasattr(storage, "candle_rows"):
        try:
            features = build_task3_features(
                storage, symbol, origin, cutoff=cutoff.time(), received_before=cutoff.isoformat(),
            )
        except Exception:
            # The caller records the unavailable feature snapshot through the
            # model adapter fallback; no future data is fetched here.
            features = {}
    return PredictionContext(
        task=task,
        horizon=horizon,
        symbol=symbol,
        origin_trade_date=origin.isoformat(),
        target_trade_date=target.isoformat(),
        scheduled_at=scheduled.isoformat(),
        deadline_at=deadline.isoformat(),
        feature_cutoff_at=cutoff.isoformat(),
        issued_at=issued.isoformat(),
        latest_price=latest_price,
        last_bar_end=last_bar_end,
        features=features,
        calendar_dates=_calendar_dates(calendar, origin),
        latest_observation=latest,
        previous_prediction=previous,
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
    if not horizons or not tasks or set(horizons) - set(HORIZONS) or set(tasks) - set(TASKS):
        raise PredictionRunError("unsupported prediction schedule selection")
    providers = providers or {}
    rows: list[dict[str, Any]] = []
    audits: list[dict[str, Any]] = []
    errors: list[str] = []
    run_id = str(uuid4())

    skipped = 0
    for horizon in horizons:
        target = origin if horizon == "intraday" else calendar.next_trading_day(origin)
        existing_rows = (
            storage.prediction_rows(target_trade_date=target.isoformat(), limit=500, include_audit=True)
            if not dry_run and hasattr(storage, "prediction_rows") else []
        )
        for task in tasks:
            for symbol in PRIMARY_SYMBOLS:
                prior_rows = [item for item in existing_rows if item.get("symbol") == symbol
                              and item.get("task") == task and item.get("prediction_horizon") == horizon]
                prior_row = max(prior_rows, key=lambda item: int(item.get("revision_no", 0))) if prior_rows else None
                if prior_row and not revise:
                    if not prior_row.get("prediction_audit"):
                        committed_at = prior_row.get("created_at")
                        deadline_met = bool(
                            committed_at and datetime.fromisoformat(committed_at.replace("Z", "+00:00"))
                            < datetime.fromisoformat(prior_row["deadline_at"].replace("Z", "+00:00"))
                        )
                        storage.insert_prediction_audit({
                            "prediction_id": prior_row["prediction_id"],
                            "quality_status": "FAILED" if prior_row.get("status") in {"FAILED", "BLOCKED"} else "DEGRADED",
                            "fallback_used": str(prior_row.get("model_version", "")).startswith("fallback-"),
                            "fallback_reason": "audit_recovered_after_partial_write",
                            "attempt_no": 2,
                            "deadline_met": deadline_met,
                            "feature_schema_version": "audit-recovery-v1",
                            "error_message": "Original audit was missing; delivery time cannot be established",
                        })
                    skipped += 1
                    continue
                context = _context_for(
                    storage,
                    task=task,
                    horizon=horizon,
                    symbol=symbol,
                    origin=origin,
                    target=target,
                    issued=_aware(datetime.now(UTC)) if now is None else clock,
                    calendar=calendar,
                )
                snapshot_id = _snapshot_id(context)
                provider = providers.get((task, horizon))
                if horizon == "next_day" and task == "task3" and clock.time() >= time(16):
                    provider = None  # Frozen v5.3 rejects real post-close as-of times.
                try:
                    if provider is None:
                        raise ModelAdapterError("no model adapter configured")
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
                        source=SOURCE,
                        target_trade_date=context.target_trade_date,
                        scheduled_at=context.scheduled_at,
                        deadline_at=context.deadline_at,
                        feature_cutoff_at=context.feature_cutoff_at,
                        issued_at=context.issued_at,
                        input_snapshot_id=snapshot_id,
                        fallback_reason=("polling-derived input; minute OHLCV parity unverified"
                                         if task == "task3" else "pre-deadline partial 30m input"
                                         if task == "task2" and horizon == "intraday" else None),
                    )
                except Exception as error:
                    try:
                        output, reason = _fallback_output(context)
                        context = replace(context, issued_at=(
                            _aware(datetime.now(UTC)) if now is None else clock
                        ).isoformat())
                        row, audit = degraded_prediction_and_audit(
                            task,
                            horizon,
                            output,
                            source=SOURCE,
                            target_trade_date=context.target_trade_date,
                            scheduled_at=context.scheduled_at,
                            deadline_at=context.deadline_at,
                            feature_cutoff_at=context.feature_cutoff_at,
                            issued_at=context.issued_at,
                            input_interval=TASK_INTERVALS[task],
                            model_version=f"fallback-{task}-{horizon}-v1",
                            fallback_reason=(f"{reason}; peer_post_close_cutoff_unsupported"
                                             if task == "task3" and horizon == "next_day" and clock.time() >= time(16)
                                             else f"{reason}; cause={type(error).__name__}"),
                            input_snapshot_id=snapshot_id,
                        )
                    except PredictionRunError as fallback_error:
                        errors.append(f"{symbol}/{task}/{horizon}: {fallback_error}")
                        continue
                if prior_row:
                    row["revision_no"] = int(prior_row["revision_no"]) + 1
                    row["supersedes_prediction_id"] = prior_row["prediction_id"]
                rows.append(row)
                audits.append(audit)
                if not dry_run:
                    storage.insert_prediction(row)
                    storage.insert_prediction_audit(audit)

    counts: dict[str, int] = {}
    for row in rows:
        counts[row["status"]] = counts.get(row["status"], 0) + 1
    status = "error" if errors else "degraded" if counts.get("PREDICTED_DEGRADED", 0) or counts.get("LATE", 0) else "ok"
    return {
        "status": status,
        "run_id": run_id,
        "dry_run": dry_run,
        "origin_trade_date": origin.isoformat(),
        "target_trade_dates": {
            "intraday": origin.isoformat(),
            "next_day": calendar.next_trading_day(origin).isoformat(),
        },
        "expected_slots": len(horizons) * len(tasks) * len(PRIMARY_SYMBOLS),
        "rows_created": len(rows),
        "slots_already_present": skipped,
        "status_counts": counts,
        "errors": errors,
        "predictions": rows if dry_run else None,
        "audits": audits if dry_run else None,
    }
