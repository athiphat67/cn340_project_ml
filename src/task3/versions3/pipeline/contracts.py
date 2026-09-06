"""Canonical serialization, SHA-256 hashing and pin verification.

Protocol 12.1: hashes are SHA-256 over real bytes; structured config is
canonicalized with sorted keys, UTF-8 and LF before hashing.
Protocol 1.4 / 3.10: every input that can change a result is pinned by path and
checksum, and the pipeline asserts those pins before it runs — a mismatch stops
the run, it never warns.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any, Iterable, Mapping

import yaml

from .errors import ContractError

HASH_PATTERN = re.compile(r"^[0-9a-f]{64}$")
_CHUNK_BYTES = 1024 * 1024


def _json_default(value: Any) -> Any:
    """Serialize the few non-JSON types a config or manifest may carry.

    Dates and paths get one deterministic textual form; anything else stops the
    run rather than being hashed under an accidental repr.
    """
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, Decimal):
        return format(value, "f")
    raise ContractError(
        "value cannot be canonicalized",
        first_bad_key=type(value).__name__,
        expected="JSON-serializable value, date, Decimal or Path",
        actual=repr(value),
    )


def canonical_text(payload: Any) -> str:
    """Return the canonical JSON text of a structured payload (protocol 12.1)."""
    return (
        json.dumps(
            payload,
            sort_keys=True,
            ensure_ascii=False,
            separators=(",", ":"),
            allow_nan=False,
            default=_json_default,
        )
        + "\n"
    )


def canonical_bytes(payload: Any) -> bytes:
    """Canonical JSON bytes: sorted keys, UTF-8, LF."""
    return canonical_text(payload).encode("utf-8")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path | str) -> str:
    """Hash file bytes without parsing or materializing the file."""
    path = Path(path)
    digest = hashlib.sha256()
    try:
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(_CHUNK_BYTES), b""):
                digest.update(chunk)
    except FileNotFoundError as error:
        raise ContractError(
            "pinned file is missing",
            first_bad_key=str(path),
            expected="file present",
            actual="FileNotFoundError",
        ) from error
    return digest.hexdigest()


def sha256_canonical(payload: Any) -> str:
    """Hash a structured payload through its canonical form."""
    return sha256_bytes(canonical_bytes(payload))


def normalize_hash(value: Any, *, name: str | None = None) -> str:
    """Return a validated lowercase SHA-256 digest.

    Truncated digests such as the ``20e2b81d…1d9543`` form used inside the
    documents are rejected: a pin has to be verifiable byte for byte.
    """
    if not isinstance(value, str):
        raise ContractError(
            "sha256 pin must be a string",
            first_bad_key=name,
            expected="64 lowercase hex characters",
            actual=type(value).__name__,
        )
    candidate = value.strip().lower()
    if not HASH_PATTERN.match(candidate):
        raise ContractError(
            "sha256 pin is not a full digest",
            first_bad_key=name,
            expected="64 lowercase hex characters",
            actual=value,
        )
    return candidate


def load_yaml(path: Path | str) -> Any:
    """Load YAML with the safe loader; parse errors stop the run."""
    path = Path(path)
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError as error:
        raise ContractError(
            "yaml file is missing",
            first_bad_key=str(path),
            expected="file present",
            actual="FileNotFoundError",
        ) from error
    try:
        return yaml.safe_load(text)
    except yaml.YAMLError as error:
        raise ContractError(
            "yaml file could not be parsed",
            first_bad_key=str(path),
            expected="valid YAML",
            actual=str(error),
        ) from error


def load_json(path: Path | str) -> Any:
    path = Path(path)
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError as error:
        raise ContractError(
            "json file is missing",
            first_bad_key=str(path),
            expected="file present",
            actual="FileNotFoundError",
        ) from error
    try:
        return json.loads(text)
    except json.JSONDecodeError as error:
        raise ContractError(
            "json file could not be parsed",
            first_bad_key=str(path),
            expected="valid JSON",
            actual=str(error),
        ) from error


#: Pin states of protocol 1.4 for an artifact that does not exist yet. A pin in
#: one of these states carries no digest and must never be treated as verified.
PIN_STATE_PINNED = "PINNED"
UNBUILT_PIN_STATES: frozenset[str] = frozenset({"NOT_CREATED", "DEFINED_NOT_BUILT"})


@dataclass(frozen=True)
class Pin:
    """One row of the contract pinning register (protocol 1.4)."""

    name: str
    path: Path
    sha256: str
    role: str = ""
    state: str = PIN_STATE_PINNED

    @property
    def is_pinned(self) -> bool:
        return self.state == PIN_STATE_PINNED

    def resolve(self, root: Path | None = None) -> Path:
        path = Path(self.path)
        if path.is_absolute() or root is None:
            return path
        return Path(root) / path


def verify_pin(pin: Pin, *, root: Path | None = None) -> str:
    """Verify one pin and return the observed digest, or stop the run."""
    if not pin.is_pinned:
        raise ContractError(
            "artifact is declared but not built yet, so it cannot be verified",
            first_bad_key=pin.name,
            expected=PIN_STATE_PINNED,
            actual=pin.state,
        )
    expected = normalize_hash(pin.sha256, name=pin.name)
    target = pin.resolve(root)
    if not target.is_file():
        raise ContractError(
            "pinned artifact is missing",
            first_bad_key=pin.name,
            expected=str(target),
            actual="MISSING",
            context={"role": pin.role},
        )
    actual = sha256_file(target)
    if actual != expected:
        raise ContractError(
            "pinned artifact hash mismatch",
            first_bad_key=pin.name,
            expected=expected,
            actual=actual,
            context={"path": str(target), "role": pin.role},
        )
    return actual


def verify_pins(pins: Iterable[Pin], *, root: Path | None = None) -> dict[str, str]:
    """Verify every pin in name order and return ``{name: sha256}``.

    Fail-closed: the first mismatch raises, so a run never starts on partially
    verified inputs (protocol 3.10).
    """
    verified: dict[str, str] = {}
    for pin in sorted(pins, key=lambda item: item.name):
        if pin.name in verified:
            raise ContractError(
                "duplicate pin name",
                first_bad_key=pin.name,
                expected="unique pin names",
                actual=pin.name,
            )
        verified[pin.name] = verify_pin(pin, root=root)
    return verified


def pins_from_mapping(
    entries: Mapping[str, Mapping[str, Any]], *, role: str = ""
) -> tuple[Pin, ...]:
    """Build pins from a ``{name: {path, sha256}}`` mapping."""
    pins: list[Pin] = []
    for name in sorted(entries):
        entry = entries[name]
        if not isinstance(entry, Mapping) or "path" not in entry or "sha256" not in entry:
            raise ContractError(
                "pin entry needs both path and sha256",
                first_bad_key=name,
                expected="{path, sha256}",
                actual=entry,
            )
        pins.append(
            Pin(
                name=name,
                path=Path(str(entry["path"])),
                sha256=normalize_hash(entry["sha256"], name=name),
                role=str(entry.get("role", role)),
            )
        )
    return tuple(pins)
