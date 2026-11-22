from __future__ import annotations

import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd

from test_training import make_fixture
from src.task1.preopen_cnn.data import sha256
from src.task1.preopen_spectrogram_v3 import audit, experiment as e


class PipelineTests(unittest.TestCase):
    def test_four_fixed_candidates_and_inner_tie_order(self):
        c = e.load_config()
        specs = e.candidates(c)
        self.assertEqual([s['id'] for s in specs], ['N16_original', 'N8_original', 'N16_frequency_bands', 'N8_frequency_bands'])
        self.assertEqual(len({tuple(s['columns']) for s in specs}), 1)
        self.assertEqual(len(specs[0]['columns']), 10)
        self.assertEqual(c['histories'], {'extended': '2016-08-25'})
        self.assertEqual((c['threshold'], c['goal_accuracy']), (.5, .6))
        scores = [{'accuracy': .5, 'balanced_accuracy': .5, 'order': i} for i in range(4)]
        self.assertEqual(max(scores, key=e.rank)['order'], 0)

    def test_unapproved_control_settings_rejected(self):
        overrides = json.loads(e.CONFIG_PATH.read_text(encoding='utf-8'))
        overrides['fixed_normalization'] = 'robust'
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)/'config.json'
            e.checkpoint(path, overrides)
            with self.assertRaisesRegex(ValueError, 'Unapproved'):
                e.load_config(path)

    def test_cached_inner_selection_replays_and_checks_order(self):
        c, _, packs, _ = make_fixture()
        pack = packs['extended']['ADVANC']; indices = np.arange(90)
        specs = e.candidates(c)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)/'search.json'
            chosen, rows = e.select(pack, indices, specs[:1], c, path, 'synthetic')
            with patch.object(e, 'fit_candidate', side_effect=AssertionError('cache not used')):
                self.assertEqual(e.select(pack, indices, specs[:1], c, path, 'cached'), (chosen, rows))
            with self.assertRaisesRegex(ValueError, 'prefix'):
                e.select(pack, np.arange(91), specs[:1], c, path, 'bad')
            with self.assertRaisesRegex(ValueError, 'order'):
                e.select(pack, indices, specs[1:2], c, path, 'bad')

    def test_intraday_inventory_never_admits_data(self):
        report = audit.intraday_inventory(e.load_config())
        self.assertTrue(all(not r['admitted_to_training'] for r in report['items']))
        self.assertIn('NOT_ADMITTED', report['decision'])

    def test_synthetic_end_to_end_verification_and_resume_guards(self):
        c, daily, _, _ = make_fixture()

        def previous_stub(frame, config):
            rows = [frame.loc[frame.workflow.eq('selected')].assign(workflow=name) for name in config['previous_runs']]
            return pd.concat(rows, ignore_index=True), {'scope': 'Synthetic fixture only'}

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory); raw = path/'daily.parquet'
            daily.drop(columns='available_at').to_parquet(raw, index=False)
            c.update(daily_path=str(raw), daily_sha256=sha256(raw))
            with patch.object(e, 'load_config', return_value=c), patch.object(audit, 'previous_predictions', side_effect=previous_stub):
                metadata = e.run(output=path/'run')
                report = json.loads((path/'run/verification.json').read_text(encoding='utf-8'))
                self.assertEqual(report['status'], 'PASS')
                self.assertEqual(report['candidate_records'], 24)
                self.assertEqual(report['inner_fits_checked'], 48)
                self.assertEqual(report['metric_rows_recomputed'], 20)
                self.assertEqual(report['prediction_rows'], 400)
                self.assertFalse(metadata['outer_scores_used_as_feedback'])
                self.assertFalse(metadata['test_prices_loaded_or_scored_by_this_experiment'])
                with self.assertRaises(FileExistsError):
                    e.run(output=path/'run')
                with self.assertRaises(FileExistsError):
                    e.run(output=path/'run', resume=True)
                changed = copy.deepcopy(c); changed['frequency_bands'] = 4
                with patch.object(e, 'load_config', return_value=changed), self.assertRaisesRegex(ValueError, 'identical'):
                    e.run(output=path/'run', resume=True)
                frame = pd.read_csv(path/'run/predictions.csv')
                with self.assertRaisesRegex(ValueError, 'Incomplete'):
                    audit.comparisons(frame.loc[frame.symbol.eq('ADVANC')].iloc[1:], c)


if __name__ == '__main__':
    unittest.main()
