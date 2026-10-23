from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd

from test_features import make_fixture
from src.task1.preopen_cnn.data import sha256
from src.task1.preopen_v3.evaluate import metrics
from src.task1.preopen_spectrogram_v4 import audit, experiment as e


class PipelineTests(unittest.TestCase):
    def test_frozen_four_candidates_keep_ten_features_and_threshold(self):
        c = e.load_config(); specs = e.candidates(c)
        self.assertEqual([s['id'] for s in specs], ['control_N16', 'compact_N16', 'compact_N8', 'compact_multiscale'])
        self.assertEqual(len({tuple(s['columns']) for s in specs}), 1)
        self.assertEqual(len(specs[0]['columns']), 10)
        self.assertEqual((c['threshold'], c['goal_accuracy']), (.5, .6))

    def test_gate_rejects_constant_even_when_accuracy_is_high(self):
        c = e.load_config(); truth = np.array([0]*8+[1]*2)
        score = metrics(truth, np.zeros(10), .5)
        self.assertEqual(score['accuracy'], .8)
        self.assertFalse(e.eligibility(score, .7, c)['eligible'])
        score = metrics([0, 0, 1, 1], [.1, .2, .8, .9], .5)
        self.assertTrue(e.eligibility(score, .5, c)['eligible'])
        self.assertFalse(e.eligibility(score, 1., c)['eligible'])
        self.assertFalse(e.eligibility(metrics([0, 0, 0], [.1, .2, .3], .5), .5, c)['eligible'])

    def test_no_qualified_means_none_not_fallback(self):
        row = {'candidate': {'id': 'constant'}, 'accuracy': .8, 'balanced_accuracy': .5, 'order': 0,
               'eligibility': {'eligible': False}}
        self.assertIsNone(e.choose([row]))
        good = {**row, 'candidate': {'id': 'good'}, 'eligibility': {'eligible': True}}
        self.assertEqual(e.choose([row, good]), {'id': 'good'})

    def test_no_primary_scoring_on_only_passing_folds(self):
        frame = pd.DataFrame([{'symbol': 'ADVANC', 'fold': i, 'workflow': 'a', 'target_date': f'2025-01-0{i+1}',
                               'target': 0, 'probability_odd': .2} for i in range(2)])
        selections = [{'fold': 0, 'selected': {'id': 'a'}}, {'fold': 1, 'selected': None}]
        self.assertTrue(e.selected_predictions(frame, 'ADVANC', selections).empty)
        selections[1]['selected'] = {'id': 'a'}
        self.assertEqual(len(e.selected_predictions(frame, 'ADVANC', selections)), 2)

    def test_cached_search_does_not_refit_or_accept_changed_prefix(self):
        c, _, packs, _ = make_fixture(); p = packs['extended']['ADVANC']; train = np.arange(90)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)/'search.json'; specs = e.candidates(c)[:1]
            chosen, rows = e.select(p, train, specs, c, path, 'synthetic')
            with patch.object(e, 'fit_candidate', side_effect=AssertionError('cache not used')):
                self.assertEqual(e.select(p, train, specs, c, path, 'cached'), (chosen, rows))
            with self.assertRaisesRegex(ValueError, 'prefix'):
                e.select(p, np.arange(91), specs, c, path, 'bad')

    def test_synthetic_full_pipeline_verification_and_completed_run_guard(self):
        c, daily, _, _ = make_fixture()

        def previous_stub(frame, config):
            rows = [frame.loc[frame.workflow.eq('control_N16')].assign(workflow=name) for name in config['previous_runs']]
            return pd.concat(rows, ignore_index=True), {'scope': 'Synthetic fixture only'}

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory); raw = path/'daily.parquet'
            daily.drop(columns='available_at').to_parquet(raw, index=False)
            c.update(daily_path=str(raw), daily_sha256=sha256(raw))
            with patch.object(e, 'load_config', return_value=c), patch.object(audit, 'previous_predictions', side_effect=previous_stub):
                result = e.run(output=path/'run')
                report = json.loads((path/'run/verification.json').read_text(encoding='utf-8'))
                self.assertEqual(report['status'], 'PASS')
                self.assertEqual(report['candidate_records'], 24)
                self.assertEqual(report['inner_fits_checked'], 48)
                self.assertTrue(report['no_partial_primary_accuracy'])
                self.assertEqual(report['prediction_rows'], report['metric_rows_recomputed']*20)
                self.assertFalse(result['outer_scores_used_as_feedback'])
                self.assertFalse(result['test_prices_loaded_or_scored_by_this_experiment'])
                with self.assertRaises(FileExistsError):
                    e.run(output=path/'run')
                with self.assertRaises(FileExistsError):
                    e.run(output=path/'run', resume=True)
                predictions = pd.read_csv(path/'run/predictions.csv')
                with self.assertRaisesRegex(ValueError, 'Incomplete'):
                    audit.comparisons(predictions.loc[predictions.symbol.eq('ADVANC')].iloc[1:], c)


if __name__ == '__main__':
    unittest.main()
