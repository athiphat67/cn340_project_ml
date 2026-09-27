from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from src.task3.deployment.predict import BUNDLE, predict_v5, predict_v53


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
