from __future__ import annotations

import numpy as np
import pandas as pd

from next_day_arch.dataset import assemble_next_session_dataset
from next_day_arch import features


def _bars(n_days: int = 100) -> pd.DataFrame:
    rows = []
    times = ["09:30", "10:00", "10:30", "11:00", "11:30", "12:00", "14:00", "14:30", "15:00", "15:30", "16:00"]
    dates = pd.bdate_range("2025-01-02", periods=n_days)
    for symbol_number, symbol in enumerate(("KBANK", "ADVANC")):
        for day_number, day in enumerate(dates):
            if day_number < round(n_days * 0.70):
                split = "train"
            elif day_number < round(n_days * 0.85):
                split = "valid"
            else:
                split = "test"
            base = (
                100.0
                + symbol_number * 50.0
                + day_number * 0.05
                + np.sin(day_number / 3.0 + symbol_number)
            )
            for bar_number, time in enumerate(times):
                price = base + bar_number * 0.01
                rows.append(
                    {
                        "symbol": symbol,
                        "trade_date": day,
                        "timestamp": pd.Timestamp(
                            f"{day.date()} {time}", tz="Asia/Bangkok"
                        ),
                        "open": price,
                        "high": price + 0.2,
                        "low": price - 0.2,
                        "close": price + (0.08 if time == "16:00" else 0.02),
                        "volume": 1000.0 + day_number * day_number + bar_number,
                        "split": split,
                    }
                )
    return pd.DataFrame(rows)


def test_assembly_uses_all_history_and_preserves_latest_feature_row_for_inference():
    data = assemble_next_session_dataset(_bars(), "KBANK", sample_weight_lambda=0.01)

    assert list(data.X.columns) == features.enabled_features()
    assert len(data.X) == len(data.target) == len(data.outcome_date)
    assert data.outcome_date.is_monotonic_increasing
    assert data.prediction_date.iloc[-1] < data.outcome_date.iloc[-1]
    assert set(data.split) == {"train", "valid", "test"}
    assert data.split.iloc[0] == "train"
    assert data.split.iloc[-1] == "test"
    assert data.latest_prediction_date == pd.Timestamp("2025-05-21")
    assert data.latest_X.shape == (1, len(features.enabled_features()))
    assert data.latest_X.notna().all(axis=None)


def test_latest_row_is_not_part_of_labeled_training_data():
    data = assemble_next_session_dataset(_bars(), "KBANK", sample_weight_lambda=0.01)

    assert data.latest_prediction_date > data.prediction_date.max()
    assert data.latest_prediction_date not in set(data.prediction_date)
