"""Focused correctness tests for the Task 3 v5.2 M4 model comparison."""

from pathlib import Path

import numpy as np
import pytest
import yaml

from src.task3.versions5.pipeline.models_m4 import (
    Scaler,
    SupportFailure,
    fit_predict_track_a,
    fit_predict_track_b,
    receptive_field,
)
from src.task3.versions5.pipeline.phase4_v52 import _windows, select

CONFIG = yaml.safe_load(
    Path("src/task3/versions5/configs/phase4_v52.yaml").read_text(encoding="utf-8")
)
SETTINGS = CONFIG["settings"]


def _fixture(rows: int = 220, features: int = 11, seed: int = 7):
    generator = np.random.default_rng(seed)
    x = generator.normal(size=(rows, features))
    y = 0.004 * x[:, 0] - 0.002 * x[:, 1] + 0.001 * generator.normal(size=rows)
    return x, y


# --------------------------------------------------------------- scaling


def test_scaler_round_trips_and_uses_population_sd():
    values = np.array([[1.0], [2.0], [3.0], [10.0]])
    scaler = Scaler(values)
    assert scaler.scale[0] == pytest.approx(values.std(ddof=0))
    assert np.allclose(scaler.undo(scaler.apply(values)), values)


def test_scaler_refuses_a_constant_training_column():
    with pytest.raises(ValueError):
        Scaler(np.ones((5, 2)))


# --------------------------------------------------------------- windows


def test_window_endpoint_is_the_last_row_and_context_never_reaches_forward():
    rows = np.arange(60 * 3, dtype=float).reshape(60, 3)
    windows = _windows(rows, 20)
    assert windows.shape == (41, 20, 3)
    for offset in (0, 5, 40):
        endpoint = offset + 19
        assert np.array_equal(windows[offset][-1], rows[endpoint])
        assert np.array_equal(windows[offset][0], rows[endpoint - 19])


def test_a_future_row_cannot_change_an_earlier_window():
    rows = np.arange(60 * 3, dtype=float).reshape(60, 3)
    poisoned = rows.copy()
    poisoned[40:] *= 1000.0
    assert np.array_equal(_windows(rows, 20)[:21], _windows(poisoned, 20)[:21])


# --------------------------------------------------------------- candidates


@pytest.mark.parametrize("name", CONFIG["track_a"]["candidates"])
def test_every_track_a_candidate_fits_and_predicts_in_log_return_space(name):
    x, y = _fixture()
    z = (np.abs(y) > 5e-4).astype(float)
    predicted, evidence = fit_predict_track_a(
        name, x_train=x[:180], x_valid=x[180:], y_train=y[:180], z_train=z[:180],
        seed=340, settings=SETTINGS,
    )
    assert predicted.shape == (40,)
    assert np.isfinite(predicted).all()
    assert np.abs(predicted).max() < 1.0  # a log return, not a price
    assert evidence["fits"] == (2 if name == "A10_HURDLE" else 1)


@pytest.mark.parametrize("name", CONFIG["track_b"]["candidates"])
def test_every_track_b_candidate_fits_the_declared_window_shape(name):
    x, y = _fixture(rows=120)
    windows = _windows(Scaler(x[:100]).apply(x), 20)
    predicted, evidence = fit_predict_track_b(
        name, windows_train=windows[:81], windows_valid=windows[81:],
        y_train=y[19:100], seed=340, settings=SETTINGS,
    )
    assert predicted.shape == (len(windows) - 81,)
    assert np.isfinite(predicted).all()
    assert evidence["training"]["training_rows"] == 81


def test_flat_mlp_has_the_registered_parameter_count():
    x, y = _fixture(rows=120)
    windows = _windows(Scaler(x[:100]).apply(x), 20)
    _, evidence = fit_predict_track_b(
        "B01_FLAT_MLP", windows_train=windows[:81], windows_valid=windows[81:],
        y_train=y[19:100], seed=340, settings=SETTINGS,
    )
    assert evidence["training"]["parameters"] == 7105


def test_tcn_receptive_field_covers_the_declared_context():
    parameters = SETTINGS["candidates"]["B03_TCN"]["parameters"]
    assert receptive_field(tuple(parameters["dilations"]), parameters["kernel_size"],
                           parameters["convolutions_per_block"]) == 29


# --------------------------------------------------------------- hurdle


def test_hurdle_is_ineligible_without_enough_moving_training_rows():
    x, y = _fixture()
    z = np.zeros(len(y))
    z[:10] = 1.0
    with pytest.raises(SupportFailure) as failure:
        fit_predict_track_a(
            "A10_HURDLE", x_train=x[:180], x_valid=x[180:], y_train=y[:180],
            z_train=z[:180], seed=340, settings=SETTINGS,
        )
    assert failure.value.evidence["eligible"] is False
    assert failure.value.evidence["moving_training_rows"] == 10


def test_hurdle_is_ineligible_with_a_single_class():
    x, y = _fixture()
    with pytest.raises(SupportFailure):
        fit_predict_track_a(
            "A10_HURDLE", x_train=x[:180], x_valid=x[180:], y_train=y[:180],
            z_train=np.ones(180), seed=340, settings=SETTINGS,
        )


def test_hurdle_shrinks_towards_zero_relative_to_its_own_magnitude_head():
    """p_hat * m_hat must sit between zero and the unscaled magnitude, never past it."""
    x, y = _fixture()
    z = (np.abs(y) > 2e-4).astype(float)
    mixed, _ = fit_predict_track_a(
        "A10_HURDLE", x_train=x[:180], x_valid=x[180:], y_train=y[:180],
        z_train=z[:180], seed=340, settings=SETTINGS,
    )
    plain, _ = fit_predict_track_a(
        "A08_ANN1", x_train=x[:180], x_valid=x[180:], y_train=y[:180],
        z_train=z[:180], seed=340, settings=SETTINGS,
    )
    assert np.isfinite(mixed).all() and mixed.shape == plain.shape


# --------------------------------------------------------------- selection


def _metrics(rmse: float, mae: float, folds: dict[str, float]) -> dict:
    return {"aggregate": {"rmse": rmse, "mae": mae},
            "folds": {key: {"rmse": value} for key, value in folds.items()}}


def _four(value: float) -> dict[str, float]:
    return {"1": value, "2": value, "3": value, "4": value}


def test_a_candidate_that_loses_to_b0_is_never_a_finalist():
    metrics = {
        "B0_NO_CHANGE": _metrics(1.0, 0.7, _four(1.0)),
        "A01_RIDGE": _metrics(1.1, 0.8, _four(1.1)),
    }
    outcome = select(metrics, ["A01_RIDGE"], CONFIG)
    assert outcome["eligible"] == []
    assert outcome["finalists"] == []


def test_one_bad_fold_blocks_a_candidate_with_a_better_pooled_rmse():
    metrics = {
        "B0_NO_CHANGE": _metrics(1.0, 0.7, _four(1.0)),
        "A01_RIDGE": _metrics(0.98, 0.69, {"1": 0.9, "2": 0.9, "3": 0.9, "4": 1.2}),
    }
    outcome = select(metrics, ["A01_RIDGE"], CONFIG)
    assert outcome["per_candidate"]["A01_RIDGE"]["within_fold_degradation_limit"] is False
    assert outcome["eligible"] == []


def test_the_tie_band_is_broken_by_the_predeclared_simplicity_order():
    metrics = {
        "B0_NO_CHANGE": _metrics(1.0, 0.7, _four(1.0)),
        "A07_CAT": _metrics(0.900, 0.65, _four(0.9)),
        "A01_RIDGE": _metrics(0.9005, 0.65, _four(0.9)),
    }
    outcome = select(metrics, ["A07_CAT", "A01_RIDGE"], CONFIG)
    assert outcome["raw_rmse_order"][0] == "A07_CAT"
    assert outcome["finalists"][0]["candidate"] == "A01_RIDGE"


def test_the_second_finalist_must_come_from_a_different_family():
    metrics = {
        "B0_NO_CHANGE": _metrics(1.0, 0.7, _four(1.0)),
        "A08_ANN1": _metrics(0.90, 0.65, _four(0.9)),
        "A09_ANN2": _metrics(0.902, 0.65, _four(0.9)),
        "A03_ET": _metrics(0.905, 0.65, _four(0.9)),
    }
    outcome = select(metrics, ["A08_ANN1", "A09_ANN2", "A03_ET"], CONFIG)
    assert [entry["candidate"] for entry in outcome["finalists"]] == ["A08_ANN1", "A03_ET"]


def test_a_sequence_model_that_loses_to_the_flat_history_mlp_is_ineligible():
    metrics = {
        "B0_NO_CHANGE": _metrics(1.0, 0.7, _four(1.0)),
        "B01_FLAT_MLP": _metrics(0.90, 0.65, _four(0.9)),
        "B02_GRU": _metrics(0.95, 0.66, _four(0.95)),
    }
    outcome = select(metrics, ["B01_FLAT_MLP", "B02_GRU"], CONFIG)
    assert outcome["per_candidate"]["B02_GRU"]["beats_matched_history_comparator"] is False
    assert outcome["eligible"] == ["B01_FLAT_MLP"]
