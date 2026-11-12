"""Canonical live prediction timing, calendar mapping, and slot enumeration."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Iterable
from zoneinfo import ZoneInfo
import json
from pathlib import Path

from .. import TIMEZONE
from .trading_calendar import SetTradingCalendar


THAI = ZoneInfo(TIMEZONE)
PRIMARY_SYMBOLS = ("ADVANC", "KBANK")
TASKS = ("task2", "task3")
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
    "task2": time(15, 55),
    "task3": time(15, 59),
}
NEXT_DAY_SCHEDULE = time(17)
INTRADAY_DEADLINE = time(16)
NEXT_DAY_DEADLINE = time(9, 30)


class ScheduleError(ValueError):
    """A requested task/horizon slot cannot be represented by the schedule."""


@dataclass(frozen=True)
class LocalFirstPolicy:
    policy_id: str
    timezone: str
    deadlines_exclusive: tuple[tuple[str, time], ...]

    def deadline_at(self, day: date, round_name: str) -> datetime:
        try:
            boundary = dict(self.deadlines_exclusive)[round_name]
        except KeyError as error:
            raise ScheduleError("unsupported local-first round") from error
        return _at(day, boundary)


def load_local_first_policy(path: str | Path | None = None) -> LocalFirstPolicy:
    """Load local operational deadlines separately from the frozen model contract."""
    selected = Path(path) if path else Path(__file__).resolve().parents[3] / "configs/local_first_policy.json"
    try:
        raw = json.loads(selected.read_text(encoding="utf-8"))
        deadlines = tuple((name, time.fromisoformat(value))
                          for name, value in raw["deadlines_exclusive"].items())
        if (raw["policy_id"] != "cn340-local-first-v1" or raw["timezone"] != TIMEZONE
                or raw["deadline_effect"] != "classification_only"
                or dict(deadlines).keys() != {"morning", "afternoon"}
                or any(value.tzinfo is not None for _, value in deadlines)):
            raise ValueError("unsupported local-first policy")
        return LocalFirstPolicy(raw["policy_id"], raw["timezone"], deadlines)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        raise ScheduleError("invalid local-first policy") from error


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
    """Enumerate the four intraday and four next-day identities for a target date."""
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
    if min(INTRADAY_SCHEDULE.values()) <= clock < INTRADAY_DEADLINE:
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


# The legacy schedule above remains authoritative only for legacy records.
@dataclass(frozen=True)
class TargetDefinition:
    id: str
    definition: str
    actual_kind: str
    reference_kind: str | None
    output_unit: str
    price_basis: str


@dataclass(frozen=True)
class RoundTiming:
    name: str
    preparation: time
    event_cutoff: time
    receipt_cutoff: time
    inference_start: time
    deadline_exclusive: time


@dataclass(frozen=True)
class RoundPolicy:
    contract_version: str
    calendar_version: str
    symbols: tuple[str, ...]
    timings: tuple[RoundTiming, ...]
    targets: tuple[tuple[str, str, TargetDefinition], ...]

    def target(self, task: str, round_name: str) -> TargetDefinition:
        for selected_task, selected_round, target in self.targets:
            if (task, round_name) == (selected_task, selected_round):
                return target
        raise ScheduleError("unsupported task/round")


@dataclass(frozen=True)
class RoundSlot:
    contract_version: str
    trade_date: date
    symbol: str
    task: str
    round: str
    target_definition_id: str
    calendar_version: str
    preparation_at: datetime
    event_cutoff_at: datetime
    receipt_cutoff_at: datetime
    inference_start_at: datetime
    deadline_at: datetime

    @property
    def identity(self) -> tuple[str, str, str, str, str]:
        return (self.contract_version, self.trade_date.isoformat(), self.symbol, self.task, self.round)

    def as_dict(self) -> dict:
        from dataclasses import asdict

        return {key: value.isoformat() if isinstance(value, (date, datetime)) else value
                for key, value in asdict(self).items()}


def load_round_policy(path: str | Path | None = None) -> RoundPolicy:
    """Load the versioned, model-independent round and target contract."""
    selected = Path(path) if path else Path(__file__).resolve().parents[3] / "configs/prediction_rounds.json"
    try:
        raw = json.loads(selected.read_text(encoding="utf-8"))
        if (raw["timezone"] != TIMEZONE or not raw["contract_version"]
                or not raw["calendar_version"] or tuple(raw["symbols"]) != PRIMARY_SYMBOLS
                or set(raw["rounds"]) != {"morning", "afternoon"}
                or set(raw["targets"]) != {f"{task}/{name}" for task in TASKS for name in raw["rounds"]}):
            raise ValueError("unsupported round policy")
        timings = tuple(RoundTiming(name, **{key: time.fromisoformat(value) for key, value in values.items()})
                        for name, values in raw["rounds"].items())
        for timing in timings:
            if not (timing.preparation <= timing.receipt_cutoff < timing.inference_start < timing.deadline_exclusive
                    and timing.event_cutoff <= timing.receipt_cutoff
                    and all(getattr(timing, field).tzinfo is None for field in (
                        "preparation", "event_cutoff", "receipt_cutoff", "inference_start", "deadline_exclusive"))):
                raise ValueError("invalid round boundaries")
        targets = tuple((task, name, TargetDefinition(**raw["targets"][f"{task}/{name}"]))
                        for name in raw["rounds"] for task in TASKS)
        if len({target.id for _, _, target in targets}) != 4 or any(
            not target.id or target.price_basis != "raw" or target.output_unit != ("THB" if task == "task3" else "Up/Not Up")
            for task, _, target in targets
        ):
            raise ValueError("invalid target definitions")
        return RoundPolicy(raw["contract_version"], raw["calendar_version"], tuple(raw["symbols"]), timings, targets)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        raise ScheduleError("invalid two-round policy") from error


def round_slots_for_date(day: date, *, policy: RoundPolicy | None = None,
                         calendar: SetTradingCalendar | None = None) -> tuple[RoundSlot, ...]:
    """Eight source-independent identities on a reviewed trading day, otherwise none."""
    from .trading_calendar import load_calendar

    policy = policy or load_round_policy()
    calendar = calendar or load_calendar(version=policy.calendar_version)
    if calendar.version != policy.calendar_version or calendar.timezone != TIMEZONE:
        raise ScheduleError("round policy/calendar version mismatch")
    if not calendar.is_trading_day(day):
        return ()
    return tuple(RoundSlot(
        policy.contract_version, day, symbol, task, timing.name,
        policy.target(task, timing.name).id, calendar.version,
        *(_at(day, getattr(timing, field)) for field in (
            "preparation", "event_cutoff", "receipt_cutoff", "inference_start", "deadline_exclusive")),
    ) for timing in policy.timings for task in TASKS for symbol in policy.symbols)


def due_rounds(now: datetime, *, policy: RoundPolicy | None = None) -> tuple[str, ...]:
    moment = _aware(now)
    return tuple(dict.fromkeys(slot.round for slot in round_slots_for_date(moment.date(), policy=policy)
                               if slot.preparation_at <= moment < slot.deadline_at))
