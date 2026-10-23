from __future__ import annotations

import copy
import unittest

import numpy as np
import torch

from test_features import make_fixture
from src.task1.preopen_spectrogram_v3.training import fit_candidate as old_fit
from src.task1.preopen_spectrogram_v3.training import predict_probability as old_predict
from src.task1.preopen_spectrogram_v4.diagnostics import run_checks
from src.task1.preopen_spectrogram_v4.experiment import candidates
from src.task1.preopen_spectrogram_v4.training import fit_candidate, predict_probability


class TrainingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c, _, cls.packs, _ = make_fixture()

    def test_control_full_fit_bitwise_matches_v3(self):
        p = self.packs['extended']['ADVANC']; spec = candidates(self.c)[0]; idx = np.arange(70)
        a, b = old_fit(p, idx, spec, self.c), fit_candidate(p, idx, spec, self.c)
        self.assertEqual(a.diagnostics, b.diagnostics)
        for sa, sb in zip(a.states, b.states, strict=True):
            self.assertTrue(all(torch.equal(v, sb[k]) for k, v in sa.items()))
        np.testing.assert_array_equal(old_predict(a, p, [75, 76], self.c), predict_probability(b, p, [75, 76], self.c))

    def test_multiscale_repeatability_and_label_free_inference(self):
        p = self.packs['extended']['ADVANC']; spec = candidates(self.c)[-1]
        a = fit_candidate(p, np.arange(70), spec, self.c)
        b = fit_candidate(p, np.arange(70), spec, self.c)
        targetless = copy.copy(p); targetless.y = None
        np.testing.assert_array_equal(predict_probability(a, p, [75, 76], self.c), predict_probability(b, targetless, [75, 76], self.c))

    def test_diagnostics_only_use_allowed_training_prefix_and_update_parameters(self):
        p = self.packs['extended']['ADVANC']; train = np.arange(70)
        report = run_checks(p, train, candidates(self.c), self.c)
        self.assertEqual(report['optimizer_gradient_checks'], 'PASS')
        allowed = set(str(d.date()) for d in p.target_dates[train])
        for row in report['records']:
            self.assertTrue(set(row['training_dates']).issubset(allowed))
            self.assertTrue(all(v > 0 for v in row['parameter_update_norms'].values()))
            self.assertTrue(all(np.isfinite(v) for v in row['gradient_norms'].values()))

    def test_nonchronological_or_unlabelled_training_rejected(self):
        p = self.packs['extended']['ADVANC']; spec = candidates(self.c)[-1]
        with self.assertRaises(ValueError):
            fit_candidate(p, np.array([4, 2, 3]), spec, self.c)
        targetless = copy.copy(p); targetless.y = None
        with self.assertRaises(ValueError):
            fit_candidate(targetless, np.arange(70), spec, self.c)


if __name__ == '__main__':
    unittest.main()
