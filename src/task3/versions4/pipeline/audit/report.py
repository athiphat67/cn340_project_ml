"""Audit run directory and outputs (IMPLEMENTATION.md §7).

A run directory is created exclusively and never resumed or overwritten. The
audit writes ledgers and a report; it never writes a cleaned dataset, and every
threshold in the report is a proposal for the owner, not an applied rule.
"""

from __future__ import annotations

import json
import platform
import secrets
import subprocess
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

import pyarrow as pa
import pyarrow.parquet as pq

Status = Literal["PASS", "FAIL", "BLOCKED", "NOT_RUN"]
Severity = Literal["BLOCKER", "QUARANTINE", "REPORT"]


@dataclass(frozen=True)
class CheckResult:
    check_id: str
    scope: dict[str, Any]
    status: Status
    severity: Severity
    checked_count: int | None
    affected_count: int | None
    blocked_by: tuple[str, ...]
    reason: str | None
    evidence_refs: tuple[str, ...]


def new_run_dir(output_root: Path) -> Path:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    run_dir = Path(output_root) / f"{stamp}-{secrets.token_hex(3)}"
    run_dir.mkdir(parents=True, exist_ok=False)
    return run_dir


def _git(*args: str) -> str | None:
    try:
        return subprocess.run(["git", *args], capture_output=True, text=True,
                              check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return None


def code_state() -> dict[str, Any]:
    return {"commit": _git("rev-parse", "HEAD"),
            "dirty": bool(_git("status", "--porcelain")),
            "python": platform.python_version(), "pyarrow": pa.__version__}


def write_run(run_dir: Path, manifest: dict[str, Any], results: list[CheckResult],
              ledgers: dict[str, list[dict[str, Any]]], report_md: str) -> None:
    (run_dir / "manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True, default=str), encoding="utf-8")
    (run_dir / "check_results.json").write_text(
        json.dumps([asdict(result) for result in results], indent=2, sort_keys=True, default=str),
        encoding="utf-8")
    for name, rows in ledgers.items():
        if not rows:
            continue
        pq.write_table(pa.Table.from_pylist(rows), run_dir / f"{name}.parquet")
    (run_dir / "report.md").write_text(report_md, encoding="utf-8")
