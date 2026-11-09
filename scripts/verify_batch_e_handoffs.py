#!/usr/bin/env python3
"""Verify pinned Batch E handoff manifests without loading model runtimes."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BUNDLES = ROOT / "src/live_fetcher/model_bundles/batch_e"


def _sha(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _display(path: Path) -> str:
    try:
        return str(path.relative_to(ROOT))
    except ValueError:
        return path.name


def _verify_map(base: Path, expected: dict[str, str]) -> int:
    if not isinstance(expected, dict) or not expected:
        raise ValueError(f"missing checksum map: {base}")
    checked = 0
    for relative, digest in expected.items():
        path = base / relative
        if not path.is_file():
            raise ValueError(f"handoff file missing: {_display(path)}")
        actual = _sha(path)
        if actual != digest:
            raise ValueError(f"handoff checksum mismatch: {_display(path)}")
        checked += 1
    return checked


def verify() -> dict[str, int]:
    task2_cnn_root = BUNDLES / "task2_cnn_morning/peer_src/task2/session_cnn/live_candidates"
    cnn_manifest = json.loads((task2_cnn_root / "manifest.json").read_text(encoding="utf-8"))
    cnn_files = _verify_map(task2_cnn_root, cnn_manifest.get("file_sha256"))

    task2_afternoon = BUNDLES / "task2_afternoon_v37_v40"
    afternoon_manifest = json.loads((task2_afternoon / "manifest.json").read_text(encoding="utf-8"))
    afternoon_files = _verify_map(task2_afternoon, afternoon_manifest.get("file_sha256"))

    task3_v9 = BUNDLES / "task3_v9"
    task3_manifest = json.loads((task3_v9 / "bundle/manifest.json").read_text(encoding="utf-8"))
    expected_bundle = task3_manifest.get("models_joblib_sha256")
    if not isinstance(expected_bundle, str) or _sha(task3_v9 / "bundle/models.joblib") != expected_bundle:
        raise ValueError("Task 3 v9 fitted bundle checksum mismatch")

    return {"task2_morning_files": cnn_files,
            "task2_afternoon_files": afternoon_files,
            "task3_v9_bundle_files": 1}


if __name__ == "__main__":
    counts = verify()
    print(json.dumps({"status": "verified", "files": counts}, sort_keys=True))
