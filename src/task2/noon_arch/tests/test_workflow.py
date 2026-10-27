"""Public campaign smoke, restoration, ranking and failure behavior."""
from pathlib import Path

import numpy as np
import pytest

from noon_arch.config import default_config, smoke_config
from noon_arch.run_campaign import run_campaign
from noon_arch.reporting import ranking_key
from noon_arch.tests.test_data import minute_source


def bounded_config():
    cfg = smoke_config(default_config(), device="cpu")
    cfg["timeframes"] = [30]
    cfg["symbols"] = ["KBANK"]
    cfg["split_boundaries"] = {"KBANK": {"train_end": "2024-05-31", "valid_end": "2024-07-31"}}
    return cfg


def test_rank_balanced_accuracy_before_accuracy_then_stability():
    def result(ba, acc, sd):
        return {"mean_balanced_accuracy": ba, "mean_accuracy": acc, "std_balanced_accuracy": sd}
    assert ranking_key(result(.6, .5, .1)) > ranking_key(result(.59, .9, .01))
    assert ranking_key(result(.6, .7, .1)) > ranking_key(result(.6, .6, .01))
    assert ranking_key(result(.6, .7, .01)) > ranking_key(result(.6, .7, .1))


def test_public_campaign_all_families_restore_without_test_scoring(tmp_path):
    cfg = bounded_config()
    source = minute_source(110)
    result = run_campaign(cfg, tmp_path / "campaign", sources={"KBANK": source})
    assert result["status"] == "smoke_complete"
    assert result["full_campaign_complete"] is False
    assert result["test_scored"] is False
    assert len(result["records"]) == 5
    assert {r["model"] for r in result["records"]} == set(cfg["models"])
    assert all(r["restoration_verified"] for r in result["records"])
    assert all("pooled_metrics" in r for r in result["records"])
    assert (tmp_path / "campaign" / "SUMMARY.md").exists()
    assert (tmp_path / "campaign" / "status.json").exists()
    identities = [r["identity_hash"] for r in result["records"]]
    assert len(set(identities)) == 1
    for record in result["records"]:
        assert len(record["folds"]) == 1
        assert record["folds"][0]["last_train_outcome"] < record["folds"][0]["first_valid_prediction"]
    with pytest.raises(FileExistsError):
        run_campaign(cfg, tmp_path / "campaign", sources={"KBANK": source})


def test_full_mode_rejects_reduced_budgets_before_outputs(tmp_path):
    cfg = default_config()
    cfg["tabular"]["comparison"]["n_trials"] = 1
    with pytest.raises(ValueError, match="budget"):
        run_campaign(cfg, tmp_path / "invalid")
    assert not (tmp_path / "invalid").exists()


def test_outer_outcomes_do_not_change_fitted_models_or_preprocessing():
    import copy
    from noon_arch.data import prepare_source, prepare_data
    from noon_arch.training import tune_tabular, fit_tabular_fold, fit_cnn_fold
    cfg = bounded_config()
    data = prepare_data(prepare_source(minute_source(110), cfg), "KBANK", cfg, 30)
    fold = data.folds[0]
    changed = copy.deepcopy(data)
    changed.identity.loc[fold.valid, "target"] = 1 - changed.identity.target.iloc[fold.valid]
    changed.identity.loc[fold.valid, "target_return"] *= 1000
    selection = tune_tabular(data, "logreg", cfg)
    original, scores, threshold = fit_tabular_fold(data, fold, "logreg", selection, cfg)
    altered, changed_scores, changed_threshold = fit_tabular_fold(changed, fold, "logreg", selection, cfg)
    np.testing.assert_array_equal(original["imputer"].statistics_, altered["imputer"].statistics_)
    np.testing.assert_allclose(scores, changed_scores, rtol=0, atol=0)
    assert threshold == changed_threshold
    original, scores, _, _ = fit_cnn_fold(data, fold, "proposed", cfg)
    altered, changed_scores, _, _ = fit_cnn_fold(changed, fold, "proposed", cfg)
    np.testing.assert_array_equal(original["preprocessing"]["median"], altered["preprocessing"]["median"])
    np.testing.assert_allclose(scores, changed_scores, rtol=0, atol=0)


def test_failed_stage_does_not_start_finer_duration_or_claim_completion(tmp_path, monkeypatch):
    import json
    from noon_arch import run_campaign as runner
    cfg = bounded_config()
    cfg["timeframes"] = [30, 15]
    def fail(*args, **kwargs):
        raise RuntimeError("injected fitting failure")
    monkeypatch.setattr(runner, "compare_model", fail)
    output = tmp_path / "failed"
    with pytest.raises(RuntimeError, match="injected fitting failure"):
        runner.run_campaign(cfg, output, sources={"KBANK": minute_source(110)})
    status = json.loads((output / "status.json").read_text())
    assert status["status"] == "failed" and not status["full_campaign_complete"]
    assert not (output / "15m").exists()


def test_public_campaign_matches_samples_and_reports_exclusions_at_every_duration(tmp_path):
    import json
    cfg = bounded_config()
    cfg["models"] = ["logreg"]
    cfg["timeframes"] = [30, 15, 10, 5, 1]
    result = run_campaign(cfg, tmp_path / "matched", sources={"KBANK": minute_source(110)})
    assert len({row["identity_hash"] for row in result["records"]}) == 1
    for interval in cfg["timeframes"]:
        audit = json.loads((tmp_path / "matched" / f"{interval}m/KBANK_data.json").read_text())
        exclusions = audit["exclusions"]["excluded_sessions"]
        assert exclusions and all(row["prediction_date"] and row["reasons"] for row in exclusions)
        assert any("no_next_observed_session" in row["reasons"] for row in exclusions)
