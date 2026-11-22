import copy
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

from src.task1.preopen_spectrogram_v5.experiment import candidates, load_config
from src.task1.preopen_cnn.data import sha256
from src.task1.preopen_spectrogram_v5.features import build_packs, lag_summaries, load_minutes, summarize_minutes


def bars(date='2024-01-02'):
    stamps = pd.DatetimeIndex([f'{date} 10:00', f'{date} 10:01', f'{date} 14:45', f'{date} 14:46'], tz='Asia/Bangkok')
    return pd.DataFrame({'symbol': 'ADVANC', 'trade_date': pd.Timestamp(date), 'timestamp': stamps,
                         'bar_end': stamps+pd.Timedelta(minutes=1),
                         'open': [150., 150.25, 151., 151.25], 'close': [150.25, 150.5, 151.25, 151.5]})


class MinuteFeaturesTest(unittest.TestCase):
    def setUp(self):
        self.config = load_config()

    def test_observed_return(self):
        r = summarize_minutes(bars(), self.config).iloc[0]
        self.assertAlmostEqual(r.m1_observed_return, np.log(151.5/150.))

    def test_rv_does_not_bridge_lunch(self):
        r = summarize_minutes(bars(), self.config).iloc[0]
        expected = np.sqrt(np.log(150.5/150.25)**2+np.log(151.5/151.25)**2)
        self.assertAlmostEqual(r.m1_consecutive_rv, expected)

    def test_late_return_uses_clock_window(self):
        r = summarize_minutes(bars(), self.config).iloc[0]
        self.assertAlmostEqual(r.m1_late_return, np.log(151.5/151.))

    def test_integer_baht_parity_not_tick_parity(self):
        r = summarize_minutes(bars(), self.config).iloc[0]
        self.assertEqual(r.m1_odd_share, .5)

    def test_count_and_staleness(self):
        r = summarize_minutes(bars(), self.config).iloc[0]
        self.assertEqual(r.m1_observed_count, 4)
        self.assertEqual(r.m1_staleness_minutes, 58.)

    def test_exact_previous_session(self):
        summary = summarize_minutes(bars('2024-01-05'), self.config)
        dates = pd.to_datetime(['2024-01-05', '2024-01-08', '2024-01-09'])
        result = lag_summaries(summary, 'ADVANC', dates)
        self.assertTrue(np.isnan(result.iloc[0].m1_odd_share))
        self.assertEqual(result.iloc[1].m1_odd_share, .5)
        self.assertTrue(np.isnan(result.iloc[2].m1_odd_share))
        self.assertEqual(result.iloc[2].m1_observed_count, 0)

    def test_future_change_does_not_change_past(self):
        source = pd.concat([bars('2024-01-02'), bars('2024-01-03')], ignore_index=True)
        a = summarize_minutes(source, self.config)
        source.loc[source.trade_date.eq(pd.Timestamp('2024-01-03')), 'close'] += 10
        b = summarize_minutes(source, self.config)
        pd.testing.assert_frame_equal(a.iloc[:1], b.iloc[:1])

    def test_outside_window_refused(self):
        source = bars()
        source.loc[0, 'timestamp'] -= pd.Timedelta(minutes=1)
        with self.assertRaisesRegex(ValueError, 'outside'):
            summarize_minutes(source, self.config)

    def test_one_observation_is_not_a_path(self):
        self.assertTrue(summarize_minutes(bars().iloc[:1], self.config).empty)

    def test_no_adjacent_returns_missing_not_zero(self):
        result = summarize_minutes(bars().iloc[[0, 2]], self.config)
        self.assertTrue(np.isnan(result.iloc[0].m1_consecutive_rv))

    def test_candidates_are_prespecified_and_price_only(self):
        specs = candidates(self.config)
        self.assertEqual([len(s['columns']) for s in specs], [10, 10, 12])
        self.assertEqual([s['id'] for s in specs], ['daily10', 'hybrid10', 'hybrid12'])
        for s in specs:
            self.assertEqual(s['model_kind'], 'compact')
            self.assertEqual(s['history'], 'recent')
            self.assertFalse(any('volume' in n for n in s['columns']))
            self.assertEqual(s['lookback'], 60)

    def test_profiles_are_independent_objects(self):
        specs = candidates(self.config)
        reference = copy.deepcopy(self.config['daily_core'])
        specs[-1]['columns'].append('not_a_real_feature')
        self.assertEqual(self.config['daily_core'], reference)

    def test_minute_order_has_no_effect(self):
        a = summarize_minutes(bars(), self.config)
        b = summarize_minutes(bars().iloc[::-1], self.config)
        pd.testing.assert_frame_equal(a, b)

    def test_loader_excludes_poisoned_sealed_prices(self):
        source = pd.concat([bars('2024-01-02'), bars('2026-06-12')], ignore_index=True)
        source['interval'] = '1m'; source['source_timezone'] = None; source['is_complete'] = True
        source['high'] = source[['open', 'close']].max(axis=1)
        source['low'] = source[['open', 'close']].min(axis=1)
        source.loc[source.trade_date.eq(pd.Timestamp('2026-06-12')), 'open'] = -999
        daily = pd.DataFrame({'symbol': ['ADVANC'], 'trade_date': [pd.Timestamp('2024-01-02')], 'low': [149.], 'high': [153.]})
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)/'minutes.parquet'; source.to_parquet(path, index=False)
            c = {**self.config, 'minute_path': str(path), 'minute_sha256': sha256(path)}
            selected, audit = load_minutes(c, daily)
            self.assertEqual(len(selected), 4)
            self.assertFalse(audit['sealed_price_rows_loaded'])

    def test_loader_stops_on_daily_price_basis_mismatch(self):
        source = bars()
        source['interval'] = '1m'; source['source_timezone'] = None; source['is_complete'] = True
        source['high'] = source[['open', 'close']].max(axis=1)
        source['low'] = source[['open', 'close']].min(axis=1)
        daily = pd.DataFrame({'symbol': ['ADVANC'], 'trade_date': [pd.Timestamp('2024-01-02')], 'low': [152.], 'high': [153.]})
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)/'minutes.parquet'; source.to_parquet(path, index=False)
            c = {**self.config, 'minute_path': str(path), 'minute_sha256': sha256(path)}
            with self.assertRaisesRegex(ValueError, 'outside official'):
                load_minutes(c, daily)

    def test_full_builder_keeps_daily_cohort_and_shifts_minute_data(self):
        dates = pd.bdate_range('2021-01-04', periods=180)
        daily_rows, minute_rows = [], []
        for symbol in self.config['symbols']:
            for i, day in enumerate(dates):
                price = 150.+(i%7)*.25
                daily_rows.append({'symbol': symbol, 'trade_date': day, 'open': price, 'high': price+.5,
                                   'low': price-.5, 'close': price, 'volume': 1000., 'interval': '1d',
                                   'available_at': day.tz_localize('Asia/Bangkok')+pd.Timedelta(hours=18)})
                if i != 150:
                    minute_rows.append(bars(str(day.date())).assign(symbol=symbol))
        packs, _, _ = build_packs(pd.DataFrame(daily_rows), self.config, dates, pd.concat(minute_rows))
        for pack in packs['recent'].values():
            self.assertEqual(len(pack), 61)
            used = pack.frame.m1_used_bar_end
            self.assertTrue((used.dropna().dt.tz_localize(None).dt.normalize().to_numpy()
                             < pack.frame.loc[used.notna(), 'target_date'].to_numpy()).all())
            row = pack.frame.loc[pack.frame.target_date.eq(dates[151])].iloc[0]
            self.assertTrue(np.isnan(row.m1_odd_share))
            self.assertEqual(row.m1_observed_count, 0.)


if __name__ == '__main__':
    unittest.main()
