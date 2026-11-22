import copy
import unittest

import numpy as np
import pandas as pd
import torch

from src.task1.preopen_cnn.features import SequenceData
from src.task1.preopen_cnn.model import early_stop_split
from src.task1.preopen_spectrogram_v3.training import train_network as historical_train
from src.task1.preopen_spectrogram_v4.model import network_for as historical_factory
from src.task1.preopen_spectrogram_v7.audit import verify_fit
from src.task1.preopen_spectrogram_v7.experiment import candidates, load_config
from src.task1.preopen_spectrogram_v7.training import fit_candidate, predict_probability, train_network


class TrainingTests(unittest.TestCase):
    def setUp(self):
        self.c = load_config()
        self.c['seeds'] = [340]
        self.c['training'] = {**self.c['training'], 'device': 'cpu', 'max_epochs': 2,
                              'min_epochs': 1, 'patience': 1, 'early_stop_min_rows': 8}
        self.specs = candidates(self.c)

    def test_bce_states_epochs_curves_match_historical_runtime(self):
        rng = np.random.default_rng(340)
        x = rng.normal(size=(32, 30, 9, 39)).astype(np.float32)
        y = np.tile([0, 1], 16)
        validation = (x[:8].copy(), y[:8].copy())
        a = historical_train(x, y, self.specs[0], self.c, 340, 4, validation, factory=historical_factory)
        b = train_network(x, y, self.specs[0], self.c, 340, 4, validation)
        self.assertEqual(a[1:], b[1:])
        for key in a[0]:
            self.assertTrue(torch.equal(a[0][key], b[0][key]), key)

    def pack(self):
        rng = np.random.default_rng(342)
        columns = self.specs[0]['columns']
        observations = rng.normal(size=(200, len(columns)))
        dates = pd.bdate_range('2021-01-04', periods=200)
        return SequenceData('ADVANC', pd.DataFrame(observations, columns=columns), observations,
                            np.arange(59, 200), dates[59:], np.tile([0, 0, 1], 47), np.zeros(141), columns)

    def test_class_weights_only_current_fit_and_early_training(self):
        p = self.pack(); indices = np.arange(60); spec = self.specs[-1]
        model = fit_candidate(p, indices, spec, self.c)
        verify_fit(model.diagnostics, p, indices, spec, self.c)
        early, _ = early_stop_split(indices, self.c)
        self.assertEqual(model.diagnostics['class_counts'], np.bincount(p.y[indices], minlength=2).tolist())
        self.assertEqual(model.diagnostics['early_class_counts'], np.bincount(p.y[early], minlength=2).tolist())
        self.assertEqual(sum(model.diagnostics['early_class_counts']), len(early))

    def test_future_labels_do_not_change_fit_or_label_free_inference(self):
        p = self.pack(); indices = np.arange(60); spec = self.specs[-1]
        a = fit_candidate(p, indices, spec, self.c)
        q = copy.deepcopy(p); q.y[60:] = 1-q.y[60:]
        b = fit_candidate(q, indices, spec, self.c)
        self.assertEqual(a.diagnostics, b.diagnostics)
        for left, right in zip(a.states, b.states, strict=True):
            for key in left:
                self.assertTrue(torch.equal(left[key], right[key]), key)
        q.y = None
        np.testing.assert_array_equal(predict_probability(a, p, np.arange(60, 63), self.c),
                                      predict_probability(a, q, np.arange(60, 63), self.c))


if __name__ == '__main__':
    unittest.main()
