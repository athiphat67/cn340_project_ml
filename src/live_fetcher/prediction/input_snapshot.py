"""Provider-neutral as-of reads and immutable, receipt-bounded input snapshots."""

from __future__ import annotations

from dataclasses import asdict, dataclass, fields as dataclass_fields
from datetime import date, datetime, timedelta
import hashlib
import json
import math
import re
from pathlib import Path
from typing import Mapping, Protocol

from ..market_data.contracts import SnapshotRecord
from ..market_data.source_merge import MEMBER_SOURCES, MERGED_SOURCE
from .prediction_schedule import RoundSlot, THAI


class SnapshotError(ValueError):
    """An input cannot establish the release's point-in-time requirements."""


def instant(value: str | datetime) -> datetime:
    result = datetime.fromisoformat(value.replace("Z", "+00:00")) if isinstance(value, str) else value
    if not isinstance(result, datetime) or result.tzinfo is None or result.utcoffset() is None:
        raise SnapshotError("input timestamp must be timezone-aware")
    return result.astimezone(THAI)


@dataclass(frozen=True)
class InputRequirement:
    kind: str
    symbols: tuple[str, ...]
    source: str
    interval: str
    lookback_days: int
    fields: tuple[str, ...]
    min_records: int
    sessions: tuple[str, ...]
    qualities: tuple[str, ...] = ("healthy",)
    price_bases: tuple[str, ...] = ("raw",)
    units: tuple[tuple[str, str], ...] = ()
    reference_kind: str | None = None
    contiguous: bool = False
    optional: bool = False
    allow_same_day: bool = False

    def __post_init__(self):
        if (self.kind not in {"bars", "daily_references"} or not self.symbols or not self.source
                or not self.interval or type(self.lookback_days) is not int or self.lookback_days < 1
                or type(self.min_records) is not int or self.min_records < 1
                or not self.fields or not self.sessions or not self.qualities or not self.price_bases
                or len(set(self.symbols)) != len(self.symbols)
                or type(self.optional) is not bool or type(self.allow_same_day) is not bool
                or (self.allow_same_day and self.kind != "daily_references")
                or (self.kind == "daily_references" and not self.reference_kind)):
            raise SnapshotError("incomplete input requirement")
        if any(not isinstance(getattr(self, name), tuple) for name in (
                "symbols", "fields", "sessions", "qualities", "price_bases", "units")):
            raise SnapshotError("input requirements must be immutable tuples")


@dataclass(frozen=True)
class InputRead:
    records: tuple[Mapping, ...]
    provenance: str
    complete: bool


class InputProvider(Protocol):
    def read_bars(self, symbols: tuple[str, ...], interval: str,
                  event_range: tuple[datetime, datetime], received_by: datetime,
                  *, source: str) -> InputRead: ...

    def read_daily_references(self, symbols: tuple[str, ...], date_range: tuple[date, date],
                              received_by: datetime, *, source: str) -> InputRead: ...


class RecordsInputProvider:
    """Boundary for existing validated exports, with no network or implicit source discovery."""

    def __init__(self, records: tuple[Mapping, ...], *, provenance: str):
        # Own the input so later edits to a caller's rows cannot mutate this provider.
        self.records = json.loads(json.dumps(records))
        self.provenance = provenance

    def read_bars(self, symbols, interval, event_range, received_by, *, source):
        start, end = event_range
        return InputRead(tuple(row for row in self.records
                               if row["kind"] == "bars" and row["symbol"] in symbols
                               and row["source"] == source
                               and row["interval"] == interval
                               and start <= instant(row["event_end"]) <= end
                               and instant(row["received_at"]) <= received_by
                               and instant(row["ingested_at"]) <= received_by), self.provenance, True)

    def read_daily_references(self, symbols, date_range, received_by, *, source):
        start, end = date_range
        return InputRead(tuple(row for row in self.records
                               if row["kind"] == "daily_references" and row["symbol"] in symbols
                               and row["source"] == source
                               and start <= date.fromisoformat(row["trade_date"]) <= end
                               and instant(row["received_at"]) <= received_by
                               and instant(row["ingested_at"]) <= received_by), self.provenance, True)


class FileInputProvider(RecordsInputProvider):
    """Read a JSON array of normalized export records with genuine ingestion evidence."""

    def __init__(self, path: str | Path):
        path = Path(path)
        super().__init__(json.loads(path.read_text(encoding="utf-8")), provenance=str(path))


@dataclass(frozen=True)
class InputSnapshot:
    slot_identity: tuple[str, ...]
    event_cutoff_at: datetime
    receipt_cutoff_at: datetime
    records: tuple[SnapshotRecord, ...]
    # Per-request source evidence and observed counts; no inferred minute completeness.
    coverage: tuple[tuple[str, str, int], ...]
    snapshot_id: str


def _record_payload(record: SnapshotRecord) -> dict:
    """Same JSON as ``asdict`` (fields hold only primitives and tuples), without deep copies."""
    return {name: getattr(record, name) for name in _RECORD_FIELDS}


_RECORD_FIELDS = tuple(field.name for field in dataclass_fields(SnapshotRecord))


def _record(raw: Mapping) -> SnapshotRecord:
    values = dict(raw)
    # Pi storage-only diagnostics are carried beside normalized records for
    # persistence, but remain outside the model feature/snapshot contract.
    for key in ("tick_volume", "spread"):
        diagnostic = values.pop(key, None)
        if diagnostic is not None and (isinstance(diagnostic, bool) or not isinstance(diagnostic, (int, float))
                                       or not math.isfinite(diagnostic) or diagnostic < 0):
            raise SnapshotError("invalid_market_data_diagnostic")
    for key in ("event_start", "event_end", "received_at", "ingested_at"):
        values[key] = instant(values[key])
    for key in ("fields", "units"):
        values[key] = tuple(sorted(values[key].items()))
    record = SnapshotRecord(**values)
    fields = dict(record.fields)
    if (not all((record.symbol, record.provider_symbol, record.source, record.timestamp_convention,
                 record.session, record.revision_id)) or record.complete is not True
            or isinstance(record.revision_no, bool) or not isinstance(record.revision_no, int)
            or record.revision_no < 0 or record.event_end < record.event_start
            or record.ingested_at < record.received_at
            or record.event_end > record.received_at
            or (record.kind == "bars" and record.trade_date != record.event_start.date().isoformat())
            or len(record.content_hash) != 64 or any(c not in "0123456789abcdef" for c in record.content_hash)
            or not fields or any(isinstance(value, bool) or not isinstance(value, (int, float))
                                 or not math.isfinite(value) for value in fields.values())):
        raise SnapshotError("invalid_input_evidence")
    if type(record.is_imputed) is not bool:
        raise SnapshotError("invalid_imputation_flag")
    if not fields.keys() <= dict(record.units).keys() or any(not isinstance(unit, str) or not unit for _, unit in record.units):
        raise SnapshotError("input_units_missing")
    if record.kind == "bars":
        interval = re.fullmatch(r"([1-9][0-9]*)([mh])", record.interval)
        if (interval is None or record.event_end - record.event_start != timedelta(
                minutes=int(interval[1]) * (60 if interval[2] == "h" else 1))):
            raise SnapshotError("invalid_bar_interval")
        if (record.data_kind not in {"true_1m_bar", "provider_1m_bar", "provider_aggregate", "bar_30m"}
                or (record.data_kind in {"true_1m_bar", "provider_1m_bar"} and record.interval != "1m")
                or (record.data_kind == "bar_30m" and record.interval != "30m")
                or record.reference_kind is not None
                or record.timestamp_convention != "bar_open" or record.event_start >= record.event_end
                or not {"open", "high", "low", "close"} <= fields.keys()
                or min(fields[name] for name in ("open", "high", "low", "close")) <= 0
                or fields["high"] < max(fields["open"], fields["close"], fields["low"])
                or fields["low"] > min(fields["open"], fields["close"])
                or fields.get("volume", 0) < 0
                or ("volume" in fields and "volume" not in dict(record.units))):
            raise SnapshotError("invalid_bar")
    elif (record.data_kind != "daily_reference" or record.interval != "1d"
          or not record.reference_kind or record.event_start != record.event_end
          or record.timestamp_convention != "reference_event"
          or any(fields[name] <= 0 for name in ("open", "high", "low", "close") if name in fields)):
        raise SnapshotError("invalid_daily_reference")
    return record


def _accepted_sources(source: str) -> frozenset[str]:
    """A merged contract admits its member sources; every other source admits itself."""
    return MEMBER_SOURCES if source == MERGED_SOURCE else frozenset({source})


def build_snapshot(provider: InputProvider, slot: RoundSlot, requirements: tuple[InputRequirement, ...],
                   *, event_cutoff_at: datetime, receipt_cutoff_at: datetime,
                   historical_replay: bool = False, exploratory_latest: bool = False) -> InputSnapshot:
    """Build a live point-in-time snapshot or an explicit event-time replay.

    Receipts may arrive after the slot's receipt cutoff (Yahoo lags ~30 min);
    the event cutoff alone bounds which bars may be used.
    """
    event_cutoff_at, receipt_cutoff_at = instant(event_cutoff_at), instant(receipt_cutoff_at)
    if (type(historical_replay) is not bool or type(exploratory_latest) is not bool
            or (not exploratory_latest and event_cutoff_at > slot.event_cutoff_at)
            or event_cutoff_at > receipt_cutoff_at or not requirements):
        raise SnapshotError("invalid_snapshot_boundary")
    selected: dict[tuple, SnapshotRecord] = {}
    coverage = []
    for requirement in requirements:
        start = event_cutoff_at - timedelta(days=requirement.lookback_days)
        if requirement.kind == "bars":
            result = provider.read_bars(requirement.symbols, requirement.interval,
                                        (start, event_cutoff_at), receipt_cutoff_at,
                                        source=requirement.source)
        else:
            result = provider.read_daily_references(requirement.symbols,
                (start.date(), slot.trade_date if requirement.allow_same_day
                 else slot.trade_date - timedelta(days=1)), receipt_cutoff_at,
                source=requirement.source)
        if result.complete is not True or not result.provenance:
            raise SnapshotError("input_read_incomplete")
        latest = {}
        for raw in result.records:
            # Recheck bounds even when a provider violates its query contract.
            if not (start <= instant(raw["event_end"]) <= event_cutoff_at
                    and instant(raw["received_at"]) <= receipt_cutoff_at
                    and instant(raw["ingested_at"]) <= receipt_cutoff_at):
                continue
            # The shared morning deadline excludes observations at 09:20 itself.
            # A caller that asks for the slot's own receipt cutoff keeps the strict rule;
            # the workbench passes the click time and relies on the event cutoff.
            strict = not historical_replay and receipt_cutoff_at <= instant(slot.receipt_cutoff_at)
            if slot.round == "morning" and not exploratory_latest and (
                    instant(raw["event_end"]) >= instant(slot.event_cutoff_at)
                    or (strict and (instant(raw["received_at"]) >= instant(slot.receipt_cutoff_at)
                                    or instant(raw["ingested_at"]) >= instant(slot.receipt_cutoff_at)))):
                continue
            if (raw["kind"] != requirement.kind or raw["source"] not in _accepted_sources(requirement.source)
                    or raw["symbol"] not in requirement.symbols or raw["interval"] != requirement.interval
                    or raw.get("session") not in requirement.sessions
                    or (requirement.kind == "daily_references" and (
                        date.fromisoformat(raw["trade_date"]) > slot.trade_date
                        or (date.fromisoformat(raw["trade_date"]) == slot.trade_date
                            and not requirement.allow_same_day)
                        or raw.get("reference_kind") != requirement.reference_kind))):
                continue
            # Defer quality validation until the eligible latest revision is selected.
            key = tuple(raw[name] for name in ("kind", "symbol", "provider_symbol", "source", "interval",
                                             "trade_date", "price_basis")) + (
                instant(raw["event_start"]), instant(raw["event_end"]), raw.get("reference_kind"))
            if isinstance(raw["revision_no"], bool) or not isinstance(raw["revision_no"], int):
                raise SnapshotError("invalid_revision_number")
            rank = (raw["revision_no"], instant(raw["received_at"]), instant(raw["ingested_at"]))
            previous = latest.get(key)
            if previous is not None and rank == previous[0] and raw != previous[1]:
                raise SnapshotError("ambiguous_input_revision")
            if previous is None or rank > previous[0]:
                latest[key] = (rank, raw)
        records = tuple(_record(raw) for _, raw in latest.values())
        for record in records:
            if (record.price_basis not in requirement.price_bases or record.quality not in requirement.qualities
                    or not set(requirement.fields) <= dict(record.fields).keys()
                    or not set(requirement.units) <= set(record.units)):
                raise SnapshotError("input_contract_mismatch")
        for symbol in requirement.symbols:
            series = sorted((row for row in records if row.symbol == symbol), key=lambda row: row.event_start)
            if len(series) < requirement.min_records and not requirement.optional:
                raise SnapshotError(f"input_coverage_missing:{symbol}")
            if requirement.contiguous and any(left.event_end != right.event_start
                                              for left, right in zip(series, series[1:])):
                raise SnapshotError(f"input_gap:{symbol}")
            coverage.append((result.provenance, symbol, len(series)))
        selected.update((row.identity, row) for row in records)
    records = tuple(sorted(selected.values(), key=lambda row: tuple(str(v) for v in row.identity)))
    payload = {"slot": slot.identity, "event_cutoff_at": event_cutoff_at.isoformat(),
               "receipt_cutoff_at": receipt_cutoff_at.isoformat(),
               "records": [_record_payload(record) for record in records], "coverage": coverage}
    digest = hashlib.sha256(json.dumps(payload, sort_keys=True, default=str, allow_nan=False).encode()).hexdigest()
    return InputSnapshot(slot.identity, event_cutoff_at, receipt_cutoff_at, records, tuple(coverage), digest)
