import copy
import unittest

import numpy as np
import torch

from src.task1.preopen_spectrogram_v7 import training as parent
from src.task1.preopen_spectrogram_v8.audit import verify_fit
from src.task1.preopen_spectrogram_v8.features import MinuteTransform
from src.task1.preopen_spectrogram_v8.model import MinuteCNN
from src.task1.preopen_spectrogram_v8.training import fit_candidate, predict_probability
from tests.task1.preopen_spectrogram_v8.test_data_features import signal_pack


class ModelTrainingTests(unittest.TestCase):
    def setUp(self):
        self.c, self.specs, self.p = signal_pack()
        self.c['seeds'] = [340]
        self.c['training'] = {**self.c['training'], 'device': 'cpu', 'max_epochs': 2, 'min_epochs': 1, 'patience': 1, 'early_stop_min_rows': 8}

    def test_masked_values_and_frequency_padding_do_not_affect_prediction(self):
        spec = self.specs[-1]; prep = MinuteTransform(spec, self.c).fit(self.p, np.arange(60))
        x = torch.tensor(prep.transform(self.p, np.arange(3)))
        net = MinuteCNN(spec, x.shape[1]); net.eval()
        noisy = x.clone(); missing = noisy[:, -1:, :, :] == 0
        noisy[:, :-1] = torch.where(missing, torch.full_like(noisy[:, :-1], 1e6), noisy[:, :-1])
        # M5 frequency padding is never convolved.
        start = (spec['minute_scales'][0]['slots']-8)//2+1
        noisy[:, :, 3:, start:] = 1e6
        with torch.inference_mode():
            torch.testing.assert_close(net(x), net(noisy), rtol=0, atol=0)

    def test_all_missing_image_is_learned_intercept_not_removed(self):
        spec = self.specs[-1]; prep = MinuteTransform(spec, self.c).fit(self.p, np.arange(60))
        x = torch.zeros_like(torch.tensor(prep.transform(self.p, np.arange(3))))
        net = MinuteCNN(spec, x.shape[1]); net.eval()
        with torch.inference_mode():
            torch.testing.assert_close(net(x), net.output.bias.expand(3), rtol=0, atol=0)

    def test_resolution_sharing_does_not_add_parameters(self):
        a, b = [MinuteCNN(s, 13) for s in self.specs[1:]]
        self.assertEqual(sum(p.numel() for p in a.parameters()), sum(p.numel() for p in b.parameters()))
        self.assertEqual(sum(p.numel() for p in a.parameters()), 633)

    def test_train_and_early_fit_counts_and_normalizers(self):
        train = np.arange(60); spec = self.specs[-1]
        model = fit_candidate(self.p, train, spec, self.c)
        verify_fit(model.diagnostics, self.p, train, spec, self.c)
        bad = copy.deepcopy(model.diagnostics); bad['early_normalizer_fit_dates'].append('2099-01-01')
        with self.assertRaisesRegex(ValueError, 'nontraining'):
            verify_fit(bad, self.p, train, spec, self.c)

    def test_future_labels_do_not_change_fit_and_inference_needs_no_labels(self):
        train = np.arange(60); spec = self.specs[1]
        a = fit_candidate(self.p, train, spec, self.c)
        q = copy.deepcopy(self.p); q.y[60:] = 1-q.y[60:]
        b = fit_candidate(q, train, spec, self.c)
        self.assertEqual(a.diagnostics, b.diagnostics)
        for sa, sb in zip(a.states, b.states, strict=True):
            for key in sa:
                self.assertTrue(torch.equal(sa[key], sb[key]), key)
        q.y = None
        np.testing.assert_array_equal(predict_probability(a, self.p, np.arange(60, 63), self.c), predict_probability(a, q, np.arange(60, 63), self.c))

    def test_daily_control_delegation_reproduces_v7_states(self):
        spec = self.specs[0]; train = np.arange(60)
        a = fit_candidate(self.p, train, spec, self.c)
        b = parent.fit_candidate(self.p, train, spec, self.c)
        self.assertEqual(a.diagnostics, b.diagnostics)
        for sa, sb in zip(a.states, b.states, strict=True):
            for key in sa:
                self.assertTrue(torch.equal(sa[key], sb[key]), key)


if __name__ == '__main__':
    unittest.main()
