"""Append-only validation ledger for Task 3 v3 (protocol 11.3).

The ledger is the permission boundary in front of OOF scoring.  A caller first
appends an ``ACCESS`` record and receives a :class:`ValidationPermit`; the M7
runner accepts only that permit.  Results are added as a second ``OUTCOME``
record, never by editing the access record in place.
"""

from __future__ import annotations

import fcntl
import json
import os
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping
from zoneinfo import ZoneInfo

from ..contracts import canonical_text, normalize_hash, sha256_canonical
from ..errors import LedgerError

TIMEZONE = ZoneInfo("Asia/Bangkok")
REQUIRED_HASHES: tuple[str, ...] = (
    "feature",
    "split",
    "data",
    "code",
    "environment",
)

#: Why a run touched OOF. Protocol 10.2 requires negative controls to be
#: labelled so they can never be counted as candidates or selected. The role
#: is deliberately *outside* the identity digest: identity answers what was
#: run, not why, and keeping it out leaves every existing record's
#: ``identity_sha256`` reproducible.
RUN_ROLE_CANDIDATE = "candidate"
RUN_ROLE_NEGATIVE_CONTROL = "negative_control"
RUN_ROLES: tuple[str, ...] = (RUN_ROLE_CANDIDATE, RUN_ROLE_NEGATIVE_CONTROL)


@dataclass(frozen=True)
class ValidationPermit:
    """Identity of one ledgered OOF access."""

    ledger_path: Path
    access_seq: int
    symbol: str
    config_id: str
    config_sha256: str
    model_variant: str
    feature_set: str
    run_id: str
    identity_sha256: str
    run_role: str = RUN_ROLE_CANDIDATE


def _timestamps() -> dict[str, str]:
    now = datetime.now(timezone.utc)
    return {
        "utc": now.isoformat().replace("+00:00", "Z"),
        "asia_bangkok": now.astimezone(TIMEZONE).isoformat(),
    }


def _read_records(stream: Any, *, path: Path) -> list[dict[str, Any]]:
    stream.seek(0)
    records: list[dict[str, Any]] = []
    for number, line in enumerate(stream, start=1):
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except json.JSONDecodeError as error:
            raise LedgerError(
                "validation ledger contains invalid JSON",
                first_bad_key=f"{path}:{number}",
                expected="one canonical JSON object per line",
                actual=line.rstrip("\n"),
            ) from error
        expected_seq = len(records) + 1
        if record.get("access_seq") != expected_seq:
            raise LedgerError(
                "validation ledger sequence is not contiguous",
                first_bad_key=f"{path}:{number}",
                expected=expected_seq,
                actual=record.get("access_seq"),
            )
        records.append(record)
    return records


def _append(path: Path, record: Mapping[str, Any]) -> dict[str, Any]:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+", encoding="utf-8") as stream:
        fcntl.flock(stream.fileno(), fcntl.LOCK_EX)
        try:
            records = _read_records(stream, path=path)
            document = {"access_seq": len(records) + 1, **dict(record)}
            stream.seek(0, os.SEEK_END)
            stream.write(canonical_text(document))
            stream.flush()
            os.fsync(stream.fileno())
        finally:
            fcntl.flock(stream.fileno(), fcntl.LOCK_UN)
    return document


def _access_identity(record: Mapping[str, Any]) -> dict[str, Any]:
    """Rebuild the immutable identity whose digest authorizes OOF work."""
    try:
        hashes = dict(record["hashes"])
        seed_set = dict(record["seed_set"])
    except (KeyError, TypeError, ValueError) as error:
        raise LedgerError(
            "validation access record has no complete identity",
            first_bad_key=record.get("access_seq"),
            expected=["hashes", "seed_set"],
            actual=sorted(str(key) for key in record),
        ) from error
    return {
        "symbol": str(record.get("symbol")),
        "config_id": str(record.get("config_id")),
        "config_sha256": str(record.get("config_sha256")),
        "model_variant": str(record.get("model_variant")),
        "feature_set": str(record.get("feature_set")),
        "hashes": hashes,
        "seed_set": seed_set,
        "run_id": str(record.get("run_id")),
    }


def append_access(
    path: Path,
    *,
    actor: str,
    reason: str,
    symbol: str,
    config_id: str,
    config_sha256: str,
    model_variant: str,
    feature_set: str,
    hashes: Mapping[str, str],
    seed_set: Mapping[str, Any],
    run_id: str,
    run_role: str = RUN_ROLE_CANDIDATE,
) -> ValidationPermit:
    """Append the record that must exist before M7 may touch OOF rows."""
    if str(run_role) not in RUN_ROLES:
        raise LedgerError(
            "validation access record has an unregistered run role",
            first_bad_key="run_role",
            expected=list(RUN_ROLES),
            actual=str(run_role),
        )
    missing = [name for name in REQUIRED_HASHES if name not in hashes]
    if missing:
        raise LedgerError(
            "validation access record is missing a required hash",
            first_bad_key=missing[0],
            expected=list(REQUIRED_HASHES),
            actual=sorted(str(name) for name in hashes),
        )
    normalized_hashes = {
        name: normalize_hash(hashes[name], name=f"hashes.{name}")
        for name in REQUIRED_HASHES
    }
    identity = {
        "symbol": str(symbol),
        "config_id": str(config_id),
        "config_sha256": normalize_hash(config_sha256, name="config_sha256"),
        "model_variant": str(model_variant),
        "feature_set": str(feature_set),
        "hashes": normalized_hashes,
        "seed_set": dict(seed_set),
        "run_id": str(run_id),
    }
    identity_sha256 = sha256_canonical(identity)
    record = _append(
        Path(path),
        {
            "record_type": "ACCESS",
            "timestamps": _timestamps(),
            "actor": str(actor),
            "reason": str(reason),
            "run_role": str(run_role),
            **identity,
            "identity_sha256": identity_sha256,
            "status": "STARTED",
            "metric_visibility_before": False,
            "metric_visibility_after": False,
        },
    )
    return ValidationPermit(
        ledger_path=Path(path).resolve(),
        access_seq=int(record["access_seq"]),
        symbol=str(symbol),
        config_id=str(config_id),
        config_sha256=identity["config_sha256"],
        model_variant=str(model_variant),
        feature_set=str(feature_set),
        run_id=str(run_id),
        identity_sha256=identity_sha256,
        run_role=str(run_role),
    )


def append_outcome(
    path: Path,
    *,
    permit: ValidationPermit,
    status: str,
    artifact_hashes: Mapping[str, str],
    row_counts: Mapping[str, int],
    gate_results: Mapping[str, str],
    metrics: Mapping[str, Any],
) -> dict[str, Any]:
    """Append the outcome linked to an existing access record."""
    resolved = Path(path).resolve()
    if resolved != permit.ledger_path:
        raise LedgerError(
            "validation permit belongs to another ledger",
            first_bad_key=str(path),
            expected=str(permit.ledger_path),
            actual=str(resolved),
        )
    assert_permit(
        permit,
        symbol=permit.symbol,
        config_id=permit.config_id,
        model_variant=permit.model_variant,
        run_id=permit.run_id,
    )
    document = _append(
        Path(path),
        {
            "record_type": "OUTCOME",
            "timestamps": _timestamps(),
            "run_role": permit.run_role,
            "corrects_access_seq": permit.access_seq,
            "identity_sha256": permit.identity_sha256,
            "symbol": permit.symbol,
            "config_id": permit.config_id,
            "model_variant": permit.model_variant,
            "run_id": permit.run_id,
            "status": str(status),
            "artifact_hashes": dict(artifact_hashes),
            "row_counts": {str(key): int(value) for key, value in row_counts.items()},
            "gate_results": dict(gate_results),
            "metrics": dict(metrics),
            "metric_visibility_before": False,
            "metric_visibility_after": bool(metrics),
        },
    )
    return document


def assert_permit(
    permit: ValidationPermit,
    *,
    symbol: str,
    config_id: str,
    model_variant: str,
    run_id: str,
) -> None:
    """Refuse OOF work whose identity differs from its access record."""
    try:
        with permit.ledger_path.open("r", encoding="utf-8") as stream:
            fcntl.flock(stream.fileno(), fcntl.LOCK_SH)
            try:
                records = _read_records(stream, path=permit.ledger_path)
            finally:
                fcntl.flock(stream.fileno(), fcntl.LOCK_UN)
    except FileNotFoundError as error:
        raise LedgerError(
            "validation permit has no ledger file",
            first_bad_key=str(permit.ledger_path),
            expected="an existing ACCESS record",
            actual="missing",
        ) from error
    if permit.access_seq < 1 or permit.access_seq > len(records):
        raise LedgerError(
            "validation permit sequence is absent from the ledger",
            first_bad_key=permit.access_seq,
            expected=f"1..{len(records)}",
            actual=permit.access_seq,
        )
    access = records[permit.access_seq - 1]
    recorded_identity_sha256 = sha256_canonical(_access_identity(access))
    permit_identity = (
        permit.symbol,
        permit.config_id,
        permit.config_sha256,
        permit.model_variant,
        permit.feature_set,
        permit.run_id,
    )
    recorded_identity = (
        str(access.get("symbol")),
        str(access.get("config_id")),
        str(access.get("config_sha256")),
        str(access.get("model_variant")),
        str(access.get("feature_set")),
        str(access.get("run_id")),
    )
    if (
        access.get("record_type") != "ACCESS"
        or access.get("identity_sha256") != permit.identity_sha256
        or access.get("identity_sha256") != recorded_identity_sha256
        or recorded_identity != permit_identity
    ):
        raise LedgerError(
            "validation permit does not match its ledger record",
            first_bad_key=permit.access_seq,
            expected=["ACCESS", permit.identity_sha256, list(permit_identity)],
            actual=[
                access.get("record_type"),
                access.get("identity_sha256"),
                recorded_identity_sha256,
                list(recorded_identity),
            ],
        )
    actual = (permit.symbol, permit.config_id, permit.model_variant, permit.run_id)
    expected = (str(symbol), str(config_id), str(model_variant), str(run_id))
    if actual != expected:
        raise LedgerError(
            "validation permit does not match the requested OOF run",
            first_bad_key="validation_permit",
            expected=list(expected),
            actual=list(actual),
        )
