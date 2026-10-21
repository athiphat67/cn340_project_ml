"""Three-paper workflow: leakage, selection and actual device/restoration."""
from __future__ import annotations

import copy
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest
import torch

from paper_cnn_arch.config import default_config, smoke_config, validate_config
from paper_cnn_arch.comparison import fit_fold
from paper_cnn_arch.data import audit_inputs, inner_partition, prepare_data
from paper_cnn_arch.evaluation import paired_intervals
from paper_cnn_arch.features import core_features, filter_bank, indicator_candidates, jia_image
from paper_cnn_arch.models import PaperCNN
from paper_cnn_arch.predict import predict_bundle
from paper_cnn_arch.preprocessing import ImagePreprocessor
from paper_cnn_arch.training import cpu_state, fit_model
from spectral_v2_arch.runtime import batch_scores, resolve_device
from v3_arch.session import BAR_TIMES


def daily_frame(n=220):
    rng = np.random.default_rng(19)
    close = 100 * np.exp(np.cumsum(rng.normal(0.0003, 0.01, n)))
    return pd.DataFrame({"close": close, "high": close * 1.015, "low": close * 0.985,
                         "volume": rng.integers(1000, 100000, n).astype(float)})


def test_indicator_future_invariance_and_period_order():
    cfg = default_config()
    daily = daily_frame()
    original, names = indicator_candidates(daily, cfg["representation"]["tatane"]["periods"])
    changed = daily.copy()
    changed.loc[150:, ["close", "high", "low", "volume"]] *= 2
    altered, _ = indicator_candidates(changed, cfg["representation"]["tatane"]["periods"])
    assert original.shape == (220, 441)
    assert names[:2] == ["rsi_6", "rsi_7"]
    np.testing.assert_allclose(original[:150], altered[:150], equal_nan=True, rtol=0, atol=0)
    assert not np.allclose(original[170:], altered[170:], equal_nan=True)
    flat = core_features(pd.Series(np.ones(100) * 50), [3, 5, 10, 20, 40, 60])
    np.testing.assert_allclose(flat[-1, 6], 50)
    np.testing.assert_allclose(flat[-1, 7], 0)


def test_spectral_bands_and_normalization_do_not_cancel_weights():
    cfg = default_config()
    setting = cfg["representation"]["jia"]
    bank, weights = filter_bank(setting)
    np.testing.assert_allclose(bank.sum(axis=1), 1)
    assert np.all(np.diff(weights) < 0)
    image = jia_image(np.linspace(90, 110, 200), setting)
    assert image.shape == (1, 16, 35)
    X = np.random.default_rng(3).normal(size=(30, 1, 16, 35))
    prep = ImagePreprocessor("jia", cfg).fit(X)
    transformed = prep.transform(X)
    np.testing.assert_allclose(transformed.std(axis=(0, 3))[0], weights, atol=1e-6)


def test_tatane_selection_is_train_only_sorted_and_restorable():
    cfg = default_config()
    rng = np.random.default_rng(4)
    X = rng.normal(size=(80, 441))
    y = (X[:, 17] > 0).astype(int)
    X[0, 4] = np.nan
    prep = ImagePreprocessor("tatane", cfg).fit(X, y)
    assert len(prep.selected) == 225 and len(np.unique(prep.selected)) == 225
    assert np.all(np.diff(prep.selected) > 0)
    assert 17 in prep.selected
    state = copy.deepcopy(prep.state())
    hostile_validation = rng.normal(1000, 100, size=(8, 441))
    image = prep.transform(hostile_validation)
    assert image.shape == (8, 3, 15, 15)
    np.testing.assert_array_equal(prep.mean, state["mean"])
    np.testing.assert_array_equal(image[:, 0], image[:, 1])
    restored = ImagePreprocessor.restore(state, cfg)
    np.testing.assert_array_equal(restored.transform(hostile_validation), image)


def test_development_membership_cutoff_and_outcome_purges():
    cfg = default_config()
    days = pd.bdate_range("2020-01-01", periods=155)
    rows = []
    for i, date in enumerate(days):
        for j, time in enumerate(BAR_TIMES):
            close = 100 + i * 0.1 + np.sin(i + j) * 0.2
            rows.append({"symbol": "KBANK", "trade_date": date,
                         "timestamp": date + pd.Timedelta(hours=time.hour, minutes=time.minute),
                         "open": close, "high": close + 1, "low": close - 1,
                         "close": close, "volume": float(1000 + i + j)})
    combined = pd.DataFrame(rows)
    indices = np.arange(70, 154)
    reference = pd.DataFrame({"prediction_date": days[indices], "outcome_date": days[indices + 1],
                              "split": ["train"] * 50 + ["valid"] * 24 + ["test"] * 10})
    data = prepare_data(combined, "KBANK", cfg, reference)
    assert len(data.y) == 74 and data.identities.prediction_date.max() < days[144]
    assert audit_inputs(data, combined, cfg)["passed"]
    for fold in data.folds:
        left, right = inner_partition(data, fold.train, cfg)
        assert data.identities.outcome_date.iloc[left].max() < data.identities.prediction_date.iloc[right[0]]


def test_paired_bootstrap_preserves_pairing():
    y = np.tile([0, 1], 40)
    settings = {"block_length": 5, "iterations": 100, "confidence_level": 0.95}
    result = paired_intervals(y, y, {"same": y, "opposite": 1 - y}, settings, 42)
    assert result["paired_improvement"]["same"]["interval"] == [0, 0]
    assert result["paired_improvement"]["opposite"]["interval"] == [1, 1]


@pytest.mark.parametrize("architecture,shape", [("jia", (1, 16, 35)), ("tatane", (3, 15, 15)), ("proposed", (1, 8, 6))])
def test_network_shapes_and_parameter_count(architecture, shape):
    model = PaperCNN(architecture, shape, default_config())
    assert model(torch.zeros(4, *shape)).shape == (4,)
    if architecture == "proposed":
        assert sum(p.numel() for p in model.parameters()) == 7297


@pytest.mark.parametrize("device", ["cpu", "cuda"])
@pytest.mark.parametrize("architecture", ["jia", "tatane", "proposed"])
def test_training_and_saved_model_restoration(device, architecture, tmp_path):
    if device == "cuda" and not torch.cuda.is_available():
        pytest.skip("CUDA is unavailable")
    cfg = smoke_config(default_config())
    cfg["training"]["device"] = device
    rng = np.random.default_rng(5)
    raw_shapes = {"jia": (1, 16, 35), "tatane": (441,), "proposed": (1, 8, 6)}
    raw = rng.normal(size=(48, *raw_shapes[architecture])).astype(np.float32)
    y = np.tile([0, 1], 24)
    prep = ImagePreprocessor(architecture, cfg).fit(raw[:32], y[:32])
    train, valid = prep.transform(raw[:32]), prep.transform(raw[32:])
    params = {"lr": 0.001, "weight_decay": 0.0001, "batch_size": 16}
    model, trace = fit_model(architecture, cfg, params, train, y[:32], 42, 2, (valid, y[32:]))
    assert trace["device"] == device
    assert all(np.isfinite(entry["mean_bce"]) for entry in trace["history"])
    assert next(model.parameters()).device.type == device
    score = batch_scores(model, valid, resolve_device(cfg), 128)
    path = tmp_path / "trusted_local.pt"
    torch.save({"architecture": architecture, "target": cfg["target"]["name"], "configuration": cfg, "preprocessing": prep.state(),
                "input_shape": list(train.shape[1:]), "states": [cpu_state(model)]}, path)
    np.testing.assert_allclose(predict_bundle(path, raw[32:], device), score, atol=1e-7, rtol=1e-6)


def test_old_target_bundle_is_rejected_before_loading_model(tmp_path):
    path = tmp_path / 'old.pt'
    torch.save({'target': 'same_session_close_gt_open'}, path)
    with pytest.raises(ValueError, match='saved CNN target differs'):
        predict_bundle(path, np.zeros((1,1,8,6),dtype=np.float32))


def test_invalid_protocol_changes_fail():
    cfg = default_config()
    validate_config(cfg)
    cfg["comparison"]["outer_purge"] = 0
    with pytest.raises(ValueError, match="outer_purge"):
        validate_config(cfg)


def test_smoke_cannot_masquerade_as_complete_campaign():
    cfg = smoke_config(default_config())
    cfg["run_mode"] = "full"
    cfg["comparison"]["fold_limit"] = None
    with pytest.raises(ValueError, match="full campaign"):
        validate_config(cfg)
    one_stock = default_config()
    one_stock["data"]["symbols"] = ["KBANK"]
    with pytest.raises(ValueError, match="full campaign"):
        validate_config(one_stock)


@pytest.mark.parametrize("architecture", ["jia", "tatane", "proposed"])
def test_outer_truth_cannot_affect_tuning_or_predictions(architecture, tmp_path):
    cfg = smoke_config(default_config())
    cfg["training"]["device"] = "cuda"
    cfg["comparison"]["logreg_C"] = [0.1]
    cfg["representation"]["jia"]["lookbacks"] = [20]
    rng = np.random.default_rng(7)
    dates = pd.bdate_range("2020-01-01", periods=81)
    data = SimpleNamespace(symbol="KBANK", y=np.tile([0, 1], 40), identity_hash="synthetic",
        previous_direction=np.tile([0, 1], 40), feature_names=[f"f{i}" for i in range(441)],
        identities=pd.DataFrame({"prediction_date": dates[:80], "outcome_date": dates[1:]}),
        inputs={"jia": {20: rng.normal(size=(80, 1, 16, 35)).astype(np.float32)},
                "tatane": rng.normal(size=(80, 441)),
                "proposed": rng.normal(size=(80, 1, 8, 6)).astype(np.float32)})
    fold = SimpleNamespace(train=np.arange(50), valid=np.arange(51, 65), fold=1)
    results = []
    for name in ("original", "mutated"):
        output = tmp_path / name
        output.mkdir()
        results.append(fit_fold(data, fold, architecture, cfg, output, output, {}))
        data.y[fold.valid] = 1 - data.y[fold.valid]
    first, second = results
    assert first["truth"] != second["truth"]
    assert first["best_parameters"] == second["best_parameters"]
    assert first["selected_epochs"] == second["selected_epochs"]
    assert first["selected_feature_names"] == second["selected_feature_names"]
    assert first["preprocessing_hash"] == second["preprocessing_hash"]
    np.testing.assert_array_equal(first["scores"], second["scores"])
