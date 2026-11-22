import unittest

import numpy as np
import pandas as pd

from src.task1.contracts import FeatureSettings
from src.task1.features import build_daily_features
from src.task1.target import add_close_tick_parity


def make_price_history(rows: int = 100) -> pd.DataFrame:
    records = []
    for index, trade_date in enumerate(pd.date_range("2020-01-01", periods=rows)):
        close = 50.0 + (index % 20) * 0.25
        records.append(
            {
                "symbol": "KBANK",
                "trade_date": trade_date,
                "open": close - 0.25,
                "high": close + 0.50,
                "low": close - 0.50,
                "close": close,
                "volume": 100_000 + index * 100,
            }
        )
    return pd.DataFrame(records)


class DailyFeatureTests(unittest.TestCase):
    def setUp(self):
        self.settings = FeatureSettings(
            return_lags=(1, 2, 5), rolling_windows=(3, 5, 20)
        )

    def test_all_features_for_date_t_ignore_date_t_and_future_market_values(self):
        source = make_price_history()
        target_date = source.loc[70, "trade_date"]
        original = build_daily_features(
            add_close_tick_parity(source), self.settings
        )

        changed = source.copy()
        future_mask = changed["trade_date"] >= target_date
        offsets = np.arange(int(future_mask.sum()), dtype=float)
        changed.loc[future_mask, "close"] = 75.0 + (offsets % 10) * 0.25
        changed.loc[future_mask, "open"] = changed.loc[future_mask, "close"] - 0.25
        changed.loc[future_mask, "high"] = changed.loc[future_mask, "close"] + 0.50
        changed.loc[future_mask, "low"] = changed.loc[future_mask, "close"] - 0.50
        changed.loc[future_mask, "volume"] *= 10
        rebuilt = build_daily_features(add_close_tick_parity(changed), self.settings)

        original_row = original.frame[original.frame["trade_date"] == target_date]
        rebuilt_row = rebuilt.frame[rebuilt.frame["trade_date"] == target_date]
        np.testing.assert_allclose(
            original_row.loc[:, original.feature_columns].to_numpy(),
            rebuilt_row.loc[:, rebuilt.feature_columns].to_numpy(),
            rtol=0,
            atol=0,
        )

    def test_prior_day_change_is_visible_to_date_t(self):
        source = make_price_history()
        target_date = source.loc[70, "trade_date"]
        original = build_daily_features(add_close_tick_parity(source), self.settings)

        changed = source.copy()
        changed.loc[69, ["open", "high", "low", "close"]] = [60.0, 61.0, 59.0, 60.0]
        rebuilt = build_daily_features(add_close_tick_parity(changed), self.settings)

        original_value = original.frame.loc[
            original.frame["trade_date"] == target_date, "previous_close"
        ].item()
        rebuilt_value = rebuilt.frame.loc[
            rebuilt.frame["trade_date"] == target_date, "previous_close"
        ].item()
        self.assertNotEqual(original_value, rebuilt_value)

    def test_drops_only_warmup_rows_and_returns_finite_features(self):
        result = build_daily_features(
            add_close_tick_parity(make_price_history()), self.settings
        )
        self.assertGreater(result.dropped_warmup_rows, 0)
        self.assertGreater(len(result.frame), 0)
        self.assertTrue(
            np.isfinite(result.frame.loc[:, result.feature_columns].to_numpy()).all()
        )
        self.assertNotIn("target", result.feature_columns)

    def test_parity_history_features_use_only_dates_before_the_target(self):
        settings = FeatureSettings(
            return_lags=(1,),
            rolling_windows=(3,),
            parity_windows=(3, 5),
        )
        source = make_price_history()
        target_date = source.loc[70, "trade_date"]
        original = build_daily_features(
            add_close_tick_parity(source), settings
        )

        changed = source.copy()
        future_mask = changed["trade_date"] >= target_date
        changed.loc[future_mask, "close"] = 75.0
        changed.loc[future_mask, "open"] = 74.75
        changed.loc[future_mask, "high"] = 75.50
        changed.loc[future_mask, "low"] = 74.50
        rebuilt = build_daily_features(add_close_tick_parity(changed), settings)

        parity_columns = tuple(
            column
            for column in original.feature_columns
            if "tick" in column
        )
        self.assertEqual(
            parity_columns,
            (
                "previous_tick_parity",
                "previous_tick_change_parity",
                "odd_tick_ratio_3",
                "tick_switch_ratio_3",
                "odd_tick_ratio_5",
                "tick_switch_ratio_5",
            ),
        )
        original_row = original.frame[original.frame["trade_date"] == target_date]
        rebuilt_row = rebuilt.frame[rebuilt.frame["trade_date"] == target_date]
        np.testing.assert_allclose(
            original_row.loc[:, parity_columns].to_numpy(),
            rebuilt_row.loc[:, parity_columns].to_numpy(),
            rtol=0,
            atol=0,
        )

        prior_changed = source.copy()
        prior_changed.loc[69, ["open", "high", "low", "close"]] = [
            59.5,
            60.5,
            59.0,
            60.0,
        ]
        prior_rebuilt = build_daily_features(
            add_close_tick_parity(prior_changed), settings
        )
        original_parity = original_row["previous_tick_parity"].item()
        rebuilt_parity = prior_rebuilt.frame.loc[
            prior_rebuilt.frame["trade_date"] == target_date,
            "previous_tick_parity",
        ].item()
        self.assertNotEqual(original_parity, rebuilt_parity)


if __name__ == "__main__":
    unittest.main()
