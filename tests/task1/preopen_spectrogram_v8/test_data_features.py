import copy
import unittest

import numpy as np
import pandas as pd

from src.task1.preopen_cnn.features import SequenceData
from src.task1.preopen_spectrogram_v8.data import attach_minutes, day_signals
from src.task1.preopen_spectrogram_v8.experiment import candidates, load_config
from src.task1.preopen_spectrogram_v8.features import MinuteTransform, moments, spectrum


def signal_pack():
    c = load_config(); c['clock_end'] = '10:40:00'
    specs = candidates(c); rng = np.random.default_rng(340)
    dates = pd.bdate_range('2021-01-04', periods=200)
    columns = specs[0]['columns']; observations = rng.normal(size=(200, len(columns)))
    frame = pd.DataFrame(observations, columns=columns)
    frame['feature_date'] = dates-pd.Timedelta(days=1)
    p = SequenceData('ADVANC', frame, observations, np.arange(59, 200), dates[59:],
                     np.tile([0, 0, 1], 47), np.zeros(141), columns)
    p.minute_source_dates = p.target_dates-pd.Timedelta(days=1)
    p.minute = {}
    for scale in specs[-1]['minute_scales']:
        v = rng.normal(size=(len(p), 4, scale['slots'])).astype(np.float32)
        mask = np.ones((len(p), scale['slots']), dtype=bool); mask[:, 0] = False
        v[:, :, 0] = 0
        p.minute[scale['interval']] = (v, mask)
    return c, specs, p


class DataFeatureTests(unittest.TestCase):
    def test_contract_unchanged_and_provisional_explicit(self):
        c = load_config()
        self.assertEqual(c['target_definition'], 'floor(raw_official_close_in_baht) % 2')
        self.assertEqual((c['deadline_exclusive'], c['sealed_start'], c['threshold']), ('08:30:00', '2026-06-12', .5))
        self.assertEqual((c['outer_splits'], c['outer_test_size'], c['inner_splits'], c['inner_test_size']), (4, 100, 2, 60))
        self.assertIn('NOT_INDEPENDENTLY_VERIFIED', c['timezone_status'])
        self.assertEqual([s['id'] for s in candidates(c)], c['candidate_ids'])

    def test_clock_gap_invalidates_return_and_fft_without_compression(self):
        c = load_config(); c['clock_end'] = '10:20:00'; scale = c['minute_scales'][0]
        ts = pd.date_range('2021-01-04 09:55', periods=26, freq='min', tz=c['timezone']).delete(10)
        day = pd.DataFrame({'timestamp': ts, 'close': np.arange(25)*.01+150, 'high': np.arange(25)*.01+150.1, 'low': np.arange(25)*.01+149.9})
        x, mask = day_signals(day, c, scale)
        self.assertEqual(x.shape, (4, 26)); self.assertFalse(mask[10]); self.assertFalse(mask[11]); self.assertTrue(mask[12])
        image, support = spectrum(x[None], mask[None], scale)
        self.assertEqual(image.shape, (1, 12, 5, 10))
        self.assertFalse(support[0, 2:6].any())
        self.assertTrue((image[..., ~support[0]] == 0).all())

    def test_m5_partial_is_retained_but_not_full_spectral_support(self):
        c = load_config(); c['clock_end'] = '10:20:00'
        ts = pd.date_range('2021-01-04 09:55', periods=6, freq='5min', tz=c['timezone'])
        day = pd.DataFrame({'timestamp': ts, 'close': 150., 'high': 150.25, 'low': 149.75, 'observed_m1_count': [5, 5, 3, 5, 5, 5]})
        x, mask = day_signals(day, c, c['minute_scales'][1])
        np.testing.assert_array_equal(mask, [False, True, False, False, True, True])
        self.assertEqual(len(day), 6); self.assertTrue((x[:, ~mask] == 0).all())

    def test_position_period_two_baht_and_no_rounding(self):
        c = load_config(); c['clock_end'] = '09:59:00'
        day = pd.DataFrame({'timestamp': pd.date_range('2021-01-04 09:55', periods=5, freq='min', tz=c['timezone']),
                            'close': [149., 150.25, 151.25, 152.25, 506.], 'high': [149., 150.25, 151.25, 152.25, 506.], 'low': [149., 150.25, 151.25, 152.25, 506.]})
        x, _ = day_signals(day, c, c['minute_scales'][0])
        np.testing.assert_allclose(x[2:, 1], -x[2:, 2], atol=1e-7)
        np.testing.assert_array_equal(x[2:, 1], x[2:, 3])

    def test_valid_only_moments_ignore_masked_values(self):
        v = np.array([[[1., 3., 999.], [2., 4., -999.]]]); mask = np.array([[True, True, False]])
        mean, std = moments(v, mask, 1e-6)
        np.testing.assert_array_equal(mean.ravel(), [2., 3.]); np.testing.assert_array_equal(std.ravel(), [1., 1.])

    def test_train_only_normalization_future_poison_and_empty_day(self):
        c, specs, p = signal_pack(); train = np.arange(60)
        a = MinuteTransform(specs[-1], c).fit(p, train)
        q = copy.deepcopy(p)
        for values, _ in q.minute.values():
            values[60:] = 1e6
        b = MinuteTransform(specs[-1], c).fit(q, train)
        for ap, bp in zip(a.parameters, b.parameters, strict=True):
            for av, bv in zip(ap, bp, strict=True):
                np.testing.assert_array_equal(av, bv)
        for values, mask in q.minute.values():
            values[70] = 1e6; mask[70] = False
        image = a.transform(q, np.array([70]))
        self.assertTrue((image == 0).all()); self.assertEqual(len(q), len(p))

    def test_previous_session_join_no_target_day_data_and_no_session_bridge(self):
        c, _, p = signal_pack(); p.frame['feature_date'] = p.frame.feature_date.astype('datetime64[ns]')
        date = p.minute_source_dates[0]
        frames = {}
        for scale in c['minute_scales']:
            ts = pd.date_range(date.tz_localize(c['timezone'])+pd.Timedelta(c['clock_start']),
                               date.tz_localize(c['timezone'])+pd.Timedelta(c['clock_end']), freq=f'{scale["minutes"]}min')
            f = pd.DataFrame({'timestamp': ts, 'bar_end': ts+pd.Timedelta(minutes=scale['minutes']),
                               'trade_date': date, 'close': 150., 'high': 150.25, 'low': 149.75, 'observed_m1_count': 5})
            frames[('ADVANC', scale['interval'])] = f
        packs, _ = attach_minutes({'recent': {'ADVANC': p}}, frames, c)
        before = packs['recent']['ADVANC'].minute['1m'][0][0].copy()
        for key, f in list(frames.items()):
            future = f.copy(); future['timestamp'] += pd.Timedelta(days=1); future['bar_end'] += pd.Timedelta(days=1)
            future['trade_date'] += pd.Timedelta(days=1); future['close'] = 999.
            frames[key] = pd.concat([f, future], ignore_index=True)
        attach_minutes({'recent': {'ADVANC': p}}, frames, c)
        np.testing.assert_array_equal(before, p.minute['1m'][0][0])
        # No data for a later previous session: all masked, not borrowed from the last available date.
        self.assertFalse(p.minute['1m'][1][-1].any())

    def test_out_of_grid_is_not_silently_dropped(self):
        c = load_config(); day = pd.DataFrame({'timestamp': pd.DatetimeIndex(['2021-01-04 09:54'], tz=c['timezone']), 'close': [150.], 'high': [150.], 'low': [150.]})
        with self.assertRaisesRegex(ValueError, 'clock grid'):
            day_signals(day, c, c['minute_scales'][0])

    def test_same_day_minute_join_is_rejected_before_features(self):
        c, _, p = signal_pack()
        p.frame.loc[p.ends, 'feature_date'] = p.target_dates
        with self.assertRaisesRegex(ValueError, 'Same-day/future'):
            attach_minutes({'recent': {'ADVANC': p}}, {}, c)


if __name__ == '__main__':
    unittest.main()
