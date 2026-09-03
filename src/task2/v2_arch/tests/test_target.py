"""Target construction tests: tie handling and shift correctness."""

import numpy as np
import pandas as pd
import pytest

import v2_arch.target as target_mod


def _frame(symbol: str, closes: list[float]) -> pd.DataFrame:
    stamps = pd.bdate_range("2024-01-01", periods=len(closes))
    return pd.DataFrame(
        {
            "timestamp": [s.tz_localize("Asia/Bangkok") for s in stamps],
            "symbol": symbol,
            "close": closes,
        }
    )


class TestTieHandling:
    def test_tie_maps_to_down(self):
        df = _frame("KBANK", [10.0, 10.0])
        y = target_mod.build_target(df)
        assert y.iloc[1] == 0.0

    def test_up_when_close_rises(self):
        df = _frame("KBANK", [10.0, 10.5])
        y = target_mod.build_target(df)
        assert y.iloc[1] == 1.0

    def test_down_when_close_falls(self):
        df = _frame("KBANK", [10.0, 9.5])
        y = target_mod.build_target(df)
        assert y.iloc[1] == 0.0


class TestShiftCorrectness:
    def test_first_row_is_nan(self):
        df = _frame("KBANK", [10.0, 11.0, 9.0])
        y = target_mod.build_target(df)
        assert np.isnan(y.iloc[0])

    def test_labels_compare_to_previous_day_only(self):
        df = _frame("KBANK", [10.0, 11.0, 9.0, 9.0])
        y = target_mod.build_target(df).tolist()
        assert np.isnan(y[0])
        assert y[1:] == [1.0, 0.0, 0.0]

    def test_symbols_do_not_contaminate_each_other(self):
        first = _frame("KBANK", [10.0, 11.0])
        second = _frame("ADVANC", [50.0, 49.0])
        first.index = [5, 6]
        second.index = [9, 10]
        combined = pd.concat([second, first])
        y = target_mod.build_target(combined)
        assert y.loc[6] == 1.0
        assert y.loc[10] == 0.0
        assert np.isnan(y.loc[5]) and np.isnan(y.loc[9])

    def test_index_alignment_survives_shuffled_input(self):
        df = _frame("KBANK", [10.0, 11.0, 12.0])
        shuffled = df.sample(frac=1.0, random_state=0)
        y = target_mod.build_target(shuffled)
        expected = (df["close"] > df["close"].shift(1)).astype(float)
        expected.iloc[0] = float("nan")
        pd.testing.assert_series_equal(y.sort_index(), expected.rename("target"), check_names=False)


def test_missing_columns_raise():
    with pytest.raises(ValueError):
        target_mod.build_target(pd.DataFrame({"close": [1.0]}))
