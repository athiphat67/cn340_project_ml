"""Atomic artifact writes with a SHA-256 sidecar (protocol 12.3).

Three rules, all fail-closed:

* an artifact is written to ``.tmp`` in the destination directory and moved with
  ``os.replace``, so a crash never leaves a half-written file behind;
* every artifact gets a ``<name>.sha256`` sidecar in ``sha256sum`` format, which
  is what the next stage verifies before it reads the file;
* an existing destination is never overwritten — artifacts are immutable and a
  rerun uses a new ``RUN_ID`` (core_structure section 6).
"""

from __future__ import annotations

import os
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from ..contracts import canonical_bytes, sha256_bytes, sha256_file
from ..errors import ContractError
from ..paths import guard_new_file

SIDECAR_SUFFIX = ".sha256"
#: Parquet options are pinned so that two runs on the same input produce the same
#: bytes (protocol 4.10).
PARQUET_COMPRESSION = "zstd"
PARQUET_VERSION = "2.6"


@dataclass(frozen=True)
class WriteResult:
    path: Path
    sha256: str
    sidecar: Path
    bytes_written: int

    def as_dict(self) -> dict[str, Any]:
        return {
            "path": str(self.path),
            "sha256": self.sha256,
            "sidecar": str(self.sidecar),
            "bytes": self.bytes_written,
        }


def sidecar_path(path: Path) -> Path:
    path = Path(path)
    return path.with_name(path.name + SIDECAR_SUFFIX)


def sidecar_text(path: Path, digest: str) -> str:
    """``sha256sum``-compatible sidecar body."""
    return f"{digest}  {Path(path).name}\n"


def read_sidecar(path: Path) -> str:
    """Read the digest recorded next to an artifact."""
    target = sidecar_path(path)
    try:
        body = target.read_text(encoding="utf-8")
    except FileNotFoundError as error:
        raise ContractError(
            "artifact has no sha256 sidecar",
            first_bad_key=str(target),
            expected="sidecar present",
            actual="MISSING",
        ) from error
    digest = body.strip().split(" ", 1)[0]
    if len(digest) != 64:
        raise ContractError(
            "sidecar does not contain a sha256 digest",
            first_bad_key=str(target),
            expected="64 hex characters",
            actual=body.strip(),
        )
    return digest


def verify_artifact(path: Path) -> str:
    """Re-hash an artifact and compare it with its sidecar."""
    expected = read_sidecar(path)
    actual = sha256_file(path)
    if actual != expected:
        raise ContractError(
            "artifact does not match its sidecar",
            first_bad_key=str(path),
            expected=expected,
            actual=actual,
        )
    return actual


def _atomic_write(path: Path, payload: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temporary = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(handle, "wb") as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise


def write_bytes(path: Path, payload: bytes, *, sidecar: bool = True) -> WriteResult:
    """Write bytes atomically and record their digest."""
    path = guard_new_file(Path(path))
    _atomic_write(path, payload)
    digest = sha256_bytes(payload)
    target = sidecar_path(path)
    if sidecar:
        _atomic_write(target, sidecar_text(path, digest).encode("utf-8"))
    return WriteResult(path=path, sha256=digest, sidecar=target, bytes_written=len(payload))


def write_json(path: Path, payload: Any, *, sidecar: bool = True) -> WriteResult:
    """Write a structured payload in its canonical form (protocol 12.1)."""
    return write_bytes(path, canonical_bytes(payload), sidecar=sidecar)


def write_text(path: Path, text: str, *, sidecar: bool = True) -> WriteResult:
    return write_bytes(path, text.encode("utf-8"), sidecar=sidecar)


_ARROW_FIXED: dict[str, Any] = {}
_TIMESTAMP = re.compile(r"^timestamp\[(?P<unit>[a-z]+)(?:,\s*(?P<tz>[^\]]+))?\]$")
_DECIMAL = re.compile(r"^decimal128\((?P<precision>\d+),\s*(?P<scale>\d+)\)$")


def _arrow_type(declared: str) -> Any:
    """Resolve one declared Arrow type string from ``schemas.py``.

    The schema layer names its on-disk types as strings so that it stays free of
    pyarrow (core_structure section 2); this is the one place that turns them
    into real types.
    """
    if not _ARROW_FIXED:
        _ARROW_FIXED.update(
            {
                "large_string": pa.large_string(),
                "string": pa.string(),
                "bool": pa.bool_(),
                "int64": pa.int64(),
                "float64": pa.float64(),
                "date32": pa.date32(),
            }
        )
    if declared in _ARROW_FIXED:
        return _ARROW_FIXED[declared]
    stamp = _TIMESTAMP.match(declared)
    if stamp is not None:
        return pa.timestamp(stamp.group("unit"), tz=stamp.group("tz"))
    decimal = _DECIMAL.match(declared)
    if decimal is not None:
        return pa.decimal128(int(decimal.group("precision")), int(decimal.group("scale")))
    raise ContractError(
        "declared Arrow type is not recognised",
        first_bad_key=declared,
        expected=sorted(_ARROW_FIXED) + ["timestamp[unit, tz]", "decimal128(p, s)"],
        actual=declared,
    )


def arrow_schema(schema: Any, frame: pd.DataFrame) -> Any:
    """Build the Parquet schema a frame must be written with."""
    dtypes = {str(column): str(frame[column].dtype) for column in frame.columns}
    return pa.schema(
        [
            pa.field(name, _arrow_type(declared))
            for name, declared in schema.arrow_fields(frame.columns, dtypes)
        ]
    )


def write_parquet(
    path: Path,
    frame: pd.DataFrame,
    *,
    schema: Any = None,
    sidecar: bool = True,
) -> WriteResult:
    """Write a frame to Parquet with pinned options, then hash the real bytes.

    ``schema`` is a :class:`~..schemas.FrameSchema`; when given, the frame is
    validated *and* the Parquet types are taken from the schema instead of being
    inferred from the values. Inference is not stable across runs for decimal
    columns — the precision follows the largest value present — so two artifacts
    of the same frame could disagree on their own type. Without a schema the
    frame is written by inference, which is safe for the fixed-width types of the
    audit frames but is not a substitute for declaring one.
    """
    if schema is not None:
        schema.validate(frame)
    path = guard_new_file(Path(path))
    path.parent.mkdir(parents=True, exist_ok=True)
    if schema is not None:
        table = pa.Table.from_pandas(
            frame, schema=arrow_schema(schema, frame), preserve_index=False
        )
    else:
        table = pa.Table.from_pandas(frame, preserve_index=False)
    handle, temporary = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    os.close(handle)
    try:
        pq.write_table(
            table,
            temporary,
            compression=PARQUET_COMPRESSION,
            version=PARQUET_VERSION,
            write_statistics=True,
        )
        os.replace(temporary, path)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise
    digest = sha256_file(path)
    target = sidecar_path(path)
    if sidecar:
        _atomic_write(target, sidecar_text(path, digest).encode("utf-8"))
    return WriteResult(
        path=path, sha256=digest, sidecar=target, bytes_written=path.stat().st_size
    )
