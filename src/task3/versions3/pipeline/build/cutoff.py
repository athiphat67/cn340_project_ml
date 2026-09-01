"""Construction steps 2-5: cutoff and bar availability (protocol 4.2, 4.3).

Step 4 is the reason this module exists as a separate unit: the bars after the
cutoff are **dropped from the frame**, never masked. The ``closing_label`` bar is
the official close, i.e. the answer, and it sits a few rows away from the
forecast origin in the same file; a mask would let one careless ``groupby().last()``
or ``shift()`` further down the pipeline pull it back (protocol 4.2).

Three column rules are enforced here, not left to convention:

* ``c_t`` comes from the **point-in-time session schedule** and the
  ``trade_date`` only (``io/calendar.cutoff_for``). The observed close of the day
  is computed as well, but it may only *remove* the day
  (:attr:`DayCutoff.unscheduled_early_close`), never move the cutoff;
* the cutoff filter reads ``bar_end`` only — ``timestamp`` is the bar *open*, so
  ``timestamp <= 16:00`` would let the answer through (protocol 4.2);
* every gate that inspects a column runs **after** step 4. Validating the session
  taxonomy on the whole day frame would have made the run's success depend on
  post-cutoff rows, and its error message quote one of them.

Availability gate A1-A4 (protocol 4.3) splits into two kinds of outcome:

* A1 (after cutoff) and A4 (``closing_label``) **drop** the bar — they are the
  normal, expected filters;
* A2 (off-grid ``timestamp``) and A3 (broken OHLC invariant) **stop the run**.
  Both are guaranteed by the pinned 10m contract, so a violation means the input
  is not the file that was pinned, and protocol 4.3 calls A3 an integrity
  incident rather than a silent drop.

``is_complete``, ``is_set_trading_window`` and ``retrieved_at`` are provenance
only and are never used as a gate: both flags are ``true`` on every row of the
contract and would filter nothing (protocol 4.3).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any

import pandas as pd

from ..errors import ContractError
from ..io.calendar import (
    LABEL_SESSION,
    SessionSchedule,
    cutoff_for,
    observed_session_close,
    session_schedule_v,
    unscheduled_early_close,
)

#: The 10m grid: a bar opens and ends on a whole 10-minute mark.
GRID_MINUTES = 10
#: Minutes on the grid that ``timestamp`` may take (gate A2, protocol 4.3).
GRID_MINUTE_MARKS: frozenset[int] = frozenset(range(0, 60, GRID_MINUTES))
#: Sessions of the file (protocol 4.3). ``intermission`` is a real trading bar
#: that covers the T2 random open and is available as feature input (4.11).
KNOWN_SESSIONS: frozenset[str] = frozenset(
    {"morning", "afternoon", "intermission", LABEL_SESSION}
)
#: Flag of a day that ended before its published close with nothing published in
#: advance to explain it (protocol 3.6 E4, 4.5).
SHORT_SESSION_UNSCHEDULED = "SHORT_SESSION_UNSCHEDULED"
#: Flag of a day whose early close *was* published in advance (protocol 4.5).
SHORT_SESSION = "SHORT_SESSION"


@dataclass(frozen=True)
class DayCutoff:
    """Steps 2-3 for one ``(symbol, trade_date)`` (protocol 4.2).

    ``c_t`` and ``scheduled_close`` are point-in-time values.
    ``observed_session_close`` is not: it is recorded so that
    ``unscheduled_early_close`` can drop the day and so that the integrity report
    can name it, and it must not travel any further.
    """

    symbol: str
    trade_date: date
    scheduled_close: pd.Timestamp
    c_t: pd.Timestamp
    observed_session_close: pd.Timestamp
    short_session: bool
    unscheduled_early_close: bool
    session_schedule_v: str

    @property
    def has_cutoff(self) -> bool:
        """A scheduled cutoff always exists; only a broken schedule removes it."""
        return not pd.isna(self.c_t)

    @property
    def flag(self) -> str:
        """The session flag protocol 4.5 requires on the row, or ``""``."""
        if self.unscheduled_early_close:
            return SHORT_SESSION_UNSCHEDULED
        if self.short_session:
            return SHORT_SESSION
        return ""


def _single_day(day_bars: pd.DataFrame) -> tuple[str, date]:
    """Return the ``(symbol, trade_date)`` of a one-day frame, or stop."""
    for column in ("symbol", "trade_date", "bar_end", "session"):
        if column not in day_bars.columns:
            raise ContractError(
                "day frame is missing a required bar column",
                first_bad_key=column,
                expected=["symbol", "trade_date", "bar_end", "session"],
                actual=sorted(str(name) for name in day_bars.columns),
            )
    if day_bars.empty:
        raise ContractError(
            "day frame is empty",
            first_bad_key="trade_date",
            expected="at least one bar",
            actual=0,
        )
    symbols = day_bars["symbol"].unique()
    days = day_bars["trade_date"].unique()
    if len(symbols) != 1 or len(days) != 1:
        raise ContractError(
            "day frame must hold exactly one (symbol, trade_date)",
            first_bad_key="trade_date",
            expected="one (symbol, trade_date)",
            actual={"symbols": len(symbols), "trade_dates": len(days)},
        )
    return str(symbols[0]), days[0]


def day_cutoff(day_bars: pd.DataFrame, schedule: SessionSchedule) -> DayCutoff:
    """Steps 2-3 for one day: the published cutoff, then the early-close verdict.

    Step 2 no longer computes ``session_close`` from the bars in order to set the
    cutoff. ``c_t`` is a function of ``trade_date`` and of the published schedule,
    so a day's cutoff is the same value before the day trades as after it. The
    observed close is still read, for one purpose only: a day that ended before
    its published close with nothing published in advance cannot be a model row,
    because with ``c_t`` fixed the last surviving bar *is* the last bar of the
    session.
    """
    symbol, trade_date = _single_day(day_bars)
    observed = observed_session_close(day_bars)
    return DayCutoff(
        symbol=symbol,
        trade_date=trade_date,
        scheduled_close=schedule.scheduled_close(trade_date),
        c_t=cutoff_for(trade_date, schedule),
        observed_session_close=observed,
        short_session=schedule.is_scheduled_short(trade_date),
        unscheduled_early_close=unscheduled_early_close(trade_date, observed, schedule),
        session_schedule_v=session_schedule_v(trade_date),
    )


def drop_after_cutoff(day_bars: pd.DataFrame, c_t: Any) -> pd.DataFrame:
    """Step 4: **drop** every bar with ``bar_end > c_t`` (protocol 4.2).

    Destructive by contract. The returned frame is a copy, so no caller can
    reach the removed rows through a view either.
    """
    if pd.isna(c_t):
        raise ContractError(
            "cannot apply the cutoff on a day without a scheduled close",
            first_bad_key="c_t",
            expected="a timestamp",
            actual="NaT",
        )
    kept = day_bars.loc[day_bars["bar_end"] <= pd.Timestamp(c_t)]
    return kept.copy().reset_index(drop=True)


def _assert_on_grid(bars: pd.DataFrame) -> None:
    """Gate A2: ``timestamp`` sits on the ``HH:00/10/.../50`` grid (4.3)."""
    stamps = bars["timestamp"]
    off_grid = ~(stamps.dt.minute.isin(GRID_MINUTE_MARKS) & (stamps.dt.second == 0))
    if bool(off_grid.any()):
        first = bars.loc[off_grid].iloc[0]
        raise ContractError(
            "bar timestamp is off the 10m grid",
            gate_id="A2",
            first_bad_key=str(first["timestamp"]),
            expected="minute in {00,10,20,30,40,50}, second 0",
            actual=str(first["timestamp"]),
            context={"symbol": str(first["symbol"]), "trade_date": str(first["trade_date"])},
        )


def _assert_ohlc(bars: pd.DataFrame) -> None:
    """Gate A3: ``low <= min(open, close) <= max(open, close) <= high`` (4.3)."""
    lower = bars[["open", "close"]].min(axis=1)
    upper = bars[["open", "close"]].max(axis=1)
    broken = ~((bars["low"] <= lower) & (upper <= bars["high"]))
    if bool(broken.any()):
        first = bars.loc[broken].iloc[0]
        raise ContractError(
            "bar violates the OHLC invariant",
            gate_id="A3",
            first_bad_key=str(first["bar_end"]),
            expected="low <= min(open, close) and max(open, close) <= high",
            actual={
                "open": str(first["open"]),
                "high": str(first["high"]),
                "low": str(first["low"]),
                "close": str(first["close"]),
            },
            context={"symbol": str(first["symbol"]), "trade_date": str(first["trade_date"])},
        )


def _assert_known_sessions(bars: pd.DataFrame) -> None:
    """The session taxonomy of protocol 4.3 has exactly four values.

    Runs on the post-cutoff frame only. On the full day frame the check reads —
    and on failure quotes — rows the run is not allowed to see.
    """
    unknown = sorted(set(bars["session"].unique()) - KNOWN_SESSIONS)
    if unknown:
        raise ContractError(
            "bar carries an unknown session label",
            gate_id="A4",
            first_bad_key=unknown[0],
            expected=sorted(KNOWN_SESSIONS),
            actual=unknown,
        )


def availability_gate(bars: pd.DataFrame, c_t: Any) -> pd.DataFrame:
    """Step 5: keep the bars that pass A1-A4 (protocol 4.3).

    A1/A4 filter; A2/A3 raise. ``volume = 0`` bars are kept on purpose: a price
    that did not move is not broken data, and dropping those bars would build a
    survivorship bias towards busy days (protocol 4.3).

    Every assertion runs after A1, so no gate can fail — or report — on a bar the
    cutoff already removed.
    """
    kept = drop_after_cutoff(bars, c_t)  # A1
    if not kept.empty:
        _assert_known_sessions(kept)
    kept = kept.loc[kept["session"] != LABEL_SESSION]  # A4
    kept = kept.copy().reset_index(drop=True)
    if not kept.empty:
        _assert_on_grid(kept)  # A2
        _assert_ohlc(kept)  # A3
    return kept.sort_values("bar_end").reset_index(drop=True)


def available_bars(day_bars: pd.DataFrame, c_t: Any) -> pd.DataFrame:
    """Steps 4-5 in the normative order, for one day (protocol 4.2)."""
    return availability_gate(day_bars, c_t)


def zero_volume_bars(bars: pd.DataFrame) -> int:
    """Diagnostic of protocol 4.3; ``0`` when the loader withheld ``volume``.

    ``io/loaders.py`` hands the pipeline the price columns only, so this counts
    something other than zero exclusively when a caller passes a frame that still
    carries ``volume`` (the EDA frames do).
    """
    if "volume" not in bars.columns:
        return 0
    return int((bars["volume"].astype("float64") == 0.0).sum())
