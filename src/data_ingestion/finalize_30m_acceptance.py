"""Bind the 30-minute gate reports into one sealed acceptance bundle.

The release directory is left byte-identical on purpose. Acceptance evidence
lives beside it and pins the checksums of the bytes it graded, so a later edit to
the release invalidates the acceptance instead of silently inheriting it.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any


GATE_FILES = ("calendar_and_grid_gate.json", "point_in_time_acceptance_report.json")


def sha256_of(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def seal(release_dir: Path, acceptance_dir: Path) -> dict[str, Any]:
    reports = {
        name: json.loads((acceptance_dir / name).read_text(encoding="utf-8"))
        for name in GATE_FILES
    }
    release_manifest = json.loads((release_dir / "manifest.json").read_text(encoding="utf-8"))
    statuses = {name: report["status"] for name, report in reports.items()}
    blocked = [name for name, status in statuses.items() if status == "FAIL"]

    manifest = {
        "status": "FAIL" if blocked else "ACCEPTED_WITH_WARNINGS",
        "bundle": acceptance_dir.name,
        "created_at": datetime.now(UTC).isoformat(),
        "graded_dataset": release_manifest["dataset_version"],
        "graded_dataset_checksums": {
            path.name: sha256_of(path)
            for path in sorted(release_dir.iterdir())
            if path.name != "checksums.json"
        },
        "gate_status": statuses,
        "gates_closed": [
            "SET holiday gate: every 30m trade date is recognised by the SETSMART-authoritative "
            "daily calendar.",
            "Bar-label gate: labels, bar_end, session and trading-window flags match the "
            "normaliser's declared rule.",
            "Point-in-time gate: a 16:00 Asia/Bangkok cutoff replay admits no bar that closes "
            "after the cutoff and no bar that forms the target.",
        ],
        "gates_still_deferred": [
            "Independent 30m source verification. Agreement with the daily master is not "
            "independent evidence, so the source gate stays open.",
            "iTick volume scope against SET. volume and turnover_value remain unapproved as "
            "features.",
        ],
        "authorizes": "Feature research on the 30m release under the recorded cutoff rule.",
        "does_not_authorize": "Any claim of independent 30m accuracy, any use of volume-derived "
                              "features, and any production deployment.",
    }
    (acceptance_dir / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    checksums = {
        path.name: sha256_of(path)
        for path in sorted(acceptance_dir.iterdir())
        if path.name != "checksums.json"
    }
    (acceptance_dir / "checksums.json").write_text(
        json.dumps(checksums, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--release-dir", type=Path,
                        default=Path("data/final_data/master-prices-30m-v1-1"))
    parser.add_argument("--acceptance-dir", type=Path,
                        default=Path("data/final_data/master-prices-30m-v1-1-acceptance"))
    args = parser.parse_args()
    manifest = seal(args.release_dir, args.acceptance_dir)
    print(json.dumps(manifest, ensure_ascii=False, indent=2))
    return 0 if manifest["status"] != "FAIL" else 1


if __name__ == "__main__":
    raise SystemExit(main())
