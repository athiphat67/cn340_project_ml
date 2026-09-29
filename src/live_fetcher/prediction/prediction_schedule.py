"""Canonical live prediction timing, calendar mapping, and slot enumeration."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Iterable
from zoneinfo import ZoneInfo

from .. import TIMEZONE
from .trading_calendar import SetTradingCalendar


THAI = ZoneInfo(TIMEZONE)
PRIMARY_SYMBOLS = ("ADVANC", "KBANK")
TASKS = ("task1", "task2", "task3")
HORIZONS = ("intraday", "next_day")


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


# Release identity and the frozen feature cutoff are declared together. The
# scheduler consumes these cutoffs instead of maintaining another task map.
RELEASES = {
    ("task1", "intraday"): ModelRelease(
        "task1", "intraday", "task1-coursework-v1", "1m",
        "origin/task/1-Plan@0cbe938:src/task1/submission", True, True, time(15, 45),
    ),
    ("task1", "next_day"): ModelRelease(
        "task1", "next_day", "task1-preopen-v2-best-per-symbol", "1m",
        "origin/task/1-Plan@55e8ef0:src/task1/preopen_v2/bundle", False, True, time(15, 45),
    ),
    ("task2", "intraday"): ModelRelease(
        "task2", "intraday", "task2-v3-same-day-handoff-2026-09-27", "30m",
        "origin/Task2/experimentsANN@77296e3:task2_deployment_handoff_2026-09-27.zip", False, False, time(15, 50),
    ),
    ("task2", "next_day"): ModelRelease(
        "task2", "next_day", "task2-next-session-handoff-2026-09-27", "30m",
        "origin/Task2/experimentsANN@77296e3:task2_deployment_handoff_2026-09-27.zip", True, True, time(16),
    ),
    ("task3", "intraday"): ModelRelease(
        "task3", "intraday", "task3-v5.2-same-day-frozen-ridge", "1m",
        "origin/dev/athiphat-task3@c346183:src/task3/deployment/v5_same_day_model.json", True, True, time(15, 59),
    ),
    ("task3", "next_day"): ModelRelease(
        "task3", "next_day", "task3-v5.3-next-day-b0", "1m",
        "origin/dev/athiphat-task3@c346183:src/task3/deployment/v53_next_day_baseline.json", True, True, time(15, 59),
    ),
}

INTRADAY_SCHEDULE = {
    "task1": time(15, 46),
    "task2": time(15, 55),
    "task3": time(15, 59),
}
NEXT_DAY_SCHEDULE = time(17)
INTRADAY_DEADLINE = time(16)
NEXT_DAY_DEADLINE = time(9, 30)


class ScheduleError(ValueError):
    """A requested task/horizon slot cannot be represented by the schedule."""


@dataclass(frozen=True)
class PredictionSlot:
    source: str
    task: str
    horizon: str
    symbol: str
    origin_trade_date: date
    target_trade_date: date
    scheduled_at: datetime
    deadline_at: datetime
    feature_cutoff_at: datetime

    def as_dict(self, *, state: str | None = None) -> dict[str, str]:
        result = {
            "source": self.source,
            "task": self.task,
            "prediction_horizon": self.horizon,
            "symbol": self.symbol,
            "origin_trade_date": self.origin_trade_date.isoformat(),
            "target_trade_date": self.target_trade_date.isoformat(),
            "scheduled_at": self.scheduled_at.isoformat(),
            "deadline_at": self.deadline_at.isoformat(),
            "feature_cutoff_at": self.feature_cutoff_at.isoformat(),
        }
        if state is not None:
            result["state"] = state
        return result


def release_for(task: str, horizon: str) -> ModelRelease:
    try:
        return RELEASES[(task, horizon)]
    except KeyError as error:
        raise ScheduleError("unsupported task horizon") from error


def _aware(moment: datetime) -> datetime:
    if moment.tzinfo is None or moment.utcoffset() is None:
        raise ScheduleError("schedule clock must be timezone-aware")
    return moment.astimezone(THAI)


def _at(day: date, moment: time) -> datetime:
    return datetime.combine(day, moment, tzinfo=THAI)


def slot_for(
    *, source: str, task: str, horizon: str, symbol: str, origin: date,
    calendar: SetTradingCalendar,
) -> PredictionSlot:
    """Build authoritative dates and timing for one source-aware logical slot."""
    release = release_for(task, horizon)
    if not isinstance(source, str) or not source.strip() or not isinstance(symbol, str) or not symbol.strip():
        raise ScheduleError("slot source and symbol must be non-empty")
    if horizon == "intraday":
        target = origin
        scheduled = _at(origin, INTRADAY_SCHEDULE[task])
        deadline = _at(origin, INTRADAY_DEADLINE)
    else:
        target = calendar.next_trading_day(origin)
        scheduled = _at(origin, NEXT_DAY_SCHEDULE)
        deadline = _at(target, NEXT_DAY_DEADLINE)
    return PredictionSlot(
        source=source,
        task=task,
        horizon=horizon,
        symbol=symbol,
        origin_trade_date=origin,
        target_trade_date=target,
        scheduled_at=scheduled,
        deadline_at=deadline,
        feature_cutoff_at=_at(origin, release.feature_cutoff),
    )


def slots_for_origin(
    origin: date,
    *,
    calendar: SetTradingCalendar,
    source: str,
    tasks: Iterable[str] = TASKS,
    horizons: Iterable[str] = HORIZONS,
    symbols: Iterable[str] = PRIMARY_SYMBOLS,
) -> tuple[PredictionSlot, ...]:
    """Enumerate a selection of origin-date slots in stable task order."""
    selected_tasks, selected_horizons, selected_symbols = tuple(tasks), tuple(horizons), tuple(symbols)
    if (not selected_tasks or not selected_horizons or not selected_symbols
            or len(set(selected_tasks)) != len(selected_tasks)
            or len(set(selected_horizons)) != len(selected_horizons)
            or len(set(selected_symbols)) != len(selected_symbols)):
        raise ScheduleError("slot selections must be non-empty and unique")
    result = []
    for horizon in selected_horizons:
        for task in selected_tasks:
            for symbol in selected_symbols:
                result.append(slot_for(
                    source=source, task=task, horizon=horizon, symbol=symbol,
                    origin=origin, calendar=calendar,
                ))
    return tuple(result)


def previous_trading_day(day: date, calendar: SetTradingCalendar) -> date:
    """Find a preceding reviewed session, failing closed outside calendar coverage."""
    current = day - timedelta(days=1)
    for _ in range(370):
        if calendar.is_trading_day(current):
            return current
        current -= timedelta(days=1)
    raise ScheduleError("could not find a previous SET trading day within one year")


def slots_for_target_date(
    target: date,
    *,
    calendar: SetTradingCalendar,
    source: str,
) -> tuple[PredictionSlot, ...]:
    """Enumerate the six intraday and six next-day identities for a target date."""
    if not calendar.is_trading_day(target):
        raise ScheduleError(f"target date is not a known SET trading day: {target}")
    previous = previous_trading_day(target, calendar)
    return tuple(
        slot
        for origin, horizon in ((target, "intraday"), (previous, "next_day"))
        for task in TASKS
        for symbol in PRIMARY_SYMBOLS
        for slot in (slot_for(
            source=source, task=task, horizon=horizon, symbol=symbol,
            origin=origin, calendar=calendar,
        ),)
    )


def slot_state(slot: PredictionSlot, *, now: datetime, present: bool) -> str:
    """Classify a slot from observation time; absence is never persisted."""
    if present:
        return "PRESENT"
    moment = _aware(now)
    if moment >= slot.deadline_at:
        return "MISSED"
    return "PENDING"


def due_selection(now: datetime) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """Return the legacy due horizon/task selection from the canonical schedule."""
    moment = _aware(now)
    clock = moment.time().replace(tzinfo=None)
    if INTRADAY_SCHEDULE["task1"] <= clock < INTRADAY_DEADLINE:
        return ("intraday",), tuple(
            task for task in TASKS if clock >= INTRADAY_SCHEDULE[task]
        )
    if NEXT_DAY_SCHEDULE <= clock < time(23, 59, 59):
        return ("next_day",), TASKS
    return (), ()


def due_jobs(now: datetime) -> tuple[tuple[str, tuple[str, ...], tuple[str, ...]], ...]:
    """Return due worker jobs, retaining the existing job keys and grouping."""
    moment = _aware(now)
    clock = moment.time().replace(tzinfo=None)
    jobs = []
    for task in TASKS:
        start = INTRADAY_SCHEDULE[task]
        if start <= clock < INTRADAY_DEADLINE:
            jobs.append((f"intraday-{task}", ("intraday",), (task,)))
    if NEXT_DAY_SCHEDULE <= clock < time(23, 59, 59):
        jobs.append(("next-day", ("next_day",), TASKS))
    return tuple(jobs)
