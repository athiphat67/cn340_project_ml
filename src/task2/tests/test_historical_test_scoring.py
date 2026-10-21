"""Historical evaluation keeps test outcomes outside fitting and selection."""

import copy

import numpy as np
import pandas as pd
import pytest
import torch

import historical_test_scoring as scoring
from cnn_arch.config import default_config
from cnn_arch.tests.test_workflow import bars
from next_day_arch.target import NEXT_SESSION_OPEN_CLOSE_TARGET


def full_record():
    cfg = default_config()
    params = {"width": 8, "dense": 16, "dropout": .1, "batch_size": 64,
              "lr": .001, "weight_decay": .0001, "lookback": 20}
    record = {"complete": True, "symbol": "KBANK", "architecture": "compact",
              "target": NEXT_SESSION_OPEN_CLOSE_TARGET, "mean_balanced_accuracy": .51,
              "folds": [{"number": number, "selected_epochs": number,
                         "study": {"best_params": {**params, "lr": .001 * number},
                                   "trials": [{"state": "COMPLETE"}] * 50}}
                        for number in range(1, 9)]}
    return cfg, record


def test_partition_purges_unresolved_development_label_without_removing_test():
    dates = pd.bdate_range("2020-01-01", periods=10)
    prediction, outcome = dates[:-1], dates[1:]
    split = ["train"] * 4 + ["valid"] * 2 + ["test"] * 3
    train, test = scoring.resolved_partition(prediction, outcome, split)
    np.testing.assert_array_equal(train, np.arange(5))
    np.testing.assert_array_equal(test, np.arange(6, 9))
    assert outcome[train].max() < prediction[test[0]]


def test_partition_rejects_future_training_rows_and_nonchronological_dates():
    dates = pd.bdate_range("2020-01-01", periods=10)
    split = ["train"] * 4 + ["valid"] * 2 + ["test"] * 3
    split[-1] = "valid"
    with pytest.raises(ValueError, match="contiguous"):
        scoring.resolved_partition(dates[:-1], dates[1:], split)
    with pytest.raises(ValueError, match="chronological"):
        scoring.resolved_partition(dates[:-1][::-1], dates[1:], split)


def test_freeze_uses_last_inner_decision_and_ignores_external_test_metrics():
    cfg, record = full_record()
    first = scoring.final_specification(record, "base", cfg)
    record["test_metrics"] = {"balanced_accuracy": 1.0}
    record["folds"][0]["study"]["best_params"]["lr"] = 100
    other = scoring.final_specification(record, "base", cfg)
    assert first == other
    assert first["params"]["lr"] == .008
    assert first["epochs"] == 8


@pytest.mark.parametrize("mutation", ["incomplete", "target", "budget", "seed", "cpu", "test_scored"])
def test_freeze_rejects_incomplete_or_incompatible_development(mutation):
    cfg, record = full_record()
    if mutation == "incomplete":
        record["complete"] = False
    elif mutation == "target":
        record["target"] = "same_session_close_gt_open"
    elif mutation == "budget":
        record["folds"][-1]["study"]["trials"][0] = {"state": "FAIL"}
    elif mutation == "seed":
        cfg["ensemble"]["seeds"] = [42]
    elif mutation == "test_scored":
        record["test_scored"] = True
    else:
        cfg["training"]["device"] = "cpu"
    with pytest.raises(ValueError):
        scoring.final_specification(record, "base", cfg)


@pytest.mark.parametrize("representation", ["return_power", "complex_return", "complex_price", "signed_cwt"])
def test_historical_input_matches_existing_transform_and_is_cutoff_safe(representation):
    from spectral_v2_arch.config import default_config as spectral_config
    from spectral_v2_arch.data import prepare_data

    original = bars()
    cfg = spectral_config()
    development = prepare_data(original, "KBANK", cfg)
    dates = development.membership.prediction_date.iloc[[0, -1]]
    own = original.loc[original.symbol.eq("KBANK")].copy()
    value = scoring.spectral_inputs(own, dates, 20, representation, cfg["representation"])
    np.testing.assert_array_equal(value, development.tensors[(representation, 20)][[0, -1]])
    altered = own.copy()
    mask = altered.trade_date.gt(dates.iloc[0]) | altered.timestamp.dt.strftime("%H:%M").eq("16:00")
    altered.loc[mask, ["open", "high", "low", "close"]] *= 3
    changed = scoring.spectral_inputs(altered, dates.iloc[:1], 20, representation, cfg["representation"])
    np.testing.assert_array_equal(value[:1], changed)


def test_score_boundary_never_receives_test_labels_and_keeps_all_test_rows(monkeypatch, tmp_path):
    from next_day_arch.dataset import assemble_next_session_dataset

    cfg, record = full_record()
    original = bars()
    data = assemble_next_session_dataset(original, "KBANK", .01, target_name=NEXT_SESSION_OPEN_CLOSE_TARGET)
    train, test = scoring.resolved_partition(data.prediction_date, data.outcome_date, data.split)
    spec = scoring.final_specification(record, "base", cfg)
    spec.update(name="compact", input_hashes={})
    captured = []

    def fit(spec, X_train, y_train, weights, X_test, artifact):
        captured.append((X_train.copy(), y_train.copy(), weights.copy(), X_test.copy()))
        return np.full(len(X_test), .51), {"restoration_verified": True}

    monkeypatch.setattr(scoring, "refit_frozen", fit)
    monkeypatch.setattr(scoring, "runtime_info", lambda cfg: {"device": "cuda"})
    first = scoring.score_job(spec, original, data, train, test, tmp_path, "frozen")
    data = copy.deepcopy(data)
    data.target.iloc[test] = 1 - data.target.iloc[test]
    other = scoring.score_job(spec, original, data, train, test, tmp_path, "frozen")
    for before, after in zip(captured[0], captured[1]):
        np.testing.assert_array_equal(before, after)
    assert first["n_test"] == other["n_test"] == len(test)
    assert first["train_outcome_end"] < first["test_prediction_start"]


def test_waiter_records_training_failure_without_loading_test(monkeypatch, tmp_path):
    status = tmp_path / "campaign.json"
    scoring.write_json(status, {"status": "failed", "error": "test failure"})
    monkeypatch.setattr(scoring, "evaluate_campaign", lambda *args: pytest.fail("must not evaluate failed campaign"))
    with pytest.raises(RuntimeError, match="training campaign failed"):
        scoring.main(["--campaign-status", str(status), "--output", str(tmp_path / "output")])
    assert scoring.read_json(tmp_path / "output/scoring_status.json")["status"] == "failed"


@pytest.mark.skipif(not torch.cuda.is_available(), reason="CUDA neural refit verification")
@pytest.mark.parametrize("family,architecture", [("base", "compact"), ("base", "residual"),
    ("spectral", "residual"), ("spectral", "inception"), ("spectral", "xception"),
    ("paper", "jia"), ("paper", "tatane"), ("paper", "proposed")])
def test_cuda_refit_restores_model_and_uses_training_preprocessing(family, architecture, tmp_path):
    from spectral_v2_arch.config import default_config as spectral_config
    from paper_cnn_arch.config import default_config as paper_config

    torch.set_num_threads(1)
    cfg = {"base": default_config, "spectral": spectral_config, "paper": paper_config}[family]()
    cfg["ensemble"]["seeds"] = [42]  # Explicit bounded fixture; production remains three seeds.
    params = {"width": 8, "dense": 16, "dropout": .1, "batch_size": 32,
              "lr": .001, "weight_decay": .0001, "lookback": 20}
    shape = ((1, 17, 22) if family == "base" else (2, 17, 22) if family == "spectral"
             else {"jia": (1, 16, 35), "tatane": (441,), "proposed": (1, 8, 6)}[architecture])
    random = np.random.default_rng(42)
    train = random.normal(size=(32, *shape)).astype(np.float32)
    test = random.normal(20, 2, size=(5, *shape)).astype(np.float32)
    y = np.arange(32) % 2
    spec = {"family": family, "architecture": architecture, "configuration": cfg,
            "params": params, "epochs": 1}
    artifact = tmp_path / f"{family}_{architecture}.pt"
    prediction, info = scoring.refit_frozen(spec, train, y, np.ones(32, np.float32), test, artifact)
    assert len(prediction) == 5
    assert info["restoration_verified"]
    saved = torch.load(artifact, map_location="cpu", weights_only=False)
    assert saved["training_device"] == "cuda"
    assert saved["target"] == NEXT_SESSION_OPEN_CLOSE_TARGET
    mean = saved["preprocessing"]["mean"] if family == "paper" else saved["normalizer_mean"]
    axes = (0, 3) if family != "paper" or architecture == "jia" else (0,)
    np.testing.assert_allclose(mean, train.mean(axis=axes, keepdims=True, dtype=np.float64), atol=1e-6)


@pytest.mark.parametrize("model", ["mlp", "logreg", "histgb"])
def test_tabular_refit_preserves_frozen_threshold_and_restores(model, tmp_path):
    from next_day_arch.comparison import adapter_for
    from v3_arch.config import load_config

    if model == "mlp" and not torch.cuda.is_available():
        pytest.skip("CUDA neural refit verification")
    torch.set_num_threads(1)
    cfg = load_config(scoring.ROOT / "next_day_arch/config_task2_next_day.yaml")
    params = ({**cfg["training"], **cfg["models"]["mlp"]} if model == "mlp" else cfg["models"][model])
    random = np.random.default_rng(43)
    train = random.normal(size=(32, 4))
    test = random.normal(size=(5, 4))
    spec = {"name": model, "configuration": cfg, "params": params, "seeds": [42],
            "epochs": 1 if model == "mlp" else None, "threshold": .37}
    scores, info = scoring.refit_tabular(spec, train, np.arange(32) % 2, np.ones(32), test, tmp_path / "model.pt")
    assert len(scores) == 5 and info["restoration_verified"]
    adapter = adapter_for(model, cfg, "cuda" if model == "mlp" else "cpu")
    saved = adapter.load(info["artifact"])
    assert saved["metadata"]["threshold"] == .37
    if model == "mlp":
        assert saved["states"][0]["device"] == "cuda"


def test_tabular_freeze_reads_only_development_bundle_and_never_production(monkeypatch, tmp_path):
    from next_day_arch import comparison
    from v3_arch.config import config_hash, load_config
    from types import SimpleNamespace

    cfg = load_config(scoring.ROOT / "next_day_arch/config_task2_next_day.yaml")
    cfg["outputs"]["reports_dir"] = str(tmp_path)
    bundles = {}
    for symbol in cfg["data"]["symbols"]:
        for model in ("mlp", "logreg", "histgb"):
            metadata = {"target": NEXT_SESSION_OPEN_CLOSE_TARGET, "features": ["r1"],
                        "params": {}, "threshold": .37, "seeds": [42]}
            bundle_path = tmp_path / f"{symbol}_{model}_development.joblib"
            bundle_path.write_bytes(b"trusted development fixture")
            bundles[str(bundle_path)] = {"metadata": metadata,
                                        "states": [{"epochs_trained": 7, "device": "cuda"}]}
            scoring.write_json(tmp_path / f"comparison_{symbol}_{model}.json", {
                **metadata, "config_hash": config_hash(cfg), "development_bundle_path": str(bundle_path),
                "production_bundle_path": "never load this", "test_metrics": {"balanced_accuracy": 1.0},
                "folds": [{"balanced_accuracy": .51}] * 8})
    loaded = []

    def load(path):
        loaded.append(str(path))
        return bundles[str(path)]

    monkeypatch.setattr(comparison, "adapter_for", lambda *args: SimpleNamespace(load=load))
    jobs, sources = scoring.collect_tabular_jobs(cfg, {"train": "hash"})
    assert len(jobs) == 6 and len(sources) == 12
    assert all(job["threshold"] == .37 for job in jobs)
    assert [job["epochs"] for job in jobs if job["name"] == "mlp"] == [7, 7]
    assert all("development" in path for path in loaded)


def test_decisions_are_persisted_before_original_history_is_loaded(monkeypatch, tmp_path):
    cfg, record = full_record()
    spec = scoring.final_specification(record, "base", cfg)
    spec["input_hashes"] = {}
    monkeypatch.setattr(scoring, "resolve_device", lambda cfg: None)
    monkeypatch.setattr(scoring, "collect_jobs", lambda name: ([spec], {}))
    monkeypatch.setattr(scoring, "collect_tabular_jobs", lambda *args: ([], {}))

    def original_history(cfg):
        plan = scoring.read_json(tmp_path / "frozen_development_decisions.json")
        assert plan["jobs"][0]["epochs"] == 8
        raise RuntimeError("stopped after verifying frozen decisions")

    monkeypatch.setattr(scoring, "original_history", original_history)
    with pytest.raises(RuntimeError, match="stopped after verifying"):
        scoring.evaluate_campaign(tmp_path, "fixture")
