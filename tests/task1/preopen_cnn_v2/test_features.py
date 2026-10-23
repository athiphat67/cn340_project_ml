from __future__ import annotations

import copy
import unittest

import numpy as np
import pandas as pd

from src.task1.preopen_cnn.data import clean_daily
from src.task1.preopen_cnn.features import window_positions
from src.task1.preopen_cnn_v2.experiment import load_config
from src.task1.preopen_cnn_v2.features import (SequenceNormalizer, feature_frame, make_sequences,
                                             projected_odd_probability)


def fixture():
    config = load_config()
    config = {**config, "feature_profiles": {key: config["feature_profiles"][key] for key in ("original8", "boundary10")},
              "normalizations": ["standard"], "lookbacks": [5, 60], "seeds": [340],
              "matched_reference": {"profile": "boundary10", "normalization": "standard", "lookback": 5},
              "baseline_lookback": 5, "baselines": [{"name": "logistic", "C": .1, "max_iter": 2000}],
              "outer_splits": 2, "outer_test_size": 8, "inner_splits": 2, "inner_test_size": 8,
              "bootstrap_repeats": 20, "context_evidence": [],
              "training": {**config["training"], "device": "cpu", "cpu_threads": 1,
                           "max_epochs": 3, "min_epochs": 2, "patience": 2, "early_stop_min_rows": 6}}
    rows = []
    for offset, symbol in enumerate(config["symbols"]):
        for i, date in enumerate(pd.bdate_range("2024-01-02", periods=240)):
            close = 150 + .5 * ((3 * i + i // 9 + offset) % 19)
            rows.append({"symbol": symbol, "trade_date": date, "source": config["daily_source"], "interval": "1d",
                         "open": close - .5 * (i % 2), "high": close + .5 * (1 + i % 4),
                         "low": close - 1, "close": close, "volume": 1000 + (i % 11) * 100 + offset * 250,
                         "is_complete": True})
    raw = pd.DataFrame(rows)
    daily, audit = clean_daily(raw, config, historical=True)
    frame, catalog = feature_frame(daily, config, sessions=audit["session_dates"])
    packs = make_sequences(daily, frame, catalog, config)
    return config, raw, daily, audit, frame, catalog, packs


class FeatureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.config, cls.raw, cls.daily, cls.audit, cls.frame, cls.catalog, cls.packs = fixture()

    def test_historical_move_scenarios_and_minimum(self):
        # 150.5 + [0,.5,1,1.5] -> Even, Odd, Odd, Even; beta(1,1).
        self.assertEqual(projected_odd_probability(150.5, [0, .5, 1, 1.5], minimum=4, beta=1), .5)
        self.assertTrue(np.isnan(projected_odd_probability(150.5, [np.nan, .5], minimum=2, beta=1)))

    def test_exact_formula_and_one_session_shift(self):
        symbol = self.config["symbols"][0]
        daily = self.daily.loc[self.daily.symbol == symbol].set_index("trade_date")
        row = self.frame.loc[self.frame.symbol == symbol].iloc[100]
        previous = daily.iloc[99]
        self.assertEqual(row.previous_move_baht, daily.close.iloc[99] - daily.close.iloc[98])
        self.assertAlmostEqual(row.boundary_up_atr20, (np.floor(previous.close) + 1 - previous.close) / row.atr_baht_20)
        self.assertAlmostEqual(row.boundary_down_atr20, (previous.close - np.floor(previous.close)) / row.atr_baht_20)
        expected = projected_odd_probability(previous.close, daily.close.diff().iloc[40:100], minimum=60, beta=1)
        self.assertEqual(row.empirical_odd_probability60, expected)

    def test_target_and_future_prices_cannot_change_current_features(self):
        date = self.frame.target_date.sort_values().unique()[170]
        changed = self.daily.copy()
        # An even-baht shift leaves two-baht phase unchanged and could hide a
        # missing shift in a phase feature. Change the fractional phase too.
        changed.loc[changed.trade_date >= date, ["open", "high", "low", "close"]] += 20.5
        changed.loc[changed.trade_date >= date, "volume"] *= 100
        actual, _ = feature_frame(changed, self.config, sessions=self.audit["session_dates"])
        columns = [row["feature"] for row in self.catalog]
        np.testing.assert_allclose(self.frame.loc[self.frame.target_date <= date, columns],
                                   actual.loc[actual.target_date <= date, columns], equal_nan=True)

    def test_missing_session_is_not_filled_or_bridged(self):
        day = self.daily.trade_date.sort_values().unique()[90]
        changed = self.daily.loc[~((self.daily.symbol == self.config["symbols"][0]) & (self.daily.trade_date == day))]
        actual, _ = feature_frame(changed, self.config, sessions=self.audit["session_dates"])
        next_day = self.daily.trade_date.sort_values().unique()[91]
        row = actual.loc[(actual.symbol == self.config["symbols"][0]) & (actual.target_date == next_day)].iloc[0]
        self.assertTrue(np.isnan(row.previous_move_baht))
        self.assertTrue(np.isnan(row.empirical_odd_probability60))

    def test_train_only_unique_rows_and_tensor_shape(self):
        pack = self.packs[self.config["symbols"][0]]
        indices = np.arange(35)
        columns = self.config["feature_profiles"]["boundary10"]
        prep = SequenceNormalizer(columns, "standard", 5).fit(pack, indices)
        positions = np.unique(window_positions(pack, indices, 5))
        np.testing.assert_array_equal(prep.training_observation_positions, positions)
        vals = pack.observations[np.ix_(positions, prep.column_indices)]
        np.testing.assert_allclose(prep.pipeline.named_steps["imputer"].statistics_, np.nanmedian(vals, axis=0))
        imputed = prep.pipeline.named_steps["imputer"].transform(vals)
        selected = prep.pipeline.named_steps["selector"].transform(imputed)
        np.testing.assert_allclose(prep.pipeline.named_steps["scaler"].mean_, selected.mean(axis=0))
        changed = copy.deepcopy(pack)
        changed.observations[positions.max() + 1:] = 1e9
        new = SequenceNormalizer(columns, "standard", 5).fit(changed, indices)
        np.testing.assert_allclose(new.pipeline.named_steps["scaler"].mean_, prep.pipeline.named_steps["scaler"].mean_)
        tensor = prep.transform(pack, [35, 36])
        self.assertEqual(tensor.shape, (2, len(prep.retained_columns), 5))
        self.assertTrue(np.isfinite(tensor).all())

    def test_reject_duplicate_negative_and_empty_training_indices(self):
        pack = next(iter(self.packs.values()))
        for indices in ([], [0, 0], [2, 1], [-1, 1]):
            with self.assertRaises(ValueError):
                SequenceNormalizer(self.config["feature_profiles"]["original8"], "standard", 5).fit(pack, indices)

    def test_all_normalizations_are_finite_and_train_only(self):
        pack = next(iter(self.packs.values()))
        for normalization in ("none", "standard", "robust"):
            prep = SequenceNormalizer(self.config["feature_profiles"]["boundary10"], normalization, 60).fit(pack, np.arange(50))
            self.assertTrue(np.isfinite(prep.transform(pack, [50])).all())
