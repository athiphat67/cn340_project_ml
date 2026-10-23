import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd

from src.task1.preopen_cnn.data import sha256
from src.task1.preopen_spectrogram_v8 import audit, experiment as e
from src.task1.preopen_spectrogram_v8.data import load_minutes
from src.task1.preopen_spectrogram_v4.experiment import selected_predictions
from tests.task1.preopen_spectrogram_v7.test_pipeline import fixture as daily_fixture


def fixture(directory):
    _, daily, cleaning = daily_fixture()
    c = e.load_config()
    c.update(outer_splits=2, outer_test_size=10, inner_splits=2, inner_test_size=6, seeds=[340], clock_end='10:40:00')
    c['training'] = {**c['training'], 'device': 'cpu', 'max_epochs': 1, 'min_epochs': 1, 'patience': 1, 'early_stop_min_rows': 8}
    c['sanity'] = {**c['sanity'], 'epochs': 1}
    raw = directory/'daily.parquet'; daily.to_parquet(raw, index=False)
    c.update(daily_path=str(raw), daily_sha256=sha256(raw), minute_inputs=[])
    for symbol in c['symbols']:
        rows = []
        for row in daily.loc[daily.symbol.eq(symbol)].itertuples():
            ts = pd.date_range(row.trade_date.tz_localize(c['timezone'])+pd.Timedelta(c['clock_start']), periods=46, freq='min')
            close = row.close+.05*np.sin(np.arange(46))
            rows.append(pd.DataFrame({'timestamp': ts, 'open': close, 'high': close+.01, 'low': close-.01, 'close': close}))
        one = pd.concat(rows, ignore_index=True)
        five = one.groupby(one.timestamp.dt.floor('5min')).agg(open=('open', 'first'), high=('high', 'max'), low=('low', 'min'), close=('close', 'last')).reset_index()
        for minutes, frame in [(1, one), (5, five)]:
            frame['bar_end'] = frame.timestamp+pd.Timedelta(minutes=minutes)
            frame['trade_date'] = frame.timestamp.dt.date
            frame['symbol'] = symbol; frame['interval'] = f'{minutes}m'
            frame['source_timezone'] = None
            frame['timezone_verified'] = True; frame['session_verified'] = True; frame['is_complete'] = True
            # Invalid sealed price proves Arrow date filtering precedes price QA.
            sealed = frame.iloc[:1].copy()
            sealed['timestamp'] = pd.Timestamp(c['sealed_start'], tz=c['timezone'])+pd.Timedelta(c['clock_start'])
            sealed['bar_end'] = sealed.timestamp+pd.Timedelta(minutes=minutes)
            sealed['trade_date'] = pd.Timestamp(c['sealed_start']).date()
            sealed[['open', 'high', 'low', 'close']] = -999.
            path = directory/f'{symbol}_{minutes}m.parquet'
            pd.concat([frame, sealed], ignore_index=True).to_parquet(path, index=False)
            c['minute_inputs'].append({'symbol': symbol, 'interval': f'{minutes}m', 'path': str(path), 'sha256': sha256(path)})
    return c, daily, cleaning


class PipelineTests(unittest.TestCase):
    def test_partial_qualified_workflow_cannot_produce_primary_accuracy(self):
        frame = pd.DataFrame({'symbol': ['ADVANC', 'ADVANC'], 'fold': [0, 1], 'workflow': ['prior_m1', 'prior_m1']})
        choices = [{'fold': 0, 'selected': {'id': 'prior_m1'}}, {'fold': 1, 'selected': None}]
        self.assertTrue(selected_predictions(frame, 'ADVANC', choices).empty)

    def test_arrow_sealed_filter_aggregation_and_input_hash_guard(self):
        with tempfile.TemporaryDirectory() as directory:
            c, daily, _ = fixture(Path(directory))
            frames, evidence = load_minutes(c, daily)
            self.assertFalse(evidence['sealed_price_rows_loaded'])
            self.assertTrue(all((f.close > 0).all() for f in frames.values()))
            self.assertTrue(all(r['m5_is_derived_not_independent'] for r in evidence['reconciliation'].values()))
            bad = copy.deepcopy(c); bad['minute_inputs'][0]['sha256'] = '0'*64
            with self.assertRaisesRegex(ValueError, 'checksum'):
                load_minutes(bad, daily)

    def test_synthetic_full_pipeline_verification_and_resume_guard(self):
        def reference_stub(frame, config):
            return frame.loc[frame.workflow.eq('daily_control')].assign(workflow='v7_cb_focal_reference'), {'scope': 'Synthetic fixture only'}
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory); c, daily, cleaning = fixture(root)
            with patch.object(e, 'load_config', return_value=c), patch.object(e, 'load_daily', return_value=(daily, cleaning)), patch.object(audit, 'reference_rows', side_effect=reference_stub):
                result = e.run(output=root/'out')
                self.assertEqual(result['status'], 'PASS')
                self.assertEqual(result['candidate_searches_checked'], 18)
                self.assertEqual(result['inner_fits_checked'], 36)
                self.assertEqual(result['outer_fits_checked'], 12)
                self.assertEqual(len(result['final_transform_label_free_replays']), 6)
                manifest = json.loads((root/'out/manifest.json').read_text(encoding='utf-8'))
                self.assertFalse(manifest['submission_selected']); self.assertFalse(manifest['outer_scores_used_as_feedback'])
                predictions = pd.read_csv(root/'out/predictions.csv')
                self.assertEqual(len(predictions), len(manifest['metrics'])*20)
                with self.assertRaises(FileExistsError):
                    e.run(output=root/'out')
                with self.assertRaises(FileExistsError):
                    e.run(output=root/'out', resume=True)


if __name__ == '__main__':
    unittest.main()
