"""Run and checksum-freeze Task 3 V2 Foundation phases F0 through F8."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, Callable

from .v2_00_config import repository_paths, utc_run_id
from .v2_01_contract import run_f0, run_f1
from .v2_02_split import run_f2, run_f3, run_f4, run_f5
from .v2_03_eda import run_f6, run_f7
from .v2_04_baselines import run_f8
from .v2_utils import (
    atomic_write_json,
    code_version,
    create_exclusive_run_dir,
    created_at_utc,
    sha256_file,
)


PHASES: tuple[tuple[str, str, Callable[..., dict[str, Any]], set[str]], ...] = (
    ("F0", "f0_prerequisites", run_f0, {"PASS"}),
    ("F1", "f1_contract", run_f1, {"PASS"}),
    ("F2", "f2_microstructure", run_f2, {"PASS"}),
    ("F3", "f3_acceptance", run_f3, {"PASS_WITH_WARNINGS"}),
    ("F4", "f4_pit", run_f4, {"PASS"}),
    ("F5", "f5_split_seal", run_f5, {"PASS"}),
    ("F6", "f6_eda", run_f6, {"PASS"}),
    ("F7", "f7_labels", run_f7, {"PASS"}),
    ("F8", "f8_baselines", run_f8, {"PASS"}),
)


def _json_access_flags(path: Path) -> tuple[bool, bool]:
    if path.suffix != ".json":
        return False, False
    payload = json.loads(path.read_text(encoding="utf-8"))

    def any_true(value: Any, key_name: str) -> bool:
        if isinstance(value, dict):
            return any(
                (key == key_name and child is True) or any_true(child, key_name)
                for key, child in value.items()
            )
        if isinstance(value, list):
            return any(any_true(child, key_name) for child in value)
        return False

    return (
        any_true(payload, "validation_values_accessed"),
        any_true(payload, "test_values_accessed")
        or any_true(payload, "test_values_used")
        or any_true(payload, "test_values_read"),
    )


def run_foundation(
    repo_root: Path,
    artifact_base: Path | None = None,
    run_id: str | None = None,
) -> dict[str, Any]:
    """Run F0--F8 in order and create a checksum manifest only when every gate passes."""
    repo_root = Path(repo_root).resolve()
    run_id = run_id or utc_run_id()
    artifact_base = (
        Path(artifact_base)
        if artifact_base is not None
        else repo_root / "data" / "processed" / "task3_30m"
    )
    phase_manifest: dict[str, Any] = {}
    artifact_checksums: dict[str, str] = {}
    validation_values_accessed = False
    test_values_accessed = False

    for phase, directory, runner, accepted_statuses in PHASES:
        result = runner(repo_root, artifact_base / directory, run_id)
        status = str(result["overall_status"])
        artifact_paths = [Path(item).resolve() for item in result["artifacts"]]
        if status not in accepted_statuses:
            raise RuntimeError(
                f"Foundation stopped at {phase}: status={status}; no freeze manifest written."
            )
        for path in artifact_paths:
            if not path.is_file():
                raise RuntimeError(f"Foundation artifact is missing: {path}")
            artifact_checksums[str(path)] = sha256_file(path)
            validation_flag, test_flag = _json_access_flags(path)
            validation_values_accessed |= validation_flag
            test_values_accessed |= test_flag
        phase_manifest[phase] = {
            "status": status,
            "run_dir": str(Path(result["run_dir"]).resolve()),
            "artifacts": [str(path) for path in artifact_paths],
        }

    metric_freeze_path = next(
        Path(path) for path in phase_manifest["F8"]["artifacts"] if Path(path).name == "metric_freeze.json"
    )
    metric_freeze_status = json.loads(metric_freeze_path.read_text(encoding="utf-8"))["status"]
    if metric_freeze_status != "FROZEN":
        raise RuntimeError("F8 metric freeze is not FROZEN; Foundation cannot be frozen.")
    if validation_values_accessed or test_values_accessed:
        raise RuntimeError("Foundation artifact reports validation/test value access; freeze rejected.")

    freeze_dir = create_exclusive_run_dir(artifact_base / "foundation_freeze", run_id)
    code_paths = sorted((repo_root / "src" / "task3" / "versions2").glob("v2_*.py"))
    code_sha256 = {str(path.resolve()): sha256_file(path) for path in code_paths}
    config_path = repository_paths(repo_root).config_path
    manifest = {
        "status": "FROZEN",
        "experiment_version": "task3-30m-v2",
        "run_id": run_id,
        "created_at": created_at_utc(),
        "code_version": code_version(repo_root),
        "config_path": str(config_path),
        "config_sha256": sha256_file(config_path),
        "phases": phase_manifest,
        "artifact_sha256": artifact_checksums,
        "all_artifacts_sha256_pinned": bool(artifact_checksums)
        and all(len(value) == 64 for value in artifact_checksums.values()),
        "code_sha256": code_sha256,
        "metric_freeze_status": metric_freeze_status,
        "validation_values_accessed": False,
        "test_values_accessed": False,
        "next_allowed_phase": "D1",
        "freeze_scope": "Foundation F0-F8 only; no model iteration, external validation, or test evaluation has started.",
    }
    manifest_path = freeze_dir / "foundation_freeze.json"
    atomic_write_json(manifest_path, manifest)
    return {
        "overall_status": "FROZEN",
        "run_dir": str(freeze_dir),
        "manifest": str(manifest_path),
        "artifacts": [str(manifest_path)],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo-root", type=Path, default=Path.cwd())
    parser.add_argument("--run-id")
    args = parser.parse_args()
    print(json.dumps(run_foundation(args.repo_root, run_id=args.run_id), indent=2))


if __name__ == "__main__":
    main()
