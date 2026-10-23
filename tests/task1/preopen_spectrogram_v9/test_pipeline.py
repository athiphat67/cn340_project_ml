import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd

from src.task1.preopen_spectrogram_v8.data import build_packs, load_minutes
from src.task1.preopen_spectrogram_v9 import audit, experiment as e
from tests.task1.preopen_spectrogram_v8.test_pipeline import fixture as parent_fixture


def fixture(directory):
    old, daily, cleaning = parent_fixture(directory)
    config = e.load_config()
    for key in ['outer_splits', 'outer_test_size', 'inner_splits', 'inner_test_size', 'seeds', 'clock_end',
                'training', 'daily_path', 'daily_sha256', 'minute_inputs']:
        config[key] = old[key]
    config['negative_control'] = {**config['negative_control'], 'permutation_seeds': [7340], 'epochs': 1}
    return config, daily, cleaning


def reference_stub(frame, config):
    names = ['daily_control', 'prior_m1']
    rows = [frame.loc[frame.workflow.eq(n)].assign(workflow='v8_'+n) for n in names]
    return pd.concat(rows, ignore_index=True), {'predictions_sha256': 'SYNTHETIC_ONLY',
        'workflows': {n: {'rows': len(r), 'max_absolute_difference': 0., 'tolerance': 1e-15} for n, r in zip(names, rows, strict=True)}}


class PipelineTests(unittest.TestCase):
    def test_synthetic_full_pipeline_verifies_gaps_dependencies_and_completion_guard(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory); c, daily, cleaning = fixture(root)
            with patch.object(e, 'load_config', return_value=c), patch.object(e, 'load_daily', return_value=(daily, cleaning)), \
                 patch.object(e, 'reference_evidence', return_value={'scope': 'SYNTHETIC_ONLY'}), patch.object(audit, 'reference_rows', side_effect=reference_stub):
                result = e.run(output=root/'out')
                self.assertEqual(result['status'], 'PASS')
                self.assertEqual(result['candidate_prefix_scores_checked'], 24)
                self.assertEqual(result['inner_trainable_fits_checked'], 36)
                self.assertEqual(result['outer_trainable_fits_checked'], 12)
                self.assertEqual(result['negative_control_runs_checked'], 2)
                self.assertEqual(result['train_validation_gap_rows_recomputed'], 64)
                self.assertEqual(len(result['final_transform_label_free_replays']), 8)
                self.assertFalse(result['all_possible_leakage_or_memorization_ruled_out'])
                with self.assertRaises(FileExistsError):
                    e.run(output=root/'out', resume=True)
                # Actual checkpoint integrity, not merely a stored PASS flag.
                damaged = root/'out/generalization_gaps.csv'
                damaged.write_bytes(damaged.read_bytes()+b'\n')
                frames, _ = load_minutes(c, daily)
                packs, _, _ = build_packs(daily, c, cleaning['session_dates'], frames)
                with self.assertRaisesRegex(ValueError, 'artifact changed'):
                    audit.verify(root/'out', packs, c)

    def test_cached_search_rejects_wrong_training_prefix(self):
        from tests.task1.preopen_spectrogram_v9.test_features_model import fixture as signal_fixture
        c, specs, pack = signal_fixture(); c['training']['max_epochs'] = 1
        c.update(inner_splits=2, inner_test_size=6)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)/'search.json'; e.select(pack, np.arange(80), specs, c, path, 'synthetic')
            block_path = path.with_name('search_inner0.json'); block = json.loads(block_path.read_text())
            block['daily_control']['fit']['fit_key'] = 'wrong_prefix'
            block_path.write_text(json.dumps(block), encoding='utf-8')
            with self.assertRaisesRegex(ValueError, 'Cached inner training prefix'):
                e.select(pack, np.arange(80), specs, c, path, 'synthetic')

    def test_unapproved_weight_change_refused(self):
        c = json.loads(e.CONFIG_PATH.read_text(encoding='utf-8')); c['late_weights'] = [.2, .8]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)/'config.json'; path.write_text(json.dumps(c), encoding='utf-8')
            with self.assertRaisesRegex(ValueError, 'Unregistered'):
                e.load_config(path)


if __name__ == '__main__':
    unittest.main()
