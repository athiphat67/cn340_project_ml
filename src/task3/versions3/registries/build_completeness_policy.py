"""Rebuild ``completeness_policy.json`` from the pinned bars (protocol 4.4, 4.5).

Run from the repository root:

    .venv/bin/python -m src.task3.versions3.registries.build_completeness_policy

The ``completeness`` pin in ``configs/frozen_task3_v3.yaml`` must read
``DEFINED_NOT_BUILT`` while this runs — the config cannot verify the digest of
the file the run is about to replace — and is set to the printed digest
afterwards.
"""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Sequence

from ..pipeline import paths as pipeline_paths
from ..pipeline.config import load_frozen_config
from ..pipeline.io import registries, writers
from .build_split_registry import _code_version

CONFIG_SUBPATH = Path("src/task3/versions3/configs/frozen_task3_v3.yaml")
REGISTRY_SUBPATH = Path("src/task3/versions3/registries/completeness_policy.json")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--created-at", default=None, help="ISO8601 Z, for a reproducible rebuild")
    args = parser.parse_args(argv)

    root = pipeline_paths.repo_root()
    config = load_frozen_config(root / CONFIG_SUBPATH)
    schedule_pin = config.registries["session_schedule"]
    schedule, _ = registries.load_session_schedule(
        schedule_pin.resolve(root), expected_sha256=schedule_pin.sha256
    )

    document = registries.build_completeness_policy(
        config,
        schedule=schedule,
        root=root,
        created_at=args.created_at,
        code_version=_code_version(root),
    )

    target = root / REGISTRY_SUBPATH
    if target.exists():
        target.unlink()
        writers.sidecar_path(target).unlink(missing_ok=True)
    result = writers.write_json(target, document)
    print(f"{result.path}  sha256={result.sha256}")
    for regime, entry in sorted(document["regimes"].items()):
        print(
            f"  regime {regime}: expected={entry['modal_expected_bars']:3d} "
            f"grid={len(entry['expected_bar_ends']):3d} days={entry['n_days']:5d}"
        )
    return 0


if __name__ == "__main__":  # pragma: no cover - CLI
    raise SystemExit(main())
