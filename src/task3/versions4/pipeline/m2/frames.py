"""Bounded load (protocol §4.4, IMPLEMENTATION.md §4.2).

Rows arrive through the M1 read plan and nowhere else, so a unit whose symbol,
date and cutoff partition are not provable from its path is never decoded. The
feature side of the pipeline calls ``load_intraday``, which plans the ``ORIGIN``
purpose and therefore sees the at-or-before-cutoff partition only: a bar after
the cutoff is not filtered out downstream, it is never opened.

Each day is reduced here to the small record the formulas need. Prices are
copied verbatim from the snapshot; nothing is filled, forward-filled or
de-duplicated into existence.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Any, Iterable

from ..audit.reader import AT_OR_BEFORE, ReadPlan, plan_read
from ..snapshot.spec import SnapshotError
from .clock import SessionClock

#: A bar that fails an OHLC invariant is dropped and counted (Q05).
INVALID_BAR = "OHLC_INVARIANT"


@dataclass
class IntradayDay:
    """What one (symbol, trade_date) contributes at or before the cutoff."""

    symbol: str
    day: date
    closes: dict[int, float] = field(default_factory=dict)
    opens: dict[int, float] = field(default_factory=dict)
    #: Per-bar activity and range, which F4b/F4c/F4d read minute by minute.
    #: F0..F3 need only the daily extremes, so these stayed unfilled until F4.
    volumes: dict[int, float] = field(default_factory=dict)
    highs: dict[int, float] = field(default_factory=dict)
    lows: dict[int, float] = field(default_factory=dict)
    high: float | None = None
    low: float | None = None
    invalid_bars: int = 0
    duplicate_bars: int = 0
    conflicting_bars: int = 0

    @property
    def open_first(self) -> float | None:
        """``O_t`` — the open of the first bar of ``B_t`` (FEATURES.md §2)."""
        return self.opens[min(self.opens)] if self.opens else None

    @property
    def theta(self) -> int | None:
        """Origin minute: the last bar of ``B_t``. ``None`` is NO_VALID_ORIGIN."""
        return max(self.closes) if self.closes else None

    @property
    def origin(self) -> float | None:
        theta = self.theta
        return None if theta is None else self.closes[theta]

    @property
    def n_obs(self) -> int:
        return len(self.closes)

    def origin_age_seconds(self, cutoff_seconds: int) -> int | None:
        theta = self.theta
        return None if theta is None else cutoff_seconds - theta * 60

    def origin_age_tm(self, clock: SessionClock) -> int | None:
        """``|M_t| - 1 - m_theta`` in trading minutes (FEATURES.md §5)."""
        theta = self.theta
        if theta is None:
            return None
        index = clock.index_of(theta)
        return None if index is None else clock.scheduled_count - 1 - index


def _float(value: Any) -> float | None:
    if value is None:
        return None
    return float(value) if isinstance(value, (Decimal, int, float)) else None


def _valid(row: dict[str, Any]) -> bool:
    prices = [_float(row.get(name)) for name in ("open", "high", "low", "close")]
    if any(price is None or price <= 0 for price in prices):
        return False
    opens, high, low, close = prices
    return high >= low and high >= opens and high >= close and low <= opens and low <= close


def _units(plan: ReadPlan | Any, cfg: Any) -> Iterable[Any]:
    """Units of the plan that are also in scope, cut before anything decodes.

    ``in_scope`` narrows the planner's snapshot span to the run's own window. It
    is the same for a scoring run and only bites on the training-prefix scope,
    where it is what stops E8/E9 from reaching fold F1.
    """
    if not isinstance(plan, ReadPlan):
        raise SnapshotError("reader", "the read plan was refused", detail=str(plan))
    return [unit for unit in plan.units
            if unit.trade_date is None or cfg.in_scope(unit.trade_date)]


def load_intraday(cfg: Any, clock: SessionClock) -> dict[tuple[str, date], IntradayDay]:
    """Every readable day of every symbol, reduced to its at-or-before-cutoff facts."""
    from ..audit.reader import open_unit

    plan = plan_read(cfg, "ORIGIN")
    scheduled = set(clock.minutes)
    days: dict[tuple[str, date], IntradayDay] = {}
    for unit in _units(plan, cfg):
        if unit.cutoff_partition != AT_OR_BEFORE:  # plan_read already guarantees this
            raise SnapshotError("reader", "a post-cutoff unit reached the feature loader")
        record = days.setdefault((unit.symbol, unit.trade_date),
                                 IntradayDay(unit.symbol, unit.trade_date))
        rows = open_unit(plan, unit.unit_id).to_pylist()
        seen: dict[int, dict[str, Any]] = {}
        for row in sorted(rows, key=lambda item: item["bar_end"]):
            minute = row["bar_end"].hour * 60 + row["bar_end"].minute
            if minute not in scheduled:
                continue  # auction calls are acceptable but are not part of B_t
            if not _valid(row):
                record.invalid_bars += 1
                continue
            if minute in seen:
                if seen[minute] == row:
                    record.duplicate_bars += 1
                else:
                    record.conflicting_bars += 1
                continue
            seen[minute] = row
            high, low = _float(row["high"]), _float(row["low"])
            record.closes[minute] = _float(row["close"])
            record.opens[minute] = _float(row["open"])
            record.highs[minute] = high
            record.lows[minute] = low
            volume = _float(row.get("volume"))
            if volume is not None and volume >= 0:
                record.volumes[minute] = volume
            record.high = high if record.high is None else max(record.high, high)
            record.low = low if record.low is None else min(record.low, low)
    return days


def load_labels(cfg: Any, source: str) -> dict[tuple[str, date], float]:
    """Daily raw close per (symbol, trade_date) from one label role.

    ``source`` is ``gold`` or ``silver``; the arm decides which one trains
    (S07), and scoring is always Gold (§2.2).
    """
    from ..audit.reader import open_unit

    role = {"gold": "gold_labels", "silver": "silver_labels"}[source]
    plan = plan_read(cfg, "LABEL")
    labels: dict[tuple[str, date], float] = {}
    for unit in _units(plan, cfg):
        if unit.role != role:
            continue
        for row in open_unit(plan, unit.unit_id).to_pylist():
            day = row.get("trade_date") or unit.trade_date
            close = _float(row.get("close"))
            # A label unit can carry rows for more than its own partition day,
            # so the scope gate is re-applied per row and not only per unit.
            if close is None or close <= 0 or (day is not None and not cfg.in_scope(day)):
                continue
            key = (unit.symbol, day)
            if key in labels and labels[key] != close:
                raise SnapshotError("labels", "two different closes for one symbol-day",
                                    symbol=unit.symbol, source=source)
            labels[key] = close
    return labels


def load_ca(cfg: Any) -> dict[tuple[str, date], float]:
    """Cash-dividend ledger by ex-date.

    Cash dividends only, from one source: M1 found SETSMART ``prior`` is the
    previous close, so the second leg of the Q10 cross-check does not exist.
    A day the ledger does not cover is ``XD_UNKNOWN`` and fails closed
    (FEATURES.md §3.5) — no ledger is not evidence of no dividend. The covered
    window is the span of the Silver series the ledger was emitted from, which
    ``dataset`` resolves.
    """
    from ..audit.reader import open_unit

    plan = plan_read(cfg, "CA")
    ledger: dict[tuple[str, date], float] = {}
    for unit in _units(plan, cfg):
        if unit.role != "ca":
            continue
        for row in open_unit(plan, unit.unit_id).to_pylist():
            day = row.get("ex_date_partition_only")
            amount = _float(row.get("amount"))
            if day is None or amount is None:
                continue
            ledger[(unit.symbol, day)] = ledger.get((unit.symbol, day), 0.0) + amount
    return ledger
