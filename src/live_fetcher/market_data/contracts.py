"""Small runtime contracts for live market data and prediction slots."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum


class DataKind(StrEnum):
    UNKNOWN = "unknown"
    QUOTE_SNAPSHOT = "quote_snapshot"
    TRUE_1M_BAR = "true_1m_bar"
    PROVIDER_1M_BAR = "provider_1m_bar"
    PROVIDER_AGGREGATE = "provider_aggregate"
    BAR_30M = "bar_30m"


class DataQuality(StrEnum):
    UNKNOWN = "unknown"
    INVALID = "invalid"
    DEGRADED = "degraded"
    HEALTHY = "healthy"


_QUALITY_RANK = {
    DataQuality.HEALTHY: 0,
    DataQuality.DEGRADED: 1,
    DataQuality.UNKNOWN: 2,
    DataQuality.INVALID: 3,
}


def worst_quality(*values: str | DataQuality) -> DataQuality:
    """Return the least trustworthy quality while retaining legacy strings."""
    qualities = [DataQuality(value) for value in values]
    return max(qualities, key=_QUALITY_RANK.__getitem__)


@dataclass(frozen=True)
class RuntimeDataContract:
    kind: DataKind
    provenance: str
    source_data_time: datetime
    quality: DataQuality
    received_time: datetime | None = None

    def __post_init__(self) -> None:
        if not self.provenance.strip():
            raise ValueError("provenance must be non-empty")
        for name, value in (("source_data_time", self.source_data_time), ("received_time", self.received_time)):
            if value is not None and (value.tzinfo is None or value.utcoffset() is None):
                raise ValueError(f"{name} must be timezone-aware")

    def require(self, kind: DataKind) -> None:
        if self.kind is not kind:
            raise ValueError(f"{kind.value} required; received {self.kind.value}")


@dataclass(frozen=True)
class LogicalSlotIdentity:
    task: str
    horizon: str
    symbol: str
    origin_trade_date: str
    source: str | None = None

    def __post_init__(self) -> None:
        if not all((self.task, self.horizon, self.symbol, self.origin_trade_date)):
            raise ValueError("logical slot identity fields must be non-empty")
        if self.source is not None and not self.source.strip():
            raise ValueError("source must be non-empty when supplied")

    def as_dict(self) -> dict[str, str]:
        fields = {
            "task": self.task,
            "horizon": self.horizon,
            "symbol": self.symbol,
            "origin_trade_date": self.origin_trade_date,
        }
        if self.source is not None:
            fields["source"] = self.source
        return fields


@dataclass(frozen=True)
class SnapshotRecord:
    """Normalized immutable input; event_end is completion, never bar-open time.

    Fields retain owner-declared values/units without constructing model features.
    Daily references use event_start == event_end and a non-empty reference_kind.
    """

    kind: str
    data_kind: str
    symbol: str
    provider_symbol: str
    source: str
    interval: str
    trade_date: str
    event_start: datetime
    event_end: datetime
    received_at: datetime
    ingested_at: datetime
    timestamp_convention: str
    price_basis: str
    fields: tuple[tuple[str, float], ...]
    units: tuple[tuple[str, str], ...]
    content_hash: str
    revision_id: str
    revision_no: int
    complete: bool
    session: str
    quality: str
    reference_kind: str | None = None
    is_imputed: bool = False

    @property
    def identity(self) -> tuple:
        return (self.kind, self.symbol, self.provider_symbol, self.source, self.interval,
                self.trade_date, self.event_start, self.event_end, self.price_basis, self.reference_kind)
