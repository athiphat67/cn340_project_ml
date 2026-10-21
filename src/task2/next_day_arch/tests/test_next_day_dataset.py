from __future__ import annotations

import numpy as np
import pandas as pd

from next_day_arch.dataset import assemble_next_session_dataset
from next_day_arch import features
from next_day_arch.target import SAME_DAY_TARGET, NEXT_SESSION_OPEN_CLOSE_TARGET
from v3_arch.sample_weight import sample_weight_from_dates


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


def test_same_day_assembly_preserves_features_dates_split_boundaries_and_weights():
    bars = _bars()
    data = assemble_next_session_dataset(bars, "KBANK", .01, target_name=SAME_DAY_TARGET)
    legacy = assemble_next_session_dataset(bars, "KBANK", .01)
    assert data.prediction_date.equals(data.outcome_date.rename("prediction_date"))
    expected_split = bars[bars.symbol.eq("KBANK")].drop_duplicates("trade_date").set_index("trade_date").split
    assert data.split.tolist() == data.prediction_date.map(expected_split).tolist()
    assert data.prediction_date.max() == data.latest_prediction_date
    np.testing.assert_allclose(data.target_return, (data.daily.open + .18) / data.daily.open - 1.)
    pd.testing.assert_series_equal(
        data.sample_weight,
        sample_weight_from_dates(data.target_return, data.outcome_date, lam=.01),
    )
    shared_dates = legacy.prediction_date
    current = data.X.set_axis(data.prediction_date).loc[shared_dates].reset_index(drop=True)
    pd.testing.assert_frame_equal(current, legacy.X)


def test_unresolved_latest_same_day_is_inference_only():
    bars = _bars()
    last_day = bars.trade_date.max()
    bars = bars.loc[~(bars.trade_date.eq(last_day) & bars.timestamp.dt.strftime("%H:%M").eq("16:00"))]
    data = assemble_next_session_dataset(bars, "KBANK", .01, target_name=SAME_DAY_TARGET)
    assert data.latest_prediction_date == last_day
    assert data.prediction_date.max() < last_day
    assert data.latest_X.notna().all(axis=None)


def test_corrected_next_session_dates_returns_and_split_membership():
    bars = _bars(200)
    data = assemble_next_session_dataset(bars, 'KBANK', .01, target_name=NEXT_SESSION_OPEN_CLOSE_TARGET)
    own = bars.loc[bars.symbol.eq('KBANK')].sort_values('timestamp')
    opening = own.groupby('trade_date').open.first()
    closing = own.groupby('trade_date').close.last()
    expected_return = data.outcome_date.map(closing) / data.outcome_date.map(opening) - 1
    np.testing.assert_allclose(data.target_return, expected_return)
    assert data.target.tolist() == expected_return.gt(0).astype(int).tolist()
    split = own.drop_duplicates('trade_date').set_index('trade_date').split
    assert data.split.tolist() == data.outcome_date.map(split).tolist()
    assert (data.outcome_date > data.prediction_date).all()
    assert data.latest_prediction_date not in set(data.prediction_date)
    assert data.latest_prediction_date == data.outcome_date.max()
