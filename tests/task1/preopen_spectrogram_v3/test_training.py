from __future__ import annotations

import copy
import unittest

import numpy as np
import pandas as pd
import torch

from src.task1.preopen_spectrogram.features import build_packs
from src.task1.preopen_spectrogram.model import train_network as old_train
from src.task1.preopen_spectrogram_v2.features import InputTransform
from src.task1.preopen_spectrogram_v2.model import fit_candidate as old_fit
from src.task1.preopen_spectrogram_v2.model import predict_probability as old_predict
from src.task1.preopen_spectrogram_v3.experiment import candidates, load_config
from src.task1.preopen_spectrogram_v3.training import fit_candidate, predict_probability, train_network


def make_fixture():
    c = load_config()
    c.update(outer_splits=2, outer_test_size=10, inner_splits=2, inner_test_size=8, seeds=[340], bootstrap_repeats=20)
    c['training'] = {**c['training'], 'device': 'cpu', 'max_epochs': 2, 'min_epochs': 1,
                     'patience': 1, 'early_stop_min_rows': 8}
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


class TrainingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c, cls.daily, cls.packs, cls.frames = make_fixture()

    def test_runtime_bitwise_matches_historical_control(self):
        spec = candidates(self.c)[0]
        x = np.random.default_rng(2).normal(size=(20, 3, 9, 12)).astype(np.float32)
        y = np.arange(20)%2
        for validation in [None, (x[-5:], y[-5:])]:
            old = old_train(x, y, spec, self.c, 340, 3, validation)
            new = train_network(x, y, spec, self.c, 340, 3, validation)
            self.assertEqual(old[1:], new[1:])
            for key, value in old[0].items():
                self.assertTrue(torch.equal(value, new[0][key]))

    def test_full_control_fit_and_prediction_match_legacy(self):
        pack = self.packs['extended']['ADVANC']
        indices = np.arange(90)
        spec = {**candidates(self.c)[0], 'learning_rate': self.c['training']['learning_rate']}
        old = old_fit(pack, indices, spec, self.c)
        new = fit_candidate(pack, indices, spec, self.c)
        self.assertEqual(old.diagnostics, new.diagnostics)
        for a, b in zip(old.states, new.states, strict=True):
            for key, value in a.items():
                self.assertTrue(torch.equal(value, b[key]))
        np.testing.assert_array_equal(old_predict(old, pack, [95, 96], self.c), predict_probability(new, pack, [95, 96], self.c))

    def test_future_and_volume_mutations_cannot_change_earlier_inputs(self):
        day = self.packs['extended']['ADVANC'].target_dates[55]
        changed = self.daily.copy()
        changed.loc[changed.trade_date >= day, ['open', 'high', 'low', 'close']] += 20.5
        changed['volume'] = 888888.
        _, frames, _ = build_packs(changed, self.c)
        names = self.c['feature_profiles']['price10']
        mask = frames['extended'].target_date <= day
        np.testing.assert_array_equal(frames['extended'].loc[mask, names], self.frames['extended'].loc[mask, names])

    def test_normalization_is_training_only_for_all_four_candidates(self):
        pack = self.packs['extended']['ADVANC']
        indices = np.arange(70)
        changed = copy.deepcopy(pack)
        changed.observations[pack.ends[indices[-1]]+1:] += 1e6
        for spec in candidates(self.c):
            a = InputTransform(spec, self.c).fit(pack, indices)
            b = InputTransform(spec, self.c).fit(changed, indices)
            np.testing.assert_array_equal(a.image_mean, b.image_mean)
            np.testing.assert_array_equal(a.image_std, b.image_std)
            np.testing.assert_array_equal(a.transform(pack, indices), b.transform(pack, indices))

    def test_both_heads_repeatable_and_label_free_inference(self):
        pack = self.packs['extended']['ADVANC']
        for spec in candidates(self.c)[::2]:
            a = fit_candidate(pack, np.arange(70), spec, self.c)
            b = fit_candidate(pack, np.arange(70), spec, self.c)
            targetless = copy.copy(pack); targetless.y = None
            p = predict_probability(a, targetless, [75, 76], self.c)
            np.testing.assert_array_equal(p, predict_probability(b, pack, [75, 76], self.c))
            self.assertTrue(np.isfinite(p).all())

    def test_nonchronological_or_missing_training_labels_rejected(self):
        pack = self.packs['extended']['ADVANC']
        spec = candidates(self.c)[0]
        with self.assertRaises(ValueError):
            fit_candidate(pack, np.array([3, 1, 2]), spec, self.c)
        targetless = copy.copy(pack); targetless.y = None
        with self.assertRaisesRegex(ValueError, 'labels'):
            fit_candidate(targetless, np.arange(60), spec, self.c)


if __name__ == '__main__':
    unittest.main()
