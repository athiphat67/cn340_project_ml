import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

from src.task1.preopen_spectrogram_v8.data import build_packs, load_minutes
from src.task1.preopen_spectrogram_v10 import audit, experiment as e
from tests.task1.preopen_spectrogram_v8.test_pipeline import fixture as parent_fixture


def fixture(directory):
    old, daily, cleaning = parent_fixture(directory); c = e.load_config()
    for key in ['outer_splits', 'outer_test_size', 'inner_splits', 'inner_test_size', 'seeds', 'clock_end',
                'training', 'daily_path', 'daily_sha256', 'minute_inputs']:
        c[key] = old[key]
    c['negative_control'] = {**c['negative_control'], 'permutation_seeds': [7340], 'epochs': 1}
    readme = directory/'source_readme.md'; readme.write_text('SYNTHETIC ONLY: raw timezone unknown', encoding='utf-8')
    c['data_audit']['source_readme'] = str(readme)
    return c, daily, cleaning


def reference_stub(frame, config):
    part = frame.loc[frame.workflow.eq('prior_m1')].assign(workflow='v8_prior_m1')
    return part, {'predictions_sha256': 'SYNTHETIC_ONLY', 'rows': len(part), 'max_absolute_difference': 0., 'tolerance': 1e-15}


class PipelineTests(unittest.TestCase):
    def test_synthetic_full_pipeline_verifies_and_rejects_output_tampering(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory); c, daily, cleaning = fixture(root)
            with patch.object(e, 'load_config', return_value=c), patch.object(e, 'load_daily', return_value=(daily, cleaning)), \
                 patch.object(e, 'reference_evidence', return_value={'scope': 'SYNTHETIC_ONLY'}), patch.object(audit, 'reference_rows', side_effect=reference_stub):
                result = e.run(output=root/'out')
                self.assertEqual(result['status'], 'PASS')
                self.assertEqual(result['candidate_prefix_scores_checked'], 42)
                self.assertEqual(result['inner_fit_records_checked'], 84)
                self.assertEqual(result['outer_fit_records_checked'], 28)
                self.assertEqual(result['negative_control_runs_checked'], 2)
                self.assertEqual(result['train_validation_gap_rows_recomputed'], 112)
                self.assertEqual(result['final_model_records_checked'], 14)
                self.assertFalse(result['pre2021_rows_admitted']); self.assertFalse(result['all_possible_leakage_or_memorization_ruled_out'])
                with self.assertRaises(FileExistsError):
                    e.run(output=root/'out', resume=True)
                damaged = root/'out/generalization_gaps.csv'; damaged.write_bytes(damaged.read_bytes()+b'\n')
                frames, _ = load_minutes(c, daily); packs, _, _ = build_packs(daily, c, cleaning['session_dates'], frames)
                with self.assertRaisesRegex(ValueError, 'artifact changed'):
                    audit.verify(root/'out', packs, c)

    def test_cached_candidate_rejects_wrong_prefix_before_reuse(self):
        from tests.task1.preopen_spectrogram_v10.test_features_training import fixture as signal_fixture
        c, specs, pack = signal_fixture(); c.update(inner_splits=2, inner_test_size=6)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)/'search.json'; e.select(pack, np.arange(80), specs, c, path, 'synthetic')
            cached = path.with_name('search_inner0.json'); block = json.loads(cached.read_text())
            block['prior_m1']['fit']['fit_key'] = 'wrong_prefix'; cached.write_text(json.dumps(block), encoding='utf-8')
            with self.assertRaisesRegex(ValueError, 'Cached training prefix'):
                e.select(pack, np.arange(80), specs, c, path, 'synthetic')

    def test_unapproved_candidate_or_split_override_refused(self):
        original = json.loads(e.CONFIG_PATH.read_text(encoding='utf-8'))
        for key, value in [('threshold', .4), ('ablations', [{}]*7)]:
            changed = copy.deepcopy(original); changed[key] = value
            with tempfile.TemporaryDirectory() as directory:
                path = Path(directory)/'config.json'; path.write_text(json.dumps(changed), encoding='utf-8')
                with self.assertRaisesRegex(ValueError, 'Unregistered'):
                    e.load_config(path)


if __name__ == '__main__':
    unittest.main()
