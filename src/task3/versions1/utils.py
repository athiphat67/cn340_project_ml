"""Checksum, JSON, atomic-write and run-manifest helpers shared by Task 3 modules.

This module is the dependency leaf of the package: it must never import
``src.task3.versions1.p00_config`` so that every other module can import both without a
circular dependency.
"""

from __future__ import annotations

import hashlib
import json
import platform
import subprocess
from collections.abc import Iterable, Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any


MANIFEST_FILENAME = "run_manifest.json"
STATUS_VALUES = ("PASS", "PASS_WITH_WARNINGS", "FAIL")


def file_sha256(path: Path) -> str:
    """Return the SHA-256 hex digest of a file, matching the data pipeline."""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def checksum_map(paths: Iterable[Path]) -> dict[str, str]:
    """Map each path to its SHA-256 digest, keyed by the path as written."""
    return {str(path): file_sha256(path) for path in paths}


def json_bytes(value: Any) -> bytes:
    """Serialise a value to the indented UTF-8 JSON layout used across the repo."""
    return json.dumps(value, ensure_ascii=False, indent=2).encode("utf-8") + b"\n"


def load_json(path: Path) -> dict[str, Any]:
    """Read a JSON object from disk."""
    return json.loads(path.read_text(encoding="utf-8"))


def write_new(path: Path, payload: bytes) -> None:
    """Write a new artifact and refuse to overwrite an existing one.

    Artifacts are addressed by RUN_ID, so an overwrite always means two runs
    collided or a run was replayed onto old evidence. Both must fail loudly
    instead of silently rewriting history.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as output:
        output.write(payload)


def resolve_code_version(explicit: str | None = None, *, repo_root: Path | None = None) -> str:
    """Return the code version recorded in manifests.

    Falls back to ``git rev-parse HEAD`` with a ``+uncommitted`` suffix when the
    working tree is dirty, because a commit hash alone does not identify the code
    that actually ran. Returns ``"unknown"`` when git metadata is unavailable.
    """
    if explicit:
        return explicit
    cwd = repo_root or Path.cwd()
    try:
        head = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=cwd,
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
        dirty = subprocess.run(
            ["git", "status", "--porcelain"],
            cwd=cwd,
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"
    return f"{head}+uncommitted" if dirty else head


def build_run_manifest(
    *,
    run_id: str,
    phase: str,
    code_version: str,
    config_sha256: str,
    inputs: Mapping[str, str],
    outputs: Mapping[str, str],
    seed: int,
    status: str = "PASS",
    warnings: Sequence[str] | None = None,
    extra: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Build the reproducibility manifest every Task 3 phase must emit.

    Field set follows ``MODEL_DEVELOPMENT_GUIDE.md`` §C3. A run that collected
    warnings may not claim plain ``PASS``; the caller must downgrade the status
    so the manifest cannot overstate the result.
    """
    if status not in STATUS_VALUES:
        raise ValueError(f"status must be one of {STATUS_VALUES}: {status!r}")
    collected = list(warnings or [])
    if collected and status == "PASS":
        raise ValueError("A run with warnings must report PASS_WITH_WARNINGS or FAIL")
    manifest = {
        "run_id": run_id,
        "phase": phase,
        "code_version": code_version,
        "python_version": platform.python_version(),
        "config_sha256": config_sha256,
        "created_at": datetime.now(UTC).isoformat(),
        "inputs": dict(inputs),
        "outputs": dict(outputs),
        "seed": seed,
        "status": status,
        "warnings": collected,
    }
    if extra:
        overlap = sorted(set(extra) & set(manifest))
        if overlap:
            raise ValueError(f"extra may not override manifest fields: {overlap}")
        manifest.update(extra)
    return manifest


def write_run_manifest(directory: Path, manifest: Mapping[str, Any]) -> Path:
    """Write ``run_manifest.json`` into a run directory and return its path."""
    path = directory / MANIFEST_FILENAME
    write_new(path, json_bytes(dict(manifest)))
    return path
