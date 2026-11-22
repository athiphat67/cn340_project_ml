from __future__ import annotations

import copy
import unittest

import numpy as np
import pandas as pd

from src.task1.preopen_cnn.features import window_positions
from src.task1.preopen_spectrogram.features import build_packs
from src.task1.preopen_spectrogram_v2.features import InputTransform as SingleTransform
from src.task1.preopen_spectrogram_v4.experiment import candidates, load_config
from src.task1.preopen_spectrogram_v4.features import InputTransform


def make_fixture():
    c = load_config()
    c.update(outer_splits=2, outer_test_size=10, inner_splits=2, inner_test_size=8, seeds=[340], bootstrap_repeats=20)
    c['training'] = {**c['training'], 'device': 'cpu', 'max_epochs': 2, 'min_epochs': 1, 'patience': 1, 'early_stop_min_rows': 8}
    c['diagnostics'] = {**c['diagnostics'], 'examples_per_class': 4, 'epochs': 2, 'minimum_training_accuracy': 0.}
    dates = pd.bdate_range('2016-08-25', periods=300)
    rng = np.random.default_rng(23)
    rows = []
    for symbol in c['symbols']:
        close = 142+np.cumsum(rng.choice([-.5, 0, .5], len(dates)))
        for i, day in enumerate(dates):
            op = close[max(0, i-1)]
            rows.append({'symbol': symbol, 'trade_date': day, 'source': 'yahoo_chart', 'interval': '1d',
                         'open': op, 'high': max(op, close[i])+.5, 'low': min(op, close[i])-.5,
                         'close': close[i], 'volume': float(rng.integers(1000, 99999)), 'is_complete': True,
                         'available_at': day.tz_localize('Asia/Bangkok')+pd.Timedelta('18:00:00')})
    daily = pd.DataFrame(rows)
    packs, frames, _ = build_packs(daily, c)
    return c, daily, packs, frames


class FeatureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c, cls.daily, cls.packs, cls.frames = make_fixture()

    def test_single_image_is_exact_historical_transform(self):
        p = self.packs['extended']['ADVANC']; train = np.arange(70)
        for s in candidates(self.c)[:3]:
            old = SingleTransform(s, self.c).fit(p, train)
            new = InputTransform(s, self.c).fit(p, train)
            np.testing.assert_array_equal(old.transform(p, [75, 76]), new.transform(p, [75, 76]))

    def test_multiscale_pack_and_training_statistics_match_each_resolution(self):
        p = self.packs['extended']['ADVANC']; idx = np.arange(70); spec = candidates(self.c)[-1]
        prep = InputTransform(spec, self.c).fit(p, idx)
        x = prep.transform(p, [75, 76]); channels = len(prep.retained_columns)*3
        self.assertEqual(x.shape, (2, channels, 9, 39))
        np.testing.assert_array_equal(x[:, :, :, :12], prep.transforms[0].transform(p, [75, 76]))
        np.testing.assert_array_equal(x[:, :, :5, 12:], prep.transforms[1].transform(p, [75, 76]))
        np.testing.assert_array_equal(x[:, :, 5:, 12:], 0)
        expected = np.unique(window_positions(p, idx, 60))
        for t in prep.transforms:
            np.testing.assert_array_equal(t.sequence.training_observation_positions, expected)

    def test_validation_rows_cannot_change_scalers_or_image_moments(self):
        p = self.packs['extended']['ADVANC']; idx = np.arange(70)
        changed = copy.deepcopy(p); changed.observations[p.ends[idx[-1]]+1:] += 1e6
        for spec in candidates(self.c):
            a, b = InputTransform(spec, self.c).fit(p, idx), InputTransform(spec, self.c).fit(changed, idx)
            for x, y in zip(a.transforms, b.transforms, strict=True):
                np.testing.assert_array_equal(x.image_mean, y.image_mean)
                np.testing.assert_array_equal(x.image_std, y.image_std)
            np.testing.assert_array_equal(a.transform(p, idx), b.transform(p, idx))

    def test_target_day_future_prices_and_volumes_do_not_change_inputs(self):
        target = self.packs['extended']['ADVANC'].target_dates[55]
        changed = self.daily.copy()
        changed.loc[changed.trade_date >= target, ['open', 'high', 'low', 'close']] += 20.5
        changed['volume'] = 777777.
        _, frames, _ = build_packs(changed, self.c)
        mask = frames['extended'].target_date <= target
        cols = self.c['feature_profiles']['price10']
        np.testing.assert_array_equal(frames['extended'].loc[mask, cols], self.frames['extended'].loc[mask, cols])


if __name__ == '__main__':
    unittest.main()
