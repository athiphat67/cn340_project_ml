"""Rebuild ``split_registry.json`` from the pinned inputs (protocol 3.10).

Run from the repository root:

    .venv/bin/python -m src.task3.versions3.registries.build_split_registry

The split pin in ``configs/frozen_task3_v3.yaml`` must read ``DEFINED_NOT_BUILT``
while this runs — the config cannot verify the digest of the file the run is
about to replace — and is set to the printed digest afterwards.
"""

from __future__ import annotations

import argparse
import subprocess
from pathlib import Path
from typing import Sequence

from ..pipeline import paths as pipeline_paths
from ..pipeline.config import load_frozen_config
from ..pipeline.io import registries, writers

CONFIG_SUBPATH = Path("src/task3/versions3/configs/frozen_task3_v3.yaml")
REGISTRY_SUBPATH = Path("src/task3/versions3/registries/split_registry.json")


def _code_version(root: Path) -> str:
    try:
        head = subprocess.run(
            ["git", "-C", str(root), "rev-parse", "--short", "HEAD"],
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


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--created-at", default=None, help="ISO8601 Z, for a reproducible rebuild")
    args = parser.parse_args(argv)

    root = pipeline_paths.repo_root()
    config = load_frozen_config(root / CONFIG_SUBPATH)
    schedule_pin = config.registries["session_schedule"]
    schedule, schedule_digest = registries.load_session_schedule(
        schedule_pin.resolve(root), expected_sha256=schedule_pin.sha256
    )

    document = registries.build_split_registry(
        config,
        schedule=schedule,
        root=root,
        created_at=args.created_at,
        code_version=_code_version(root),
        schedule_sha256=schedule_digest,
    )

    target = root / REGISTRY_SUBPATH
    if target.exists():
        target.unlink()
        writers.sidecar_path(target).unlink(missing_ok=True)
    result = writers.write_json(target, document)
    print(f"{result.path}  sha256={result.sha256}")
    for symbol, per_split in sorted(document["counts"].items()):
        for split_id, entry in per_split.items():
            if entry["n_trading_days"]:
                print(
                    f"  {symbol:6s} {split_id:16s} n={entry['n']:5d} "
                    f"label_covered={entry['n_label_covered']:5d} "
                    f"exclusions={ {k: v for k, v in entry['exclusions'].items() if v} }"
                )
    return 0


if __name__ == "__main__":  # pragma: no cover - CLI
    raise SystemExit(main())
