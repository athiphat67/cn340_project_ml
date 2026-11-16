"""Task 3 v8 M4 tests: the scorer opens only after 2026-11-20 16:40 Bangkok on the M5 config, smoke runs only on the dev
config, and a changed registry file is refused (PROTOCOL §8, docs/08_PREREGISTRATION.md)."""

from __future__ import annotations

import json
from datetime import date, datetime

import pytest

from src.task3.versions8.pipeline import final, load, score_test


def test_real_run_refuses_before_the_test_opens_and_on_the_dev_config(monkeypatch):
    before = datetime(2026, 11, 20, 16, 39, tzinfo=score_test.OPENS.tzinfo)
    with pytest.raises(RuntimeError, match="opens"):
        score_test.check_gate(False, before)
    with pytest.raises(RuntimeError, match="blocks the test window"):      # dev config, after the open
        score_test.check_gate(False, score_test.OPENS)
    monkeypatch.setattr(load, "blocked_from", lambda: date(2026, 11, 21))
    score_test.check_gate(False, score_test.OPENS)


def test_smoke_refuses_any_config_but_dev(monkeypatch):
    score_test.check_gate(True)
    monkeypatch.setattr(load, "blocked_from", lambda: date(2026, 11, 21))
    with pytest.raises(RuntimeError, match="dev config"):
        score_test.check_gate(True)


def test_changed_registry_file_is_refused(tmp_path):
    (tmp_path / "w.pt").write_bytes(b"frozen")
    (tmp_path / "final_manifest.json").write_text(json.dumps({"sha256": {"w.pt": final.sha256(tmp_path / "w.pt")}}))
    score_test.check_registry(tmp_path)
    (tmp_path / "w.pt").write_bytes(b"changed")
    with pytest.raises(RuntimeError, match="differs"):
        score_test.check_registry(tmp_path)
