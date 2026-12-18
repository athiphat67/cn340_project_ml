from __future__ import annotations

import json

import pytest

from scripts.verify_batch_e_handoffs import verify


def test_pinned_batch_e_model_handoff_files_match_peer_manifests():
    counts = verify()
    assert counts["task2_morning_files"] >= 10
    assert counts["task2_afternoon_files"] >= 4
    assert counts["task3_v9_bundle_files"] == 1


def test_handoff_checksum_drift_is_rejected(tmp_path, monkeypatch):
    import scripts.verify_batch_e_handoffs as verifier

    root = tmp_path / "batch_e"
    candidates = root / "task2_cnn_morning/peer_src/task2/session_cnn/live_candidates"
    candidates.mkdir(parents=True)
    (candidates / "model.bin").write_bytes(b"changed")
    (candidates / "manifest.json").write_text(json.dumps({"file_sha256": {"model.bin": "0" * 64}}))
    monkeypatch.setattr(verifier, "BUNDLES", root)
    with pytest.raises(ValueError, match="checksum mismatch"):
        verifier.verify()
