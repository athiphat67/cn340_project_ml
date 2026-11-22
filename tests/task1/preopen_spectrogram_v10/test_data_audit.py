import copy
import tempfile
import unittest
from pathlib import Path

import pandas as pd
import pyarrow as pa
import pyarrow.dataset as ds

from src.task1.preopen_spectrogram_v10.data_audit import audit_inputs, compare_old_frames, older_predicate
from src.task1.preopen_spectrogram_v10.experiment import load_config


class DataAuditTests(unittest.TestCase):
    def test_range_conflicts_unmatched_dates_and_flags_are_separate_from_admission(self):
        minute = pd.DataFrame({'trade_date': pd.to_datetime(['2019-01-02', '2019-01-03', '2019-01-04']),
            'high': [10., 12., 11.], 'low': [9., 9., 9.], 'source_timezone': [None]*3, 'timezone_verified': [True]*3})
        official = pd.DataFrame({'trade_date': pd.to_datetime(['2019-01-02', '2019-01-03']), 'high': [11., 11.], 'low': [8., 8.]})
        result = compare_old_frames(minute, official)
        self.assertEqual(result['price_range_conflict_dates'], ['2019-01-03'])
        self.assertEqual(result['unmatched_minute_dates'], ['2019-01-04'])
        self.assertEqual(result['source_timezone_non_null'], 0)
        self.assertEqual(result['provider_timezone_verified_flags'], 3)

    def test_arrow_predicate_excludes_recent_and_sealed_poison_before_pandas(self):
        table = pa.table({'trade_date': [pd.Timestamp('2019-01-02').date(), pd.Timestamp('2021-01-04').date(), pd.Timestamp('2026-06-12').date()],
                          'high': [10., -999., -999.]})
        dataset = ds.dataset(table)
        selected = dataset.to_table(filter=older_predicate(dataset, {'start': '2017-01-01', 'end_exclusive': '2021-01-04'})).to_pandas()
        self.assertEqual(selected.high.tolist(), [10.])

    def test_history_audit_cannot_be_expanded_into_development(self):
        c = load_config(); c['data_audit']['end_exclusive'] = '2026-06-12'
        with self.assertRaisesRegex(ValueError, 'cannot reach Development'):
            audit_inputs(c)

    def test_ambiguous_daily_dates_rejected(self):
        minute = pd.DataFrame({'trade_date': ['2019-01-02'], 'high': [10.], 'low': [9.], 'source_timezone': [None], 'timezone_verified': [True]})
        official = pd.DataFrame({'trade_date': ['2019-01-02']*2, 'high': [11.]*2, 'low': [8.]*2})
        with self.assertRaisesRegex(ValueError, 'Ambiguous'):
            compare_old_frames(minute, official)


if __name__ == '__main__':
    unittest.main()
