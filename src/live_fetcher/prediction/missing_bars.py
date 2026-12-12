"""Prepare marked synthetic bars from validated, cutoff-safe observations."""

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Iterable

from ..market_data.contracts import SnapshotRecord
from .input_snapshot import SnapshotError, instant


def session_bounds(day: date, session: str) -> tuple[time, time]:
    """Reference M1 session grid, including the SET's 2024 afternoon change."""
    if session == "morning":
        return time(10), time(12, 30)
    if session == "afternoon":
        return (time(14) if day >= date(2024, 3, 25) else time(14, 30)), time(16, 30)
    raise SnapshotError("unsupported_session_grid")


@dataclass(frozen=True)
class PreparedBar:
    start: datetime
    end: datetime
    open: float
    high: float
    low: float
    close: float
    volume: float
    imputed: bool
    origin: SnapshotRecord


def prepare_session_bars(records: Iterable[SnapshotRecord], *, symbol: str, source: str | frozenset[str],
                         session: str, start: datetime, end: datetime,
                         event_cutoff: datetime, receipt_cutoff: datetime,
                         carry: SnapshotRecord | None = None) -> tuple[PreparedBar, ...]:
    """Fill M1 gaps inside one explicit session; the caller owns model eligibility.

    ``carry`` is the last real bar before ``start`` (team policy: a missing leading
    bar takes the previous close with volume 0). It must itself meet both cutoffs.
    """
    start, end, event_cutoff, receipt_cutoff = map(instant, (start, end, event_cutoff, receipt_cutoff))
    # ``source`` may name several merged member sources (Yahoo + Settrade tail).
    sources = {source} if isinstance(source, str) else set(source)
    minute = timedelta(minutes=1)
    if (start >= end or start.date() != (end - minute).date()
            or any(t.second or t.microsecond for t in (start, end))):
        raise SnapshotError("invalid_session_bounds")
    observed = {}
    for record in records:
        if (record.kind != "bars" or record.symbol != symbol or record.source not in sources
                or record.interval != "1m" or record.session != session):
            continue
        begin, finish = instant(record.event_start), instant(record.event_end)
        if not start <= begin < end or finish > event_cutoff:
            continue
        if instant(record.received_at) > receipt_cutoff or instant(record.ingested_at) > receipt_cutoff:
            continue
        if finish != begin + minute or begin.second or begin.microsecond or begin in observed:
            raise SnapshotError("invalid_or_duplicate_session_bar")
        observed[begin] = record
    result = []
    previous = None
    if (carry is not None and carry.kind == "bars" and carry.symbol == symbol and carry.complete
            and instant(carry.event_end) <= start and instant(carry.event_end) <= event_cutoff
            and instant(carry.received_at) <= receipt_cutoff and instant(carry.ingested_at) <= receipt_cutoff
            and "close" in dict(carry.fields)):
        previous = carry
    current = start
    while current + minute <= min(end, event_cutoff):
        record = observed.get(current)
        if record:
            fields = dict(record.fields)
            if not record.complete or not {"open", "high", "low", "close", "volume"} <= fields.keys():
                raise SnapshotError("incomplete_session_bar")
            previous = record
            result.append(PreparedBar(current, current + minute, *(fields[k] for k in
                ("open", "high", "low", "close", "volume")), False, record))
        elif previous:
            close = dict(previous.fields)["close"]
            result.append(PreparedBar(current, current + minute, close, close, close, close, 0, True, previous))
        current += minute
    return tuple(result)
