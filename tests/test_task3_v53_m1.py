from __future__ import annotations

import json
from datetime import date, timedelta

import numpy as np
import pandas as pd

from src.task3.versions5.pipeline.features_v52 import FEATURE_NAMES_V52
from src.task3.versions5_3.pipeline.m1 import (
    BASELINES,
    _fit_predict,
    _load_pinned,
    _predict_from_state,
)


def frame(rows: int, *, seed: int) -> pd.DataFrame:
    generator = np.random.default_rng(seed)
    origins = [date(2026, 1, 1) + timedelta(days=index) for index in range(rows)]
    cutoff = 100.0 + generator.normal(0, 1, rows).cumsum()
    data = {
        "origin_trade_date": origins,
        "target_trade_date": [day + timedelta(days=1) for day in origins],
        "cutoff_price": cutoff,
        "target_close": cutoff + generator.normal(0, 0.5, rows),
    }
    for feature in FEATURE_NAMES_V52:
        data[feature] = generator.normal(0, 1, rows)
    return pd.DataFrame(data)


def test_all_baselines_produce_finite_price_predictions() -> None:
    train, valid = frame(80, seed=1), frame(12, seed=2)

    predictions, timing, states = _fit_predict("T1_GAP", train, valid)

    assert tuple(predictions) == BASELINES
    assert set(timing) == set(states) == set(BASELINES)
    for values in predictions.values():
        assert len(values) == len(valid)
        assert np.isfinite(values).all()
    np.testing.assert_array_equal(predictions["B0_NO_CHANGE"], valid["cutoff_price"])


def test_validation_labels_never_affect_fitted_baselines() -> None:
    train, valid = frame(80, seed=1), frame(12, seed=2)
    poisoned = valid.copy()
    poisoned["target_close"] += 1000.0

    clean, _, _ = _fit_predict("T1_GAP", train, valid)
    changed, _, _ = _fit_predict("T1_GAP", train, poisoned)

    for model in BASELINES:
        np.testing.assert_array_equal(clean[model], changed[model])


def test_json_serialized_states_replay_predictions() -> None:
    train, valid = frame(80, seed=1), frame(12, seed=2)
    predictions, _, states = _fit_predict("T1_GAP", train, valid)
    serialized = json.loads(json.dumps(states))

    for model in BASELINES:
        replay = _predict_from_state("T1_GAP", model, serialized[model], valid)
        np.testing.assert_allclose(replay, predictions[model], rtol=0, atol=1e-12)


def test_pinned_input_digest_mismatch_stops_the_run(tmp_path) -> None:
    path = tmp_path / "manifest.json"
    path.write_text('{"status":"PASS"}\n', encoding="utf-8")

    try:
        _load_pinned({"path": str(path), "sha256": "0" * 64})
    except ValueError as error:
        assert "pinned input changed" in str(error)
    else:
        raise AssertionError("digest mismatch was accepted")
