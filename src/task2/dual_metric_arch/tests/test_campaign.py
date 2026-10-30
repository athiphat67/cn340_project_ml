"""Behavior at the public campaign boundary, including frozen decisions."""
from __future__ import annotations

import copy
import json

import joblib
import numpy as np
import pytest

from noon_arch.run_campaign import run_campaign
from noon_arch.tests.test_data import minute_source
from dual_metric_arch.config import default_config, smoke_config
from dual_metric_arch.predict import predict_bundle


def bounded_config():
    cfg = smoke_config(default_config(), device="cpu")
    cfg.update(symbols=["KBANK"], timeframes=[30])
    cfg["split_boundaries"] = {"KBANK": {"train_end": "2024-08-30", "valid_end": "2024-11-15"}}
    cfg["bootstrap"].update(iterations=20, block_lengths=[5])
    return cfg


def test_public_profile_all_variants_blends_restore_and_keep_daily_identities(tmp_path):
    cfg = bounded_config()
    result = run_campaign(cfg, tmp_path / "run", sources={"KBANK": minute_source(190)})
    assert result["status"] == "smoke_complete"
    assert not result["full_campaign_complete"] and not result["test_scored"]
    assert len(result["records"]) == 10  # five CNN variants and five selected blends
    assert len({r["identity_hash"] for r in result["records"]}) == 1
    for r in result["records"]:
        assert r["restoration_verified"]
        f = r["folds"][0]
        assert f["partitions"]["fit_last_outcome"] < f["partitions"]["decision_first_prediction"]
        assert f["partitions"]["decision_last_outcome"] < f["prediction_dates"][0]
        assert set(f["baselines"]) >= {"majority", "morning_persistence", "matching_logreg"}
        assert all(len(b["decisions"]) == len(f["truth"]) for b in f["baselines"].values())
        assert "default_threshold_metrics" in f and "uncertainty" in r
        assert "balanced_accuracy_margin" in r and "accuracy_margin" in r
    assert (tmp_path / "run" / "SUMMARY.md").exists()
    assert json.loads((tmp_path / "run" / "status.json").read_text())["completed"]
    with pytest.raises(FileExistsError):
        run_campaign(cfg, tmp_path / "run", sources={"KBANK": minute_source(190)})


def test_held_out_labels_cannot_select_model_threshold_or_blend():
    from noon_arch.data import prepare_source, prepare_data
    from dual_metric_arch.training import fit_fold, fit_blend
    cfg = bounded_config()
    data = prepare_data(prepare_source(minute_source(190), cfg), "KBANK", cfg, 30)
    fold = data.folds[0]
    changed = copy.deepcopy(data)
    changed.identity.loc[fold.valid, "target"] = 1 - changed.identity.target.iloc[fold.valid]
    original = fit_fold(data, fold, "proposed", cfg)
    altered = fit_fold(changed, fold, "proposed", cfg)
    np.testing.assert_allclose(original["scores"], altered["scores"], atol=0, rtol=0)
    assert original["bundle"]["threshold"] == altered["bundle"]["threshold"]
    a = fit_blend(data, fold, original, cfg)
    b = fit_blend(changed, fold, altered, cfg)
    assert a["bundle"]["weight"] == b["bundle"]["weight"]
    assert a["bundle"]["threshold"] == b["bundle"]["threshold"]
    np.testing.assert_array_equal(a["scores"], b["scores"])


def test_decision_labels_change_decision_only_not_frozen_fitted_state():
    from noon_arch.data import prepare_source, prepare_data
    from dual_metric_arch.training import fit_fold
    from dual_metric_arch.decision import partition
    cfg = bounded_config()
    data = prepare_data(prepare_source(minute_source(190), cfg), "KBANK", cfg, 30)
    fold = data.folds[0]
    indices = partition(data, fold.train, cfg)
    changed = copy.deepcopy(data)
    changed.identity.loc[indices.decision, "target"] = 1 - changed.identity.target.iloc[indices.decision]
    a = fit_fold(data, fold, "proposed", cfg)
    b = fit_fold(changed, fold, "proposed", cfg)
    for state_a, state_b in zip(a["bundle"]["states"], b["bundle"]["states"]):
        for key in state_a:
            np.testing.assert_array_equal(state_a[key].numpy(), state_b[key].numpy())
    assert a["bundle"]["parameters"] == b["bundle"]["parameters"]


def test_full_profile_rejects_reduced_budget_before_writing(tmp_path):
    cfg = default_config()
    cfg["paper"]["comparison"]["n_trials"] = 1
    with pytest.raises(ValueError, match="budget"):
        run_campaign(cfg, tmp_path / "invalid")
    assert not (tmp_path / "invalid").exists()


def test_duplicate_symbols_rejected_before_any_output(tmp_path):
    cfg = default_config()
    cfg["symbols"] = ["KBANK", "ADVANC", "KBANK"]
    with pytest.raises(ValueError, match="unique"):
        run_campaign(cfg, tmp_path / "duplicates")
    assert not (tmp_path / "duplicates").exists()


def test_technical_failure_cannot_start_finer_duration_or_claim_completion(tmp_path, monkeypatch):
    from dual_metric_arch import run_campaign as runner
    cfg = bounded_config()
    cfg.update(timeframes=[30, 15], stages=["original"], variants=["proposed"])
    def fail(*args, **kwargs):
        raise RuntimeError("deliberate bounded failure")
    monkeypatch.setattr(runner, "compare", fail)
    with pytest.raises(RuntimeError, match="deliberate"):
        run_campaign(cfg, tmp_path / "failure", sources={"KBANK": minute_source(190)})
    status = json.loads((tmp_path / "failure/status.json").read_text())
    assert status["status"] == "failed" and not status["full_campaign_complete"]
    assert not status["completed"] and not (tmp_path / "failure/original/15m").exists()


def test_restore_includes_selected_blend_weight_and_threshold(tmp_path):
    from noon_arch.data import prepare_source, prepare_data
    from dual_metric_arch.training import fit_fold, fit_blend
    cfg = bounded_config()
    data = prepare_data(prepare_source(minute_source(190), cfg), "KBANK", cfg, 30)
    fold = data.folds[0]
    result = fit_blend(data, fold, fit_fold(data, fold, "proposed", cfg), cfg)
    path = tmp_path / "model.joblib"
    joblib.dump(result["bundle"], path)
    scores, decisions = predict_bundle(path, {"cnn": data.inputs["proposed"][fold.valid],
                                             "tabular": data.inputs["tabular"][fold.valid]})
    np.testing.assert_allclose(scores, result["scores"], rtol=1e-6, atol=1e-7)
    np.testing.assert_array_equal(decisions, scores >= result["bundle"]["threshold"])
