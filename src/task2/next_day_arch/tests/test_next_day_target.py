from __future__ import annotations

import numpy as np
import pandas as pd

from next_day_arch.target import build_outcomes


def test_next_session_target_aligns_to_following_trading_day_and_maps_tie_to_not_up():
    dates = pd.to_datetime(["2026-08-26", "2026-08-27", "2026-08-28"])
    daily = pd.DataFrame({"symbol": "KBANK", "trade_date": dates})
    labels = pd.DataFrame(
        {
            "symbol": "KBANK",
            "trade_date": dates,
            "label_close": [100.0, 101.0, 101.0],
        }
    )

    outcomes = build_outcomes(daily, labels)

    assert outcomes["target"].tolist()[:2] == [1.0, 0.0]
    assert outcomes["outcome_date"].tolist()[:2] == list(dates[1:])
    assert np.isclose(outcomes.loc[0, "next_session_return"], 0.01)
    assert pd.isna(outcomes.loc[2, "target"])
    assert pd.isna(outcomes.loc[2, "outcome_date"])


def test_missing_current_or_next_close_does_not_create_a_false_not_up_label():
    dates = pd.to_datetime(["2026-08-25", "2026-08-26", "2026-08-27"])
    daily = pd.DataFrame({"symbol": "ADVANC", "trade_date": dates})
    labels = pd.DataFrame(
        {
            "symbol": "ADVANC",
            "trade_date": dates,
            "label_close": [200.0, np.nan, 201.0],
        }
    )

    outcomes = build_outcomes(daily, labels)

    assert outcomes["target"].isna().all()
    assert outcomes["next_session_return"].isna().all()
