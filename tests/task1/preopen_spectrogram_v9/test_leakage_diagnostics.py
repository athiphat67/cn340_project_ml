import copy
import tempfile
import unittest
from pathlib import Path

import numpy as np

from src.task1.preopen_cnn.evaluate import chronological_splits
from src.task1.preopen_spectrogram_v4.experiment import choose
from src.task1.preopen_spectrogram_v8.data import build_packs, load_minutes
from src.task1.preopen_spectrogram_v9.diagnostics import gradient_check, negative_control, shuffled_labels
from src.task1.preopen_spectrogram_v9.experiment import candidates
from src.task1.preopen_spectrogram_v9.features import DualTransform
from tests.task1.preopen_spectrogram_v9.test_features_model import fixture as signal_fixture
from tests.task1.preopen_spectrogram_v9.test_pipeline import fixture


class LeakageDiagnosticTests(unittest.TestCase):
    def test_joint_images_unchanged_when_target_and_future_raw_prices_are_poisoned(self):
        with tempfile.TemporaryDirectory() as directory:
            c, daily, cleaning = fixture(Path(directory)); specs = candidates(c)
            frames, _ = load_minutes(c, daily)
            packs, _, _ = build_packs(daily, c, cleaning['session_dates'], frames)
            p = packs['recent']['ADVANC']; query = np.array([60]); cutoff = p.target_dates[60]
            prep = DualTransform(specs[-1], c).fit(p, np.arange(40)); before = prep.transform(p, query)
            poisoned_daily = daily.copy(); columns = ['open', 'high', 'low', 'close']
            poisoned_daily.loc[poisoned_daily.trade_date >= cutoff, columns] *= 100
            poisoned_frames = copy.deepcopy(frames)
            for f in poisoned_frames.values():
                f.loc[f.trade_date >= cutoff, columns] *= 100
            changed, _, _ = build_packs(poisoned_daily, c, cleaning['session_dates'], poisoned_frames)
            for a, b in zip(before, prep.transform(changed['recent']['ADVANC'], query), strict=True):
                np.testing.assert_array_equal(a, b)

    def test_shuffling_never_mutates_pack_or_held_out_labels(self):
        _, _, p = signal_fixture(); training = np.arange(60); original = p.y.copy()
        y = shuffled_labels(p, training, 7340)
        np.testing.assert_array_equal(p.y, original)
        np.testing.assert_array_equal(y[60:], original[60:])
        np.testing.assert_array_equal(np.bincount(y[:60]), np.bincount(original[:60]))
        self.assertFalse(np.array_equal(y[:60], original[:60]))

    def test_negative_control_is_confined_to_first_training_inner_fold(self):
        c, specs, p = signal_fixture(); c.update(inner_splits=2, inner_test_size=6)
        c['negative_control'] = {**c['negative_control'], 'permutation_seeds': [7340, 7341], 'epochs': 1}
        first = np.arange(90); result = negative_control(p, first, specs[-1], c)
        training, validation = list(chronological_splits(first, c, inner=True))[-1]
        self.assertEqual(result['normalizer_fit_dates'], list(p.target_dates[training].strftime('%Y-%m-%d')))
        self.assertEqual(result['validation_end'], str(p.target_dates[validation[-1]].date()))
        self.assertLess(result['validation_end'], str(p.target_dates[90].date()))
        self.assertTrue(all(r['held_out_labels_unchanged'] and r['class_counts_unchanged'] for r in result['rows']))
        self.assertEqual(len(result['rows']), 2)

    def test_gradient_check_does_not_report_memorization_as_forecasting(self):
        c, specs, p = signal_fixture(); result = gradient_check(p, np.arange(60), specs[-1], c)
        self.assertEqual(result['status'], 'PASS'); self.assertNotIn('accuracy', result)
        self.assertTrue(all(v > 0 for v in result['parameter_update_norms'].values()))

    def test_high_train_accuracy_cannot_choose_a_worse_validation_candidate(self):
        rows = [{'candidate': {'id': 'high_train'}, 'accuracy': .53, 'balanced_accuracy': .52, 'order': 0,
                 'training_score': {'accuracy': 1.}, 'eligibility': {'eligible': True}},
                {'candidate': {'id': 'better_validation'}, 'accuracy': .55, 'balanced_accuracy': .53, 'order': 1,
                 'training_score': {'accuracy': .6}, 'eligibility': {'eligible': True}}]
        self.assertEqual(choose(rows)['id'], 'better_validation')


if __name__ == '__main__':
    unittest.main()
