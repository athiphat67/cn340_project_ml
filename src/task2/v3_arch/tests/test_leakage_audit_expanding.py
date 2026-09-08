"""Behavioral leakage-gate tests over raw 10-minute bars."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from v3_arch import comparison, features, session
from v3_arch.leakage_audit import audit_raw_symbol
from v3_arch import run_leakage_audit
from v3_arch.tests.conftest import make_10m_fixture


def test_post_cutoff_mutation_cannot_change_features():
    dates = [str(d.date()) for d in pd.bdate_range("2024-01-02", periods=45)]
    raw = make_10m_fixture("KBANK", dates=dates, seed=17)
    report = audit_raw_symbol(raw, "KBANK")
    assert report["pass"] is True
    assert report["post_cutoff_feature_invariant"] is True
    assert report["pre_cutoff_feature_sensitive"] is True
    assert report["target_occurs_after_features"] is True
    assert report["target_alignment"] is True


def test_audit_rejects_wrong_symbol_request():
    raw = make_10m_fixture("KBANK", dates=["2024-01-02", "2024-01-03"])
    report = audit_raw_symbol(raw, "ADVANC")
    assert report["pass"] is False
    assert report["violations"]


def test_audit_rejects_label_bar_injected_into_feature_sources(monkeypatch):
    dates = [str(d.date()) for d in pd.bdate_range("2024-01-02", periods=45)]
    raw = make_10m_fixture("KBANK", dates=dates, seed=23)
    monkeypatch.setattr(
        features, "FEATURE_BAR_TIMES", features.FEATURE_BAR_TIMES + (session.CUTOFF_TIME,)
    )
    report = audit_raw_symbol(raw, "KBANK")
    assert report["pass"] is False
    assert any("16:00" in message or "timestamps" in message for message in report["violations"])


def test_structural_failure_stops_candidate_before_model_creation(monkeypatch):
    reached_model = False

    def fail_audit(config_path, symbol):
        raise RuntimeError("injected structural failure")

    def record_model(*args, **kwargs):
        nonlocal reached_model
        reached_model = True

    monkeypatch.setattr(run_leakage_audit, "run", fail_audit)
    monkeypatch.setattr(comparison, "adapter_for", record_model)
    config = str((Path(__file__).parents[1] / "config_task2_comparison.yaml").resolve())
    with pytest.raises(RuntimeError, match="structural failure"):
        comparison.run_candidate(config, "KBANK", "mlp", n_trials=1, run_controls=False)
    assert reached_model is False
