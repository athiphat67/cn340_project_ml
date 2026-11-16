"""Select the DEV_CHAMPION (protocol 9.1) and write the freeze record (11.4).

Run from the repository root:

    .venv/bin/python -m src.task3.versions3.records.build_freeze_record \
        --actor <NAME> --approval "<OWNER APPROVAL>"

``--dry-run`` prints the selection and writes nothing, which is the only safe
way to inspect the decision first: the real run creates
``records/freeze_record.yaml``, and that file existing is what opens
``confirm-predict`` and closes the door on changing the champion (protocol
1.7/3.9). The record is never overwritten -- a second run fails.

Protocol 12.2 fixes the stage list, so selection is a one-shot governed
builder like the registry builders next door, not a new pipeline stage.
"""

from __future__ import annotations

import argparse
import json
import subprocess
from pathlib import Path
from typing import Sequence

from ..pipeline import paths as pipeline_paths
from ..pipeline.config import load_frozen_config
from ..pipeline.errors import Task3Error, exit_code_for
from ..pipeline.govern import freeze
from ..pipeline.io import writers

CONFIG_SUBPATH = Path("src/task3/versions3/configs/frozen_task3_v3.yaml")
RECORD_SUBPATH = Path("src/task3/versions3/records/freeze_record.yaml")
LEDGER_SUBPATH = Path("src/task3/versions3/records/validation_ledger.jsonl")
INCIDENT_SUBPATH = Path("src/task3/versions3/records/incident_ledger.jsonl")
LOCK_SUBPATH = Path("requirements-lock-task3-v3.txt")


def _code_commit(root: Path) -> str:
    """The commit the champion is pinned to; a dirty tree is disclosed as such."""
    try:
        head = subprocess.run(
            ["git", "-C", str(root), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
        dirty = subprocess.run(
            ["git", "-C", str(root), "status", "--porcelain"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "UNPINNED"
    return f"{head}-uncommitted" if dirty else head


def _print_selection(record: dict) -> None:
    for symbol, log in sorted(record["selection_log"].items()):
        champion = record["champions"][symbol]
        print(f"\n=== {symbol} — {log['outcome']} ===")
        print(f"  candidates={log['n_candidates']}  eligible={log['n_eligible']}")
        spec = dict(champion.get("specification") or {})
        if spec:
            evidence = champion["development_evidence"]
            print(
                f"  champion  {spec['config_id']}/{spec['model_variant']} "
                f"{spec['algorithm']} on {spec['feature_set']} "
                f"({spec['n_features']} features)"
            )
            print(
                f"  RMSE_raw={evidence['rmse_raw']:.7f}  "
                f"R2_OS={evidence['r2_os'] * 100:.3f}%  run={evidence['run_id']}"
            )
            selection = champion["selection"]
            runner_up = selection.get("runner_up")
            if runner_up:
                print(
                    f"  runner-up {runner_up['config_id']}/{runner_up['model_variant']} "
                    f"RMSE_raw={runner_up['rmse_raw']:.7f}  "
                    f"margin={selection['margin_over_runner_up']:.7f} baht  "
                    f"tie_break_used={selection['tie_break_used']}"
                )
        else:
            print(f"  fallback  {champion['config_id']} {champion['algorithm']}")
        print("  ranking (lowest RMSE_raw first):")
        for row in log["ranking"]:
            print(
                f"    {row['config_id']}/{row['model_variant']:1s} "
                f"{row['status']:14s} RMSE={row['rmse_raw']:.7f} "
                f"R2_OS={row['r2_os'] * 100:8.3f}%"
            )


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--actor", required=True, help="who ran the selection")
    parser.add_argument("--approval", required=True, help="owner approval text for the record")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="print the selection and write nothing",
    )
    parser.add_argument("--created-at", default=None, help="ISO8601 Z, for a reproducible build")
    args = parser.parse_args(argv)

    root = pipeline_paths.repo_root()
    config_path = root / CONFIG_SUBPATH
    config = load_frozen_config(config_path)
    config.verify_pins(root, require_pinned=True)

    try:
        record = freeze.build_record(
            root=root,
            artifacts_root=root / pipeline_paths.ARTIFACT_SUBPATH,
            ledger_path=root / LEDGER_SUBPATH,
            incident_path=root / INCIDENT_SUBPATH,
            config_sha256=config.config_sha256,
            environment_lock={
                "path": str(LOCK_SUBPATH),
                "sha256": writers.verify_artifact(root / LOCK_SUBPATH),
            },
            code_commit=_code_commit(root),
            actor=args.actor,
            approval=args.approval,
            created_at=args.created_at,
        )
    except Task3Error as error:
        print(json.dumps(error.to_record(), indent=2, sort_keys=True))
        return exit_code_for(error)

    _print_selection(record)

    target = root / RECORD_SUBPATH
    if args.dry_run:
        print(f"\ndry run — {target} not written")
        return 0
    try:
        result = freeze.write_record(target, record)
    except Task3Error as error:
        print(json.dumps(error.to_record(), indent=2, sort_keys=True))
        return exit_code_for(error)
    print(f"\n{result.path}  sha256={result.sha256}")
    print("confirm-predict is now unlocked; the champion is frozen (protocol 1.7/3.9)")
    return 0


if __name__ == "__main__":  # pragma: no cover - CLI
    raise SystemExit(main())
