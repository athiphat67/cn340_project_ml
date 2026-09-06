"""Audit configuration (IMPLEMENTATION.md §5).

Every key is required and nothing has a default. The three values M1 exists to
produce — ``staleness_threshold``, ``label_lag`` and ``min_coverage`` — are
rejected outright: if one appears here, somebody guessed it before the audit.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, time
from pathlib import Path
from typing import Any

import yaml

from ..snapshot.spec import SnapshotError, sha256_file

#: Outputs of M1, never inputs to it (§5).
FORBIDDEN_KEYS = ("staleness_threshold", "label_lag", "min_coverage")

REQUIRED_KEYS = (
    "protocol_revision", "scope", "manifest_path", "snapshot", "audit_train_start",
    "audit_train_end", "bounds_inclusive", "timezone", "cutoff", "intraday_symbols",
    "label_symbols", "label_sources", "check_ids", "fail_fast_checks", "output_root",
)


@dataclass(frozen=True)
class AuditConfig:
    protocol_revision: str
    scope: str
    manifest_path: Path
    snapshot: Path
    audit_train_start: date
    audit_train_end: date
    timezone: str
    cutoff: time
    intraday_symbols: tuple[str, ...]
    label_symbols: tuple[str, ...]
    label_sources: dict[str, str]
    check_ids: tuple[str, ...]
    fail_fast_checks: tuple[str, ...]
    output_root: Path
    config_sha256: str

    @property
    def cutoff_seconds(self) -> int:
        return self.cutoff.hour * 3600 + self.cutoff.minute * 60 + self.cutoff.second

    def in_bounds(self, value: date) -> bool:
        return self.audit_train_start <= value <= self.audit_train_end


def _as_date(value: Any, field: str) -> date:
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value))
    except ValueError as exc:
        raise SnapshotError("config", "date is not ISO-8601", field=field) from exc


def load_config(path: Path) -> AuditConfig:
    path = Path(path)
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise SnapshotError("config", "audit config is missing", path=path) from exc

    present = set(raw)
    guessed = sorted(present & set(FORBIDDEN_KEYS))
    if guessed:
        raise SnapshotError("config", "a value M1 has to measure was supplied as an input",
                            keys=guessed)
    missing = sorted(set(REQUIRED_KEYS) - present)
    if missing:
        raise SnapshotError("config", "required keys are absent", keys=missing)
    if raw["bounds_inclusive"] is not True:
        raise SnapshotError("config", "only inclusive bounds are specified by S17")

    return AuditConfig(
        protocol_revision=str(raw["protocol_revision"]),
        scope=str(raw["scope"]),
        manifest_path=Path(raw["manifest_path"]),
        snapshot=Path(raw["snapshot"]),
        audit_train_start=_as_date(raw["audit_train_start"], "audit_train_start"),
        audit_train_end=_as_date(raw["audit_train_end"], "audit_train_end"),
        timezone=str(raw["timezone"]),
        cutoff=time.fromisoformat(str(raw["cutoff"])),
        intraday_symbols=tuple(raw["intraday_symbols"]),
        label_symbols=tuple(raw["label_symbols"]),
        label_sources=dict(raw["label_sources"]),
        check_ids=tuple(raw["check_ids"]),
        fail_fast_checks=tuple(raw["fail_fast_checks"]),
        output_root=Path(raw["output_root"]),
        config_sha256=sha256_file(path),
    )
