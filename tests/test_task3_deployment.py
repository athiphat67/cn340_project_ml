from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from src.task3.deployment.predict import BUNDLE, V53_RIDGE, predict_v5, predict_v53, predict_v53_ridge


def request(symbol: str = "KBANK") -> dict:
    return {
        "symbol": symbol,
        "origin_trade_date": "2026-09-25",
        "asof": "2026-09-25T15:59:00+07:00",
        "last_bar_end": "2026-09-25T15:59:00+07:00",
        "last_bar_complete": True,
        "last_bar_close": 100.0,
        "cutoff_price": 100.0,
    }


def test_next_session_baseline_skips_weekend_and_requires_calendar() -> None:
    calendar = ["2026-09-25", "2026-09-28", "2026-09-29"]
    scored = predict_v53(request(), calendar)
    assert scored["target_trade_date"] == "2026-09-28"
    assert scored["predicted_close"] == 100.0
    assert scored["ml_finalist_status"] == "NO_ELIGIBLE_FINALIST"
    with pytest.raises(ValueError, match="no next session"):
        predict_v53(request(), ["2026-09-25"])
    with pytest.raises(ValueError, match="calendar"):
        predict_v53(request(), list(reversed(calendar)))


def test_cutoff_rejects_future_incomplete_and_mismatched_bar() -> None:
    calendar = ["2026-09-25", "2026-09-28"]
    for change in (
        {"last_bar_end": "2026-09-25T16:00:00+07:00"},
        {"last_bar_complete": False},
        {"last_bar_close": 99.0},
        {"asof": "2026-09-25T16:00:00+07:00"},
    ):
        with pytest.raises(ValueError):
            predict_v53(request() | change, calendar)


def test_provisional_ridge_scores_gap_and_rejects_wrong_features() -> None:
    bundle = json.loads(V53_RIDGE.read_text(encoding="utf-8"))
    calendar = ["2026-09-25", "2026-09-28"]
    for symbol in ("KBANK", "ADVANC"):
        state = bundle["symbols"][symbol]
        features = dict(zip(bundle["feature_names"], state["x_mean"], strict=True))
        scored = predict_v53_ridge(request(symbol) | {"features": features}, calendar, bundle)
        assert scored["target_trade_date"] == "2026-09-28"
        assert scored["procedure"] == "A01_RIDGE"
        assert scored["research_status"] == "DEPLOYMENT_OVERRIDE_NOT_M5_R_OR_FINALIST"
        assert scored["predicted_close"] == pytest.approx(
            100.0 + state["intercept"] * state["y_scale"] + state["y_mean"])
        shifted = features | {bundle["feature_names"][0]: state["x_mean"][0] + state["x_scale"][0]}
        shifted_score = predict_v53_ridge(request(symbol) | {"features": shifted}, calendar, bundle)
        assert shifted_score["predicted_close"] == pytest.approx(
            100.0 + (state["intercept"] + state["coefficients"][0]) * state["y_scale"]
            + state["y_mean"])
        with pytest.raises(ValueError, match="exactly"):
            predict_v53_ridge(request(symbol), calendar, bundle)
        with pytest.raises(ValueError, match="nonfinite"):
            predict_v53_ridge(request(symbol) | {"features": features | {
                bundle["feature_names"][0]: float("nan")}}, calendar, bundle)


@pytest.mark.skipif(
    not Path("data/final_data/task3-v5-pit-snapshot/development/official_daily.parquet").exists(),
    reason="frozen development snapshot is unavailable in clean CI checkout",
)
def test_provisional_ridge_export_replays_exactly() -> None:
    from src.task3.versions5_3.pipeline.export_provisional_ridge import build_bundle

    assert build_bundle() == json.loads(V53_RIDGE.read_text(encoding="utf-8"))


def test_v5_requires_exact_finite_feature_set() -> None:
    bundle = json.loads(BUNDLE.read_text(encoding="utf-8"))
    valid = request() | {"features": dict.fromkeys(bundle["feature_names"], 0.01)}
    scored = predict_v5(valid, bundle)
    assert scored["target_trade_date"] == valid["origin_trade_date"]
    assert np.isfinite(scored["predicted_close"])
    with pytest.raises(ValueError, match="exactly"):
        predict_v5(valid | {"features": {"future_close": 999.0}}, bundle)
    features = valid["features"] | {bundle["feature_names"][0]: float("nan")}
    with pytest.raises(ValueError, match="nonfinite"):
        predict_v5(valid | {"features": features}, bundle)


@pytest.mark.skipif(
    not Path("artifacts/task3/v5_2/m5-tuning-run-a-20260911/calibrated_models.joblib").exists(),
    reason="original ignored training artifact is unavailable in clean CI checkout",
)
def test_exported_v5_weights_match_frozen_joblib() -> None:
    import joblib

    from src.task3.versions5.pipeline.phase7_v52 import static_predict

    bundle = json.loads(BUNDLE.read_text(encoding="utf-8"))
    models = joblib.load("artifacts/task3/v5_2/m5-tuning-run-a-20260911/calibrated_models.joblib")
    rng = np.random.default_rng(340)
    features = rng.normal(0, 0.01, size=(20, len(bundle["feature_names"])))
    cutoff = rng.uniform(50, 300, size=20)
    for symbol in ("KBANK", "ADVANC"):
        expected = static_predict(models[symbol], features, cutoff, "T3_LOG_RETURN")
        actual = [predict_v5(request(symbol) | {
            "cutoff_price": float(price), "last_bar_close": float(price),
            "features": dict(zip(bundle["feature_names"], row.tolist(), strict=True)),
        }, bundle)["predicted_close"] for row, price in zip(features, cutoff, strict=True)]
        assert np.allclose(actual, expected, atol=1e-12, rtol=0)
