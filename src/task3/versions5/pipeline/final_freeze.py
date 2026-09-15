"""Generate the reviewable Task 3 v5.2 final-system manifest without sealed access."""

from __future__ import annotations

import argparse
import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml

from .peer_snapshot import sha256, write_json
from .phase7_v52 import current_environment, is_sealed_path


def git_state() -> tuple[str, bool]:
    head = subprocess.run(["git", "rev-parse", "HEAD"], check=True, text=True,
                          capture_output=True).stdout.strip()
    dirty = subprocess.run(["git", "status", "--porcelain"], check=True, text=True,
                           capture_output=True).stdout
    return head, dirty == ""


def frozen_paths(config_path: Path, config: dict[str, Any]) -> list[Path]:
    return [
        config_path,
        Path(config["plan"]),
        Path("src/task3/versions5/03_PROTOCOL.md"),
        Path(config["base_config"]),
        Path(config["model_bundle"]),
        Path(config["calibration"]),
        Path(config["snapshot"]["manifest"]),
        Path("src/task3/versions5/registries/target_manifest_v52.json"),
        Path("src/task3/versions5/registries/feature_registry_v52.json"),
        Path("src/task3/versions5/registries/accepted_information_set_v52.json"),
        Path("src/task3/versions5/registries/scoring_manifest_v52.json"),
        Path("src/task3/versions5/pipeline/phase7_v52.py"),
        Path("src/task3/versions5/pipeline/final_freeze.py"),
        Path("src/task3/versions5/pipeline/features_v52.py"),
        Path("src/task3/versions5/pipeline/features_m3.py"),
        Path("src/task3/versions5/pipeline/dayfacts.py"),
        Path("src/task3/versions5/pipeline/models.py"),
        Path("src/task3/versions5/pipeline/models_m4.py"),
        Path("src/task3/versions5/pipeline/evaluation.py"),
        Path("src/task3/versions5/pipeline/peer_snapshot.py"),
        Path(config["output"]["report_template"]),
        Path("src/task3/versions5/registries/final_test_authorization_v52.json.example"),
        Path("src/task3/versions5/17_M6_ROBUSTNESS_REPORT.md"),
    ]


def build_manifest(config_path: Path, implementation_commit: str) -> dict[str, Any]:
    config = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    head, clean = git_state()
    if not clean:
        raise RuntimeError("manifest generation requires a clean worktree")
    resolved = subprocess.run(["git", "rev-parse", implementation_commit], check=True, text=True,
                              capture_output=True).stdout.strip()
    if resolved != head:
        raise ValueError("implementation commit must equal clean HEAD during manifest generation")
    paths = frozen_paths(config_path, config)
    if any(is_sealed_path(path) for path in paths):
        raise AssertionError("manifest generator must not hash sealed files")
    if sha256(Path(config["model_bundle"])) != config["model_bundle_sha256"]:
        raise ValueError("model bundle differs from approved M5 calibration")
    if sha256(Path(config["calibration"])) != config["calibration_sha256"]:
        raise ValueError("calibration record differs from approved M5 calibration")
    source_hashes = {
        name: {"path": item["path"], "sha256": item["sha256"]}
        for name, item in config["snapshot"]["sealed"].items()
    }
    return {
        "manifest_id": "task3-v52-final-system",
        "status": "AWAITING_OWNER_FREEZE",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "implementation_commit": implementation_commit,
        "implementation_worktree_was_clean": clean,
        "config": {"path": str(config_path), "sha256": sha256(config_path)},
        "environment": current_environment(),
        "candidate": config["candidate"],
        "periods": config["periods"],
        "prediction": config["prediction"],
        "metrics": config["metrics"],
        "slices": config["slices"],
        "source_hashes": source_hashes,
        "frozen_files": [{"path": str(path), "sha256": sha256(path)} for path in paths],
        "exact_final_command": (
            ".venv/bin/python -m src.task3.versions5.pipeline.phase7_v52 "
            "--mode final "
            "--manifest src/task3/versions5/registries/final_system_manifest_v52.json "
            "--authorization src/task3/versions5/registries/final_test_authorization_v52.json "
            f"--output-dir artifacts/task3/v5_2/{config['output']['final_run_id']}"
        ),
        "authorization": {
            "required_status": "AUTHORIZED", "single_use": True,
            "scope": "ONE_M7_FINAL_TEST_OPENING", "owner_action_required": True,
        },
        "final_test_status": "LOCKED_NOT_READ",
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--implementation-commit", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        raise FileExistsError(args.output)
    manifest = build_manifest(args.config, args.implementation_commit)
    write_json(args.output, manifest)
    print(json.dumps({"status": manifest["status"], "output": str(args.output),
                      "frozen_files": len(manifest["frozen_files"]),
                      "final_test_status": manifest["final_test_status"]}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
