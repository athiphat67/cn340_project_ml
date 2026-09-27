"""Focused v5.3 M4 input, horizon and model-shape checks."""

from copy import deepcopy
from pathlib import Path

import numpy as np
import yaml

from src.task3.versions5.pipeline.models import transform_target
from src.task3.versions5.pipeline.models_m4 import Scaler, fit_predict_track_a
from src.task3.versions5_3.pipeline.m4 import _reference


CONFIG = yaml.safe_load(Path("src/task3/versions5_3/configs/phase4_v53.yaml").read_text())


def test_frozen_v53_horizon_and_shapes() -> None:
    assert CONFIG["target"] == "T1_GAP"
    assert CONFIG["features"]["f0"] == CONFIG["features"]["accepted_by_symbol"]["KBANK"]
    assert CONFIG["features"]["f0"] == CONFIG["features"]["accepted_by_symbol"]["ADVANC"]
    assert len(CONFIG["features"]["f0"]) == 7
    assert CONFIG["settings"]["candidates"]["A08_ANN1"]["expected_parameters"] == 289
    assert CONFIG["settings"]["candidates"]["B01_FLAT_MLP"]["expected_parameters"] == 4545
    assert not any(CONFIG["optional"].values())


def test_training_mean_uses_next_session_label_and_origin_cutoff() -> None:
    x = np.arange(35, dtype=float).reshape(5, 7)
    cutoff = np.array([100., 101., 102., 103., 104.])
    next_close = np.array([102., 104., 105., 200., 1.])
    train = np.array([True, True, True, False, False])
    valid = ~train
    y = transform_target("T1_GAP", next_close, cutoff)
    predicted = _reference("B1_TRAIN_MEAN", x, train, valid, y[train], cutoff,
                           "T1_GAP", 340)
    assert np.allclose(predicted, cutoff[valid] + y[train].mean())
    poisoned = next_close.copy()
    poisoned[valid] *= 1000
    assert np.array_equal(predicted, _reference(
        "B1_TRAIN_MEAN", x, train, valid,
        transform_target("T1_GAP", poisoned, cutoff)[train], cutoff, "T1_GAP", 340))


def test_seven_feature_ann_fits_with_train_only_standardization() -> None:
    rng = np.random.default_rng(340)
    x = rng.normal(size=(70, 7))
    y = 0.1 * x[:, 0] + 0.03 * rng.normal(size=70)
    settings = deepcopy(CONFIG["settings"])
    settings["neural"]["epochs"] = 2
    prediction, evidence = fit_predict_track_a(
        "A08_ANN1", x_train=x[:50], x_valid=x[50:], y_train=y[:50],
        z_train=np.ones(50), seed=340, settings=settings)
    assert prediction.shape == (20,)
    assert np.isfinite(prediction).all()
    assert evidence["training"]["parameters"] == 289
    assert evidence["x_scaler"]["mean"] == Scaler(x[:50]).stats()["mean"]
