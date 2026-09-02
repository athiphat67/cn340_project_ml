"""Rebuild ``split_registry.json`` from the pinned inputs (protocol 3.10).

Run from the repository root:

    .venv/bin/python -m src.task3.versions3.registries.build_split_registry

The existing split/fold registry must match its configured pin before this
one-shot command replaces it.  The printed digest is then pinned for both the
``split`` and ``fold`` pointers because protocol 03b section 6.12 makes them
two views of the same document.
"""

from __future__ import annotations

import argparse
import subprocess
from pathlib import Path
from typing import Sequence

from ..pipeline import paths as pipeline_paths
from ..pipeline.config import load_frozen_config
from ..pipeline.evaluate import folds
from ..pipeline.io import loaders, registries, writers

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
    feature_pin = config.registries["feature"]
    feature_registry = registries.load_feature_registry(
        feature_pin.resolve(root), expected_sha256=feature_pin.sha256
    )
    trading_dates_by_symbol = {
        symbol: loaders.trading_dates(config, symbol, root=root, verify=False)
        for symbol in sorted(config.symbols)
    }
    eligible_dates = folds.eligible_dates_from_registry(
        document, trading_dates_by_symbol
    )
    document = folds.attach_fold_section(
        document,
        eligible_dates,
        target_derived_lookbacks=folds.target_derived_lookbacks(feature_registry),
    )
    registries.validate_split_document(document)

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
    print(
        f"  folds={len(document['folds'])} fit_blocks={len(document['fit_blocks'])} "
        f"oof={sum(int(entry['n_predict']) for entry in document['fit_blocks'])}"
    )
    return 0


if __name__ == "__main__":  # pragma: no cover - CLI
    raise SystemExit(main())
