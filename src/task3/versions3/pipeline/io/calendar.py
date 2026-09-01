"""Trading-day authority and session mechanics (protocol 3.2, 4.2).

Two rules shape this module:

* **Trading days come from bars, not from a calendar.** I5 only covers
  ``2022-01-03`` onward, so days before that are derived from the presence of
  10m bars and carry ``CALENDAR_DERIVED`` (protocol 3.2).
* **There is one implementation of ``session_close`` and of the cutoff.**
  Protocol 4.1 forbids a second code path, so ``build/cutoff.py`` (M2) imports
  :func:`session_close` and :func:`cutoff` from here instead of recomputing them.

``session_close`` deliberately ignores ``intermission`` bars (protocol 4.11) and
``closing_label`` bars (the answer, protocol 4.2).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, time, timedelta
from typing import Any, Iterable, Sequence

import pandas as pd

from ..errors import ContractError

#: I5 covers this date onward; before it the trading day is derived from bars.
OFFICIAL_CALENDAR_START = date(2022, 1, 3)
#: Session-schedule structural break (protocol 3.6, 3.8).
SESSION_SCHEDULE_BREAK = date(2024, 3, 25)
#: Wall-clock cutoff of a normal day (Prediction Spec 3.1).
WALL_CUTOFF = time(15, 59, 0)
#: Lead time subtracted from ``session_close`` on a short session.
CUTOFF_LEAD = timedelta(minutes=10)
#: Sessions that define ``session_close`` (protocol 4.2 step 2, 4.11).
CORE_SESSIONS: tuple[str, ...] = ("morning", "afternoon")
#: The answer bar. Never an input to anything (protocol 4.2).
LABEL_SESSION = "closing_label"

CALENDAR_OFFICIAL = "CALENDAR_OFFICIAL"
CALENDAR_DERIVED = "CALENDAR_DERIVED"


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


def calendar_authority(trade_date: Any) -> str:
    """Return the trading-day authority flag of a date (protocol 3.2)."""
    official = _as_date(trade_date) >= OFFICIAL_CALENDAR_START
    return CALENDAR_OFFICIAL if official else CALENDAR_DERIVED


def session_schedule_v(trade_date: Any) -> str:
    """Return the session-schedule regime ``A``/``B`` (protocol 3.6)."""
    return "B" if _as_date(trade_date) >= SESSION_SCHEDULE_BREAK else "A"


def session_close(day_bars: pd.DataFrame) -> pd.Timestamp:
    """``max(bar_end)`` over morning/afternoon bars of one (symbol, trade_date).

    Returns ``pd.NaT`` when the day has no core-session bar at all: such a day
    has no cutoff and is excluded by E2 (protocol 3.6).
    """
    for column in ("session", "bar_end"):
        if column not in day_bars.columns:
            raise ContractError(
                "session_close needs the raw bar columns",
                first_bad_key=column,
                expected=["session", "bar_end"],
                actual=sorted(str(name) for name in day_bars.columns),
            )
    core = day_bars.loc[day_bars["session"].isin(CORE_SESSIONS), "bar_end"]
    if core.empty:
        return pd.NaT
    return pd.Timestamp(core.max())


def cutoff(close: pd.Timestamp | Any) -> pd.Timestamp:
    """``c_t = min(15:59:00, session_close - 10 minutes)`` (Prediction Spec 3.1)."""
    if close is None or close is pd.NaT or pd.isna(close):
        return pd.NaT
    close = pd.Timestamp(close)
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


def is_short_session(close: pd.Timestamp | Any) -> bool:
    """``SHORT_SESSION`` is keyed on ``session_close``, never on bar counts.

    A day is short when the session ends early enough that ``session_close - 10m``
    lands before the ``15:59`` wall cutoff, i.e. the cutoff had to move
    (Prediction Spec 3.1: a day with few bars but a normal close is
    ``DATA_INCOMPLETE``, not ``SHORT_SESSION``).
    """
    moved = cutoff(close)
    if moved is pd.NaT:
        return False
    return moved.time() < WALL_CUTOFF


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
