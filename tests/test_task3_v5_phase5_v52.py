"""Focused correctness tests for Task 3 v5.2 constrained M5 tuning."""

from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import yaml

from src.task3.versions5.pipeline.phase5_v52 import (
    _fit_base,
    inner_slices,
    mix_with_b0,
    select_inner,
    settings_from_config,
)

CONFIG = yaml.safe_load(
    Path("src/task3/versions5/configs/phase5_v52.yaml").read_text(encoding="utf-8")
)


@pytest.mark.parametrize(
    ("length", "sizes"),
    [
        (378, [63, 63, 63]),
        (564, [125, 125, 125]),
        (749, [187, 187, 186]),
        (934, [249, 248, 248]),
        (1119, [310, 310, 310]),
    ],
)
def test_inner_slices_are_expanding_chronological_and_cover_the_remainder(length, sizes):
    folds = inner_slices(length, 189, 3)
    assert [len(valid) for _, valid in folds] == sizes
    assert all(np.array_equal(train, np.arange(valid[0])) for train, valid in folds)
    assert np.array_equal(np.concatenate([valid for _, valid in folds]), np.arange(189, length))


def test_price_space_mixture_has_exact_registered_endpoints():
    cutoff = np.array([100.0, 200.0])
    base = np.array([101.0, 198.0])
    assert np.array_equal(mix_with_b0(cutoff, base, 0.0), cutoff)
    assert np.array_equal(mix_with_b0(cutoff, base, 1.0), base)
    assert np.allclose(mix_with_b0(cutoff, base, 0.25), [100.25, 199.5])
    with pytest.raises(ValueError):
        mix_with_b0(cutoff, base, 1.01)


def test_search_space_counts_and_m4_settings_are_included():
    ridge = settings_from_config(CONFIG, "M5_RIDGE")
    trees = settings_from_config(CONFIG, "M5_ET")
    assert len(ridge) == 7
    assert len(trees) == 12
    assert any(setting["alpha"] == 1.0 for setting in ridge)
    assert any(
        setting["min_samples_leaf"] == 5
        and setting["max_depth"] is None
        and setting["max_features"] == 1.0
        for setting in trees
    )


def _inner_prediction_frame(base_offset: float) -> pd.DataFrame:
    rows = []
    for fold in (1, 2, 3):
        for row in range(3):
            actual = float(100 + fold + row)
            rows.append({
                "inner_fold": fold,
                "row_index": fold * 10 + row,
                "setting_id": "ridge-alpha-1",
                "actual_close": actual,
                "cutoff_price": actual + 1.0,
                "base_predicted_close": actual + base_offset,
            })
    return pd.DataFrame(rows)


def test_inner_selector_picks_a_feasible_nonzero_setting():
    selection, ledger = select_inner(
        "M5_RIDGE",
        _inner_prediction_frame(0.0),
        [{"setting_id": "ridge-alpha-1", "alpha": 1.0}],
        [0.0, 0.5, 1.0],
        CONFIG,
    )
    assert selection["outcome"] == "NONZERO_MODEL"
    assert selection["lambda"] == 1.0
    assert len([record for record in ledger if record["setting_id"] == "B0"]) == 1


def test_inner_selector_returns_declared_b0_outcome_when_no_nonzero_setting_passes():
    selection, _ = select_inner(
        "M5_RIDGE",
        _inner_prediction_frame(2.0),
        [{"setting_id": "ridge-alpha-1", "alpha": 1.0}],
        [0.0, 0.5, 1.0],
        CONFIG,
    )
    assert selection == {"outcome": "B0_ONLY", "setting_id": "B0", "lambda": 0.0}


@pytest.mark.parametrize("procedure", ["M5_RIDGE", "M5_ET"])
def test_registered_base_models_fit_and_predict_finite_prices(procedure):
    generator = np.random.default_rng(7)
    x = generator.normal(size=(240, 11))
    y = 0.002 * x[:, 0] - 0.001 * x[:, 1] + generator.normal(scale=0.0005, size=240)
    cutoff = np.full(40, 150.0)
    setting = settings_from_config(CONFIG, procedure)[0]
    predicted, state = _fit_base(
        procedure, setting, x[:200], y[:200], x[200:], cutoff, 340, CONFIG
    )
    assert predicted.shape == (40,)
    assert np.isfinite(predicted).all()
    assert state["estimator"] is not None and state["y_scaler"] is not None
    if procedure == "M5_RIDGE":
        assert state["x_scaler"] is not None
    else:
        assert state["x_scaler"] is None
