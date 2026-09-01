"""Trading-day authority and session mechanics (protocol 3.2, 4.2).

Three rules shape this module:

* **Trading days come from bars, not from a calendar.** I5 only covers
  ``2022-01-03`` onward, so days before that are derived from the presence of
  10m bars and carry ``CALENDAR_DERIVED`` (protocol 3.2).
* **The cutoff comes from the published schedule, not from the bars.**
  :func:`cutoff_for` reads the point-in-time session-schedule registry and the
  ``trade_date``, and nothing else. The previous rule derived ``c_t`` from
  ``max(bar_end)`` over the whole day, so a day's cutoff depended on bars that
  end *after* that cutoff — a value nobody could have computed at ``c_t``.
  :func:`observed_session_close` still exists, but its only permitted use is to
  **remove** a day (:func:`unscheduled_early_close`); it may never move ``c_t``.
* **There is one implementation of the cutoff.** Protocol 4.1 forbids a second
  code path, so ``build/cutoff.py`` (M2) imports from here instead of
  recomputing.

:func:`observed_session_close` deliberately ignores ``intermission`` bars
(protocol 4.11) and ``closing_label`` bars (the answer, protocol 4.2).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, time, timedelta
from types import MappingProxyType
from typing import Any, Iterable, Mapping, Sequence

import pandas as pd

from ..errors import ContractError
from ..runtime import TIMEZONE

#: I5 covers this date onward; before it the trading day is derived from bars.
OFFICIAL_CALENDAR_START = date(2022, 1, 3)
#: Session-schedule structural break (protocol 3.6, 3.8).
SESSION_SCHEDULE_BREAK = date(2024, 3, 25)
#: Wall-clock cutoff of a normal day (Prediction Spec 3.1).
WALL_CUTOFF = time(15, 59, 0)
#: Lead time subtracted from the scheduled close on a short session.
CUTOFF_LEAD = timedelta(minutes=10)
#: Sessions that define the observed close (protocol 4.2 step 2, 4.11).
CORE_SESSIONS: tuple[str, ...] = ("morning", "afternoon")
#: The answer bar. Never an input to anything (protocol 4.2).
LABEL_SESSION = "closing_label"

CALENDAR_OFFICIAL = "CALENDAR_OFFICIAL"
CALENDAR_DERIVED = "CALENDAR_DERIVED"

#: The schedule registry has no advance-published half-day source yet, so every
#: observed early close is unscheduled and the day fails closed (protocol 4.2).
SPECIALS_ABSENT = "NO_POINT_IN_TIME_SOURCE"
ACTION_FAIL_CLOSED = "FAIL_CLOSED"


def _as_date(value: Any) -> date:
    if isinstance(value, date) and not isinstance(value, pd.Timestamp):
        return value
    stamp = pd.Timestamp(value)
    if stamp is pd.NaT:
        raise ContractError(
            "trade date is missing",
            first_bad_key="trade_date",
            expected="a date",
            actual=repr(value),
        )
    return stamp.date()


def _as_time(value: Any, *, field: str) -> time:
    if isinstance(value, time):
        return value
    try:
        return time.fromisoformat(str(value))
    except ValueError as error:
        raise ContractError(
            "session schedule time is not ISO HH:MM:SS",
            first_bad_key=field,
            expected="HH:MM:SS",
            actual=value,
        ) from error


def parse_close_time(value: Any, *, field: str = "scheduled_close") -> time:
    """Public entry for readers that build a schedule from an artifact."""
    return _as_time(value, field=field)


def calendar_authority(trade_date: Any) -> str:
    """Return the trading-day authority flag of a date (protocol 3.2)."""
    official = _as_date(trade_date) >= OFFICIAL_CALENDAR_START
    return CALENDAR_OFFICIAL if official else CALENDAR_DERIVED


def session_schedule_v(trade_date: Any) -> str:
    """Return the session-schedule regime ``A``/``B`` (protocol 3.6)."""
    return "B" if _as_date(trade_date) >= SESSION_SCHEDULE_BREAK else "A"


# --------------------------------------------------------------------------
# Point-in-time session schedule
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class SpecialSession:
    """One advance-published deviation from the regime close time.

    ``as_of`` is the date the deviation was published. A row whose ``as_of`` is
    not strictly before its ``trade_date`` is not point-in-time knowledge and is
    refused at load time.
    """

    trade_date: date
    scheduled_close: time
    as_of: date
    reason: str
    source: str

    def __post_init__(self) -> None:
        if self.as_of >= self.trade_date:
            raise ContractError(
                "a special session must be published before the day it applies to",
                gate_id="T10-G1_CUTOFF",
                first_bad_key=self.trade_date.isoformat(),
                expected=f"as_of < {self.trade_date.isoformat()}",
                actual=self.as_of.isoformat(),
            )


@dataclass(frozen=True)
class SessionSchedule:
    """The point-in-time answer to "when does trading end on day ``t``?".

    ``regime_close`` holds the standing close time of each ``session_schedule_v``
    regime; ``specials`` holds the dates whose close was published in advance as
    different. Nothing here reads a bar, so :func:`cutoff_for` is computable at
    the start of day ``t``.
    """

    regime_close: Mapping[str, time]
    specials: Mapping[date, SpecialSession] = field(default_factory=dict)
    specials_status: str = SPECIALS_ABSENT
    unscheduled_early_close_action: str = ACTION_FAIL_CLOSED

    def __post_init__(self) -> None:
        closes = {
            str(regime): _as_time(value, field=f"regime_close.{regime}")
            for regime, value in self.regime_close.items()
        }
        if not closes:
            raise ContractError(
                "session schedule needs at least one regime close time",
                first_bad_key="regime_close",
                expected="a non-empty mapping",
                actual=closes,
            )
        specials = {
            _as_date(day): entry for day, entry in self.specials.items()
        }
        for day, entry in specials.items():
            if entry.trade_date != day:
                raise ContractError(
                    "special session is filed under the wrong date",
                    first_bad_key=day.isoformat(),
                    expected=day.isoformat(),
                    actual=entry.trade_date.isoformat(),
                )
        object.__setattr__(self, "regime_close", MappingProxyType(closes))
        object.__setattr__(self, "specials", MappingProxyType(specials))

    def special_for(self, trade_date: Any) -> SpecialSession | None:
        return self.specials.get(_as_date(trade_date))

    def scheduled_close_time(self, trade_date: Any) -> time:
        """Return the close time published for a day (protocol 4.2 step 2)."""
        day = _as_date(trade_date)
        special = self.specials.get(day)
        if special is not None:
            return special.scheduled_close
        regime = session_schedule_v(day)
        if regime not in self.regime_close:
            raise ContractError(
                "session schedule has no close time for this regime",
                first_bad_key=regime,
                expected=sorted(self.regime_close),
                actual=regime,
            )
        return self.regime_close[regime]

    def scheduled_close(self, trade_date: Any) -> pd.Timestamp:
        """The published close of a day, as a timezone-aware timestamp."""
        day = _as_date(trade_date)
        return pd.Timestamp(
            year=day.year,
            month=day.month,
            day=day.day,
            hour=self.scheduled_close_time(day).hour,
            minute=self.scheduled_close_time(day).minute,
            second=self.scheduled_close_time(day).second,
            tz=TIMEZONE,
        )

    def is_scheduled_short(self, trade_date: Any) -> bool:
        """Whether the published schedule itself pulls ``c_t`` before the wall."""
        return cutoff_for(trade_date, self).time() < WALL_CUTOFF


def regime_schedule(**regime_close: Any) -> SessionSchedule:
    """Build a schedule with regime close times and no special session."""
    return SessionSchedule(regime_close=dict(regime_close))


def cutoff_for(trade_date: Any, schedule: SessionSchedule) -> pd.Timestamp:
    """``c_t = min(15:59:00, scheduled_close(t) - 10 minutes)`` (Pred Spec 3.1).

    Both terms are functions of ``trade_date`` and of the published schedule, so
    the value is known before the day starts. No bar is read.
    """
    close = schedule.scheduled_close(trade_date)
    wall = pd.Timestamp(
        year=close.year,
        month=close.month,
        day=close.day,
        hour=WALL_CUTOFF.hour,
        minute=WALL_CUTOFF.minute,
        second=WALL_CUTOFF.second,
        tz=close.tz,
    )
    return min(wall, close - CUTOFF_LEAD)


def observed_session_close(day_bars: pd.DataFrame) -> pd.Timestamp:
    """``max(bar_end)`` over morning/afternoon bars of one ``(symbol, trade_date)``.

    **This is post-cutoff information.** It may be used to drop a whole day
    (:func:`unscheduled_early_close`) and to report an integrity finding; it may
    never enter ``c_t``, a feature, or a flag that reaches the model.

    Returns ``pd.NaT`` when the day has no core-session bar at all: such a day
    has no observable close and is excluded by E2 (protocol 3.6).
    """
    for column in ("session", "bar_end"):
        if column not in day_bars.columns:
            raise ContractError(
                "observed_session_close needs the raw bar columns",
                first_bad_key=column,
                expected=["session", "bar_end"],
                actual=sorted(str(name) for name in day_bars.columns),
            )
    core = day_bars.loc[day_bars["session"].isin(CORE_SESSIONS), "bar_end"]
    if core.empty:
        return pd.NaT
    return pd.Timestamp(core.max())


def unscheduled_early_close(
    trade_date: Any, observed_close: pd.Timestamp | Any, schedule: SessionSchedule
) -> bool:
    """Whether trading ended before its published close with no schedule entry.

    Such a day is the leak the fixed cutoff cannot absorb: with ``c_t`` pinned at
    ``15:59`` the last surviving bar *is* the last bar of the session, so the
    forecast origin would carry the closing price. The day therefore fails closed
    — excluded from the eligible population (E4, protocol 3.6) and forced onto
    the previous-close fallback (protocol 4.5).

    A day whose early close *was* published in advance is not affected: its
    ``c_t`` already moved with the schedule, so its origin sits a full lead time
    before the close, exactly like a normal day.
    """
    if observed_close is None or observed_close is pd.NaT or pd.isna(observed_close):
        return False
    if schedule.special_for(trade_date) is not None:
        return False
    return pd.Timestamp(observed_close) < schedule.scheduled_close(trade_date)


@dataclass(frozen=True)
class TradingCalendar:
    """Trading days of one symbol plus the official holiday reference (I5)."""

    symbol: str
    trading_days: tuple[date, ...]
    holidays: frozenset[date]

    @property
    def universe_start(self) -> date:
        return self.trading_days[0]

    @property
    def universe_end(self) -> date:
        return self.trading_days[-1]

    def is_trading_day(self, trade_date: Any) -> bool:
        return _as_date(trade_date) in set(self.trading_days)

    def authority(self, trade_date: Any) -> str:
        return calendar_authority(trade_date)

    def between(self, start: date | None = None, end: date | None = None) -> tuple[date, ...]:
        return tuple(
            day
            for day in self.trading_days
            if (start is None or day >= start) and (end is None or day <= end)
        )

    def effective_start(self, warmup_days: int) -> date:
        """The ``W + 1``-th trading day from universe start (protocol 3.5).

        Warm-up is never filled in: a symbol simply has no eligible row until the
        longest feature lookback is complete.
        """
        if warmup_days < 0:
            raise ContractError(
                "warmup_days must not be negative",
                first_bad_key="warmup_days",
                expected=">= 0",
                actual=warmup_days,
            )
        if len(self.trading_days) <= warmup_days:
            raise ContractError(
                "symbol has fewer trading days than the warm-up window",
                first_bad_key=self.symbol,
                expected=f"> {warmup_days} trading days",
                actual=len(self.trading_days),
            )
        return self.trading_days[warmup_days]

    def holiday_conflicts(self) -> tuple[date, ...]:
        """Trading days that I5 calls a holiday, from the official era only.

        The 10m contract reports 100% calendar coverage with no bars on holidays
        (protocol 3.2); anything returned here contradicts that and is an
        integrity finding, not a silent drop.
        """
        return tuple(
            day
            for day in self.trading_days
            if day >= OFFICIAL_CALENDAR_START and day in self.holidays
        )


def build_calendar(
    symbol: str, trading_days: Iterable[Any], holidays: Iterable[Any] = ()
) -> TradingCalendar:
    """Build the trading calendar of one symbol from its observed bar dates."""
    days = sorted({_as_date(day) for day in trading_days})
    if not days:
        raise ContractError(
            "symbol has no trading day",
            first_bad_key=symbol,
            expected="at least one trading day",
            actual=0,
        )
    return TradingCalendar(
        symbol=symbol,
        trading_days=tuple(days),
        holidays=frozenset(_as_date(day) for day in holidays),
    )


def trading_day_index(trading_days: Sequence[date]) -> dict[date, int]:
    """Map each trading day to its 0-based ordinal (used for staleness/warm-up)."""
    return {day: position for position, day in enumerate(trading_days)}
