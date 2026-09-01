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


def write_parquet(
    path: Path,
    frame: pd.DataFrame,
    *,
    schema: Any = None,
    sidecar: bool = True,
) -> WriteResult:
    """Write a frame to Parquet with pinned options, then hash the real bytes.

    ``schema`` is a :class:`~..schemas.FrameSchema`; when given, the frame is
    validated before anything reaches the disk.
    """
    if schema is not None:
        schema.validate(frame)
    path = guard_new_file(Path(path))
    path.parent.mkdir(parents=True, exist_ok=True)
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
