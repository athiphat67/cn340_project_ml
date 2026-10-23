from __future__ import annotations

import copy
import unittest

import numpy as np
import pandas as pd

from test_data import fixture
from src.task1.preopen_cnn.features import SequenceNormalizer, feature_frame, make_sequences, profile_indices, window_positions
from src.task1.preopen_v3.features import BALANCED_PROFILES


class FeatureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.config, cls.raw, cls.daily, cls.frame, cls.catalog, cls.packs = fixture()

    def test_exact_input_profiles_and_shared_warmup(self):
        self.assertEqual(len(self.catalog), 12)
        self.assertEqual([len(BALANCED_PROFILES[f"balanced{n}"]) for n in (8, 10, 12)], [8, 10, 12])
        for pack in self.packs.values():
            self.assertEqual(pack.ends[0], self.config["minimum_history"] + max(self.config["lookbacks"]) - 1)
            self.assertEqual(len(pack), 150 - pack.ends[0])

    def test_window_ends_at_previous_session_observations(self):
        pack = self.packs["ADVANC"]
        positions = window_positions(pack, [0], 10)[0]
        self.assertEqual(positions[-1], pack.ends[0])
        target = pack.target_dates[0]
        self.assertTrue((pack.frame.feature_date.iloc[positions] < target).all())
        self.assertLess(pack.frame.max_used_at.iloc[positions].max(), target.tz_localize("Asia/Bangkok"))

    def test_target_and_future_price_mutation_cannot_change_current_features(self):
        target = self.packs["ADVANC"].target_dates[20]
        changed = self.daily.copy()
        changed.loc[changed.trade_date >= target, ["open", "high", "low", "close", "volume"]] = 99999.
        actual, _ = feature_frame(changed, self.config)
        columns = ["symbol", "target_date", *BALANCED_PROFILES["balanced12"]]
        pd.testing.assert_frame_equal(self.frame.loc[self.frame.target_date <= target, columns].reset_index(drop=True),
                                      actual.loc[actual.target_date <= target, columns].reset_index(drop=True))

    def test_scalers_fit_unique_training_sessions_not_duplicated_windows(self):
        pack = self.packs["ADVANC"]
        train = np.arange(30)
        for scaling in ("none", "standard", "robust"):
            prep = SequenceNormalizer("balanced12", scaling, 10).fit(pack, train)
            positions = np.unique(window_positions(pack, train, 10))
            np.testing.assert_array_equal(prep.training_observation_positions, positions)
            values = pack.observations[np.ix_(positions, profile_indices(pack, "balanced12"))]
            selected = prep.selector.transform(prep.imputer.transform(values))
            if scaling == "standard":
                np.testing.assert_allclose(prep.scaler.mean_, selected.mean(axis=0))
            elif scaling == "robust":
                np.testing.assert_allclose(prep.scaler.center_, np.median(selected, axis=0))
            changed = copy.deepcopy(pack)
            changed.observations[pack.ends[train[-1]] + 1:] = 1e9
            again = SequenceNormalizer("balanced12", scaling, 10).fit(changed, train)
            np.testing.assert_allclose(prep.imputer.statistics_, again.imputer.statistics_)
            np.testing.assert_array_equal(prep.transform(pack, train), again.transform(pack, train))
            self.assertEqual(prep.transform(pack, train).shape, (len(train), len(prep.retained_columns), 10))

    def test_quarantine_does_not_bridge_missing_previous_session(self):
        raw = self.raw.copy()
        date = sorted(raw.trade_date.unique())[90]
        raw.loc[raw.trade_date == date, "high"] = 1.
        from src.task1.preopen_cnn.data import clean_daily
        daily, audit = clean_daily(raw, self.config, historical=True)
        frame, catalog = feature_frame(daily, self.config, sessions=audit["session_dates"])
        packs = make_sequences(daily, frame, catalog, self.config)
        next_day = sorted(raw.trade_date.unique())[91]
        self.assertNotIn(next_day, packs["ADVANC"].target_dates)

    def test_invalid_window_indices_are_rejected(self):
        pack = self.packs["ADVANC"]
        for indices in ([], [-1], [len(pack)]):
            with self.assertRaisesRegex(ValueError, "indices"):
                window_positions(pack, indices, 10)
