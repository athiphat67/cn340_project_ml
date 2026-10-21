from __future__ import annotations

import numpy as np
import pandas as pd

from next_day_arch.predict import prediction_row
from next_day_arch.target import SAME_DAY_TARGET, NEXT_SESSION_TARGET, NEXT_SESSION_OPEN_CLOSE_TARGET
import pytest


class _Adapter:
    def predict_proba(self, state, X):
        assert state == "state"
        assert X.shape == (1, 2)
        return np.array([0.72])


def test_prediction_row_uses_bundle_threshold_and_names_the_horizon():
    bundle = {
        "states": ["state"],
        "metadata": {
            "symbol": "ADVANC",
            "model": "logreg",
            "features": ["r1", "gap"],
            "threshold": 0.70,
        },
    }
    latest = pd.DataFrame({"r1": [0.1], "gap": [-0.02]})

    row = prediction_row(
        _Adapter(), bundle, latest, pd.Timestamp("2026-08-28")
    )

    assert row["prediction_date"] == "2026-08-28"
    assert row["horizon"] == "next_trading_session"
    assert row["probability_up"] == 0.72
    assert row["prediction"] == 1
    assert row["deployment_status"] == "paper_trade_only"
    assert row["signal_status"] == "paper_trade_unreviewed"
    assert row["paper_trade_eligible"] is False
    assert row["eligible_for_live_orders"] is False


def _same_day_bundle():
    return {"states": ["state"], "metadata": {
        "symbol": "KBANK", "model": "logreg", "features": ["r1", "gap"],
        "threshold": .7, "target": SAME_DAY_TARGET, "fitted_outcome_end": "2026-08-27",
    }}


def test_same_day_prediction_names_target_and_current_session():
    row = prediction_row(_Adapter(), _same_day_bundle(), pd.DataFrame({"r1": [.1], "gap": [.2]}),
                         pd.Timestamp("2026-08-28"), expected_target=SAME_DAY_TARGET)
    assert row["horizon"] == "same_trading_session"
    assert row["target_session_date"] == row["prediction_date"] == "2026-08-28"
    assert row["target"] == SAME_DAY_TARGET


@pytest.mark.parametrize("fitted_end", [None, "NaT", "2026-08-28", "2026-08-31"])
def test_prediction_rejects_missing_or_unresolved_training_cutoff(fitted_end):
    bundle = _same_day_bundle()
    bundle["metadata"]["fitted_outcome_end"] = fitted_end
    with pytest.raises(ValueError, match="outcomes before prediction date"):
        prediction_row(_Adapter(), bundle, pd.DataFrame(), pd.Timestamp("2026-08-28"), expected_target=SAME_DAY_TARGET)


def test_prediction_rejects_old_target_before_inference():
    bundle = _same_day_bundle()
    bundle["metadata"].pop("target")
    with pytest.raises(ValueError, match="differs from requested"):
        prediction_row(_Adapter(), bundle, pd.DataFrame(), pd.Timestamp("2026-08-28"), expected_target=SAME_DAY_TARGET)


@pytest.mark.parametrize('old_target', [SAME_DAY_TARGET, NEXT_SESSION_TARGET])
def test_corrected_request_rejects_both_old_label_definitions(old_target):
    bundle = _same_day_bundle()
    bundle['metadata']['target'] = old_target
    with pytest.raises(ValueError, match='differs from requested'):
        prediction_row(_Adapter(), bundle, pd.DataFrame(), pd.Timestamp('2026-08-28'),
                       expected_target=NEXT_SESSION_OPEN_CLOSE_TARGET)
