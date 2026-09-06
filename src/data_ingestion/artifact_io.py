"""Shared immutable artifact-writing helpers for data ingestion."""

from __future__ import annotations

from pathlib import Path


USER_AGENT = "Mozilla/5.0 (compatible; CN340CourseProject/1.0)"


def write_new(path: Path, payload: bytes) -> None:
    """Write a new artifact and refuse to overwrite an existing one."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as output:
        output.write(payload)
