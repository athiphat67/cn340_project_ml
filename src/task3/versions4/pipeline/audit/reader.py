"""Q01 gate and purpose-scoped reading (IMPLEMENTATION.md §4.2, protocol §3.5).

A unit whose bounds cannot be proven from its path before decode is refused, and
``open_unit`` is the only way a row is ever decoded. ``ORIGIN`` sees the
at-or-before-cutoff partition only (S20 rule 5).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any, Literal

import pyarrow as pa

from ..snapshot.build import parse_unit_dir, read_unit
from ..snapshot.spec import SnapshotError, sha256_file
from ..snapshot.verify import require_ready
from .config import AuditConfig

Purpose = Literal["STRUCTURE", "ORIGIN", "LABEL", "CA"]

AT_OR_BEFORE = "AT_OR_BEFORE_15_59"

#: Which roles each purpose may open (registries/snapshot_s1_spec.json).
PURPOSE_ROLES: dict[str, tuple[str, ...]] = {
    "STRUCTURE": ("intraday",),
    "ORIGIN": ("intraday",),
    "LABEL": ("gold_labels", "silver_labels"),
    "CA": ("ca", "setsmart_eod"),
}


@dataclass(frozen=True)
class Blocker:
    check_id: str
    reason_code: str
    detail: str

    def to_record(self) -> dict[str, Any]:
        return {"check_id": self.check_id, "reason_code": self.reason_code, "detail": self.detail}


@dataclass(frozen=True)
class ReadUnit:
    unit_id: str
    role: str
    source: str | None
    symbol: str
    trade_date: date | None
    cutoff_partition: str | None
    variant: str | None
    path: Path


@dataclass(frozen=True)
class ReadPlan:
    purpose: Purpose
    units: tuple[ReadUnit, ...]
    proof: dict[str, Any]

    def unit(self, unit_id: str) -> ReadUnit:
        for item in self.units:
            if item.unit_id == unit_id:
                return item
        raise SnapshotError("reader", "unit is not in the read plan", unit=unit_id)


def assert_snapshot_ready(snapshot: Path) -> Blocker | None:
    try:
        require_ready(snapshot)
    except SnapshotError as error:
        return Blocker("Q01", "SNAPSHOT_NOT_READY", error.reason)
    return None


def plan_read(cfg: AuditConfig, purpose: Purpose) -> ReadPlan | Blocker:
    """Build the read plan from directory names alone; nothing is decoded here."""
    roles = PURPOSE_ROLES[purpose]
    units: list[ReadUnit] = []
    unprovable = 0
    for path in sorted(cfg.snapshot.rglob("part.parquet")):
        relative = path.parent.relative_to(cfg.snapshot)
        try:
            fields = parse_unit_dir(relative)
        except (KeyError, ValueError):
            unprovable += 1
            continue
        if fields["role"] not in roles:
            continue
        day = fields.get("trade_date")
        if day is not None and not cfg.in_bounds(day):
            unprovable += 1
            continue
        if fields["symbol"] not in set(cfg.intraday_symbols) | set(cfg.label_symbols):
            unprovable += 1
            continue
        if purpose == "ORIGIN" and fields.get("cutoff_partition") != AT_OR_BEFORE:
            continue
        units.append(ReadUnit(
            unit_id=relative.as_posix(), role=fields["role"], source=fields.get("source"),
            symbol=fields["symbol"], trade_date=day,
            cutoff_partition=fields.get("cutoff_partition"), variant=fields.get("adjusted"),
            path=path))
    if unprovable:
        return Blocker("Q01", "UNPROVABLE_BOUNDS",
                       f"{unprovable} unit paths did not prove their bounds before decode")
    dated = [unit.trade_date for unit in units if unit.trade_date is not None]
    return ReadPlan(
        purpose=purpose,
        units=tuple(units),
        proof={
            "purpose": purpose,
            "units": len(units),
            "roles": sorted({unit.role for unit in units}),
            "symbols": sorted({unit.symbol for unit in units}),
            "min_trade_date": min(dated).isoformat() if dated else None,
            "max_trade_date": max(dated).isoformat() if dated else None,
            "bounds_source": "directory names only; no row was decoded to build this plan",
            "partitions": sorted({unit.cutoff_partition for unit in units
                                  if unit.cutoff_partition is not None}),
        },
    )


def open_unit(plan: ReadPlan, unit_id: str) -> pa.Table:
    """Decode one planned unit. Anything outside the plan raises."""
    return read_unit(plan.unit(unit_id).path)


def unit_digest(plan: ReadPlan, unit_id: str) -> str:
    return sha256_file(plan.unit(unit_id).path)
