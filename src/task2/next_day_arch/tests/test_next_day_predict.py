from __future__ import annotations

import numpy as np
import pandas as pd

from next_day_arch.predict import prediction_row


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
