import unittest

import numpy as np

from src.task1.preopen_cnn.evaluate import chronological_splits
from src.task1.preopen_spectrogram_v10.training import digest, negative_control
from tests.task1.preopen_spectrogram_v10.test_features_training import fixture


class NegativeTests(unittest.TestCase):
    def test_only_training_labels_are_shuffled_and_budget_is_fixed(self):
        c, specs, pack = fixture(); c.update(inner_splits=2, inner_test_size=6)
        c['negative_control'] = {'permutation_seeds': [7340, 7341], 'network_seed': 340, 'epochs': 1}
        before = pack.y.copy(); prefix = np.arange(80)
        result = negative_control(pack, prefix, specs[0], c)
        training, validation = list(chronological_splits(prefix, c, inner=True))[-1]
        np.testing.assert_array_equal(pack.y, before)
        self.assertEqual(result['normalizer_fit_dates'], list(pack.target_dates[training].strftime('%Y-%m-%d')))
        for row in result['rows']:
            self.assertTrue(row['held_out_labels_unchanged']); self.assertTrue(row['class_counts_unchanged'])
            self.assertEqual(row['held_out_labels_sha256'], digest(before[validation].tolist()))
            self.assertEqual([p['target'] for p in row['validation_predictions']], before[validation].tolist())
            self.assertEqual(row['epochs'], 1)


if __name__ == '__main__':
    unittest.main()
