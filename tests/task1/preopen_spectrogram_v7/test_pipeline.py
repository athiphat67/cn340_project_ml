import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd

from src.task1.preopen_cnn.data import sha256
from src.task1.preopen_spectrogram_v7 import audit, experiment as e


def fixture():
    config = e.load_config()
    config.update(outer_splits=2, outer_test_size=10, inner_splits=2, inner_test_size=6, seeds=[340])
    config['training'] = {**config['training'], 'device': 'cpu', 'max_epochs': 1, 'min_epochs': 1,
                          'patience': 1, 'early_stop_min_rows': 8}
    config['sanity'] = {**config['sanity'], 'epochs': 1}
    dates = pd.bdate_range('2021-01-04', periods=200)
    rows = []
    for symbol in config['symbols']:
        for i, date in enumerate(dates):
            close = 150.+(i % 8)*.25; opened = 150.+((i-1) % 8)*.25
            rows.append({'symbol': symbol, 'trade_date': date, 'source': 'setsmart_eod', 'interval': '1d',
                         'open': opened, 'high': max(close, opened)+.5, 'low': min(close, opened)-.5,
                         'close': close, 'volume': 1000., 'is_complete': True,
                         'available_at': date.tz_localize('Asia/Bangkok')+pd.Timedelta(hours=18)})
    return config, pd.DataFrame(rows), {'session_dates': list(dates.strftime('%Y-%m-%d'))}


class PipelineTests(unittest.TestCase):
    def test_synthetic_complete_run_verification_and_completed_guard(self):
        c, daily, cleaning = fixture()
        def reference_stub(frame, config):
            return frame.loc[frame.workflow.eq('bce_control')].assign(workflow='v5_daily_bce'), {'scope': 'Synthetic fixture only'}
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory); raw = root/'daily.parquet'; daily.to_parquet(raw, index=False)
            c.update(daily_path=str(raw), daily_sha256=sha256(raw))
            with patch.object(e, 'load_config', return_value=c), patch.object(e, 'load_daily', return_value=(daily, cleaning)), patch.object(audit, 'reference_rows', side_effect=reference_stub):
                result = e.run(output=root/'out')
                self.assertEqual(result['status'], 'PASS')
                self.assertEqual(result['candidate_searches_checked'], 24)
                self.assertEqual(result['inner_fits_checked'], 48)
                self.assertEqual(result['outer_fits_checked'], 16)
                self.assertEqual(len(result['final_transform_label_free_replays']), 8)
                self.assertFalse(result['minute_data_admitted'])
                manifest = json.loads((root/'out/manifest.json').read_text(encoding='utf-8'))
                predictions = pd.read_csv(root/'out/predictions.csv')
                self.assertEqual(len(predictions), len(manifest['metrics'])*20)
                self.assertFalse(manifest['outer_scores_used_as_feedback'])
                with self.assertRaises(FileExistsError):
                    e.run(output=root/'out')
                with self.assertRaises(FileExistsError):
                    e.run(output=root/'out', resume=True)

    def test_configuration_has_no_source_admission_change(self):
        c = e.load_config()
        self.assertEqual(c['target_definition'], 'floor(raw_official_close_in_baht) % 2')
        self.assertEqual(c['deadline_exclusive'], '08:30:00')
        self.assertEqual(c['sealed_start'], '2026-06-12')
        self.assertFalse(c['minute_data_admitted'])
        self.assertEqual((c['outer_splits'], c['outer_test_size'], c['inner_splits'], c['inner_test_size']), (4, 100, 2, 60))
        self.assertEqual(c['threshold'], .5)


if __name__ == '__main__':
    unittest.main()
