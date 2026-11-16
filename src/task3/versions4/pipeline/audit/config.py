"""Audit configuration (IMPLEMENTATION.md §5).

Every key is required and nothing has a default. The three values M1 exists to
produce — ``staleness_threshold``, ``label_lag`` and ``min_coverage`` — are
rejected outright: if one appears here, somebody guessed it before the audit.
"""

from __future__ import annotations

import json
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
    "session_schedule", "calendar_evidence", "close_corroboration",
)


def _minute(text: str) -> int:
    parsed = time.fromisoformat(str(text))
    return parsed.hour * 60 + parsed.minute


@dataclass(frozen=True)
class SessionSchedule:
    """The SET session the owner approved in S26, in minutes of the day.

    This is an approved input, not something measured from the bars, so using
    it does not infer a schedule from the last bar of the day (S14).
    """
    core: tuple[tuple[int, int], ...]
    calls: tuple[tuple[int, int], ...]

    @classmethod
    def from_config(cls, raw: dict[str, Any]) -> "SessionSchedule":
        return cls(
            core=tuple((_minute(start), _minute(end)) for start, end in raw["core"]),
            calls=tuple((_minute(start), _minute(end)) for start, end in raw["calls"]),
        )

    @property
    def expected_minutes(self) -> set[int]:
        """Minutes a bar is expected in; the midday break is deliberately absent."""
        return {minute for start, end in self.core for minute in range(start, end + 1)}

    @property
    def acceptable_minutes(self) -> set[int]:
        """Expected minutes plus the auction calls, where a bar may appear but is not owed."""
        return self.expected_minutes | {minute for start, end in self.calls
                                        for minute in range(start, end + 1)}


@dataclass(frozen=True)
class AcceptedValues:
    """M1 outputs the owner approved (S26), read from the registry, never from config."""
    path: Path
    staleness_threshold_seconds: int | None
    min_coverage_bars: int | None
    label_lag: int | None
    unusable: dict[tuple[str, date], str]
    no_prediction: dict[tuple[str, date], str]
    declared: dict[str, Any]

    @classmethod
    def load(cls, path: Path) -> "AcceptedValues":
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
        values = raw["values"]

        def approved(name: str) -> Any:
            entry = values.get(name, {})
            return entry.get("value") if entry.get("status") == "APPROVED" else None

        unusable: dict[tuple[str, date], str] = {}
        for entry in raw.get("unusable_dates", []):
            if entry.get("status") != "APPROVED":
                continue
            day = date.fromisoformat(entry["trade_date"])
            for symbol in entry["symbols"]:
                unusable[(symbol, day)] = entry["reason"]
        # S27: no origin and no target on these days, but the bars stay in history.
        no_prediction: dict[tuple[str, date], str] = {}
        for entry in raw.get("no_prediction_dates", []):
            if entry.get("status") != "APPROVED":
                continue
            for day in entry["trade_dates"]:
                no_prediction[(entry["symbol"], date.fromisoformat(day))] = entry["reason"]
        return cls(
            path=Path(path),
            staleness_threshold_seconds=approved("staleness_threshold_seconds"),
            min_coverage_bars=approved("min_coverage_bars"),
            label_lag=approved("label_lag"),
            unusable=unusable,
            no_prediction=no_prediction,
            declared={name: entry["value"]
                      for name, entry in raw.get("declared_not_approved", {}).items()},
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
    session_schedule: SessionSchedule
    calendar_evidence: str
    close_corroboration: str
    accepted: AcceptedValues | None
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
        session_schedule=SessionSchedule.from_config(raw["session_schedule"]),
        calendar_evidence=str(raw["calendar_evidence"]),
        close_corroboration=str(raw["close_corroboration"]),
        accepted=(AcceptedValues.load(Path(raw["accepted_values"]))
                  if raw.get("accepted_values") else None),
        config_sha256=sha256_file(path),
    )
