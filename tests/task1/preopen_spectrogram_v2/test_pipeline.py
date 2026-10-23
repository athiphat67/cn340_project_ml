from __future__ import annotations

import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd

from test_features import fixture
from src.task1.preopen_cnn.data import sha256
from src.task1.preopen_spectrogram_v2 import experiment as e
from src.task1.preopen_spectrogram_v2 import audit


class PipelineTests(unittest.TestCase):
    def test_registered_menu_and_goal_are_not_decision_threshold(self):
        c = e.load_config()
        self.assertEqual(len(e.initial_specs(c)), 24)
        self.assertEqual(len(e.matched_specs(c)), 6)
        self.assertEqual(len(set(n for names in c['feature_profiles'].values() for n in names)), 15)
        self.assertEqual(c['threshold'], .5)
        self.assertEqual(c['goal_accuracy'], .6)
        self.assertTrue(all(8 <= len(s['columns']) <= 12 for s in e.initial_specs(c)))

    def test_adaptive_resume_replays_original_prefix_not_future_winners(self):
        c = e.load_config()

        def fake_score(search, spec, stage):
            spec = e.identify(spec)
            key = spec['id']
            if key not in search.cache:
                # Later stages intentionally dominate earlier stages. A resume
                # exposing the whole cache to early selection changes parents.
                value = {'representation': .4, 'features': .5, 'training': .7,
                         'refine1': .72, 'refine2': .74}[stage]
                value += int(key[-2:], 16)/100000
                search.cache[key] = {'candidate': spec, 'order': len(search.scores),
                                     'accuracy': value, 'balanced_accuracy': value}
            row = search.cache[key]
            if not any(r['candidate']['id'] == key for r in search.scores):
                self.assertEqual(row['order'], len(search.scores))
                search.scores.append(row)
            return row

        with tempfile.TemporaryDirectory() as directory, patch.object(e.AdaptiveSearch, 'score', fake_score):
            path = Path(directory)/'search.json'
            first = e.AdaptiveSearch({}, pd.Timestamp('2026-01-01'), c, path)
            chosen, scores, rounds = first.run()
            self.assertTrue(all(8 <= len(r['candidate']['columns']) <= 12 for r in scores))
            self.assertEqual([r['inner_accuracy'] for r in rounds], sorted(r['inner_accuracy'] for r in rounds))
            second = e.AdaptiveSearch({}, pd.Timestamp('2026-01-01'), c, path)
            self.assertEqual(second.scores, [])
            self.assertEqual(second.run(), (chosen, scores, rounds))
            with self.assertRaisesRegex(ValueError, 'prefix'):
                e.AdaptiveSearch({}, pd.Timestamp('2026-01-02'), c, path)

    def test_real_cached_score_does_not_publish_later_trials_early(self):
        c = e.load_config()
        specs = e.initial_specs(c)[:2]
        rows = [{'candidate': s, 'order': i, 'accuracy': .5+i*.1,
                 'balanced_accuracy': .5+i*.1} for i, s in enumerate(specs)]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)/'search.json'
            e.checkpoint(path, {'training_end': '2026-01-01', 'scores': rows})
            search = e.AdaptiveSearch({}, pd.Timestamp('2026-01-01'), c, path)
            self.assertEqual(search.score(specs[0], 'representation'), rows[0])
            self.assertEqual(len(search.scores), 1)
            self.assertEqual(e.best(search.scores), rows[0])
            self.assertEqual(search.score(specs[1], 'representation'), rows[1])
            self.assertEqual(len(search.scores), 2)

    def test_previous_oof_contract_dates_labels_and_hashes(self):
        c = e.load_config()
        frame = pd.DataFrame([{'symbol': 'ADVANC', 'fold': 0, 'target_date': '2026-01-01',
                               'target': 0, 'workflow': 'adaptive', 'probability_odd': .4}])
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            c['previous_run'] = str(path)
            e.checkpoint(path/'manifest.json', {k: c[k] for k in ('target_definition', 'deadline_exclusive', 'sealed_start')})
            old = frame.assign(workflow='selected_spectrogram')
            old.to_csv(path/'predictions.csv', index=False)
            result, evidence = audit.previous_predictions('ADVANC', frame, c)
            self.assertEqual(result.workflow.tolist(), ['previous_v1'])
            self.assertEqual(evidence['predictions_sha256'], sha256(path/'predictions.csv'))
            with self.assertRaisesRegex(ValueError, 'dates or labels'):
                audit.previous_predictions('ADVANC', frame.assign(target=1), c)
            e.checkpoint(path/'manifest.json', {k: 'wrong' for k in ('target_definition', 'deadline_exclusive', 'sealed_start')})
            with self.assertRaisesRegex(ValueError, 'contract'):
                audit.previous_predictions('ADVANC', frame, c)

    def test_synthetic_end_to_end_guards_bundle_and_verification(self):
        c, daily, _, _, _ = fixture()
        c['feature_profiles'] = {k: c['feature_profiles'][k] for k in ('price10', 'state8')}
        c.update(windows=['hann'], spectrograms=[{'n_fft': 16, 'hop': 4}],
                 normalizations=['standard'], training_beam=1, refinement_steps=0,
                 training_variants=[c['training_variants'][0]], bootstrap_repeats=20)

        def prior_stub(symbol, frame, config):
            old = frame.loc[frame.symbol.eq(symbol) & frame.workflow.eq('adaptive')].copy()
            old['workflow'] = 'previous_v1'
            return old, {'scope': 'Synthetic fixture only; not real historical evidence'}

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            raw = path/'daily.parquet'
            daily.drop(columns='available_at').to_parquet(raw, index=False)
            c.update(daily_path=str(raw), daily_sha256=sha256(raw))
            output = path/'run'
            with patch.object(e, 'load_config', return_value=c), patch.object(audit, 'previous_predictions', side_effect=prior_stub):
                metadata = e.run(output=output)
                report = json.loads((output/'verification.json').read_text(encoding='utf-8'))
                self.assertEqual(report['status'], 'PASS')
                self.assertEqual(report['metric_rows_recomputed'], 42)
                self.assertEqual(report['prediction_rows'], 1008)
                self.assertFalse(metadata['outer_scores_used_as_feedback'])
                self.assertFalse(metadata['test_prices_loaded_or_scored_by_this_experiment'])
                with self.assertRaises(FileExistsError):
                    e.run(output=output)
                with self.assertRaises(FileExistsError):
                    e.run(output=output, resume=True)
                changed = copy.deepcopy(c); changed['goal_accuracy'] = .61
                with patch.object(e, 'load_config', return_value=changed), self.assertRaisesRegex(ValueError, 'identical'):
                    e.run(output=output, resume=True)
                predictions = pd.read_csv(output/'predictions.csv')
                with self.assertRaisesRegex(ValueError, 'Incomplete'):
                    audit.comparisons(predictions.loc[predictions.symbol.eq('ADVANC')].iloc[1:], c)


if __name__ == '__main__':
    unittest.main()
