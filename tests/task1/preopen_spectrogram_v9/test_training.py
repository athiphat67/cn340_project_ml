import copy
import unittest

import numpy as np
import torch

from src.task1.preopen_spectrogram_v8.training import fit_candidate as parent_fit
from src.task1.preopen_spectrogram_v9.audit import verify_fit
from src.task1.preopen_spectrogram_v9.training import compose_late, fit_candidate, fit_group, predict_members
from tests.task1.preopen_spectrogram_v9.test_features_model import fixture


class TrainingTests(unittest.TestCase):
    def test_controls_reproduce_frozen_parent_states(self):
        c, specs, p = fixture(); train = np.arange(60)
        for spec in specs[:2]:
            a = fit_candidate(p, train, spec, c); b = parent_fit(p, train, spec, c)
            self.assertEqual({k: v for k, v in a.diagnostics.items() if k != 'fit_key'}, b.diagnostics)
            for left, right in zip(a.states, b.states, strict=True):
                for key in left:
                    self.assertTrue(torch.equal(left[key], right[key]), key)

    def test_fixed_mean_and_same_prefix_dependency_guards(self):
        c, specs, p = fixture(); train = np.arange(60); models = fit_group(p, train, specs, c)
        query = np.arange(60, 63)
        expected = (predict_members(models['daily_control'], p, query, c)+predict_members(models['prior_m1'], p, query, c))/2
        np.testing.assert_array_equal(expected, predict_members(models['late_mean'], p, query, c))
        self.assertEqual(models['late_mean'].diagnostics['parameters_per_network'], 1914)
        for spec in specs:
            verify_fit(models[spec['id']].diagnostics, p, train, spec, c, {k: v.diagnostics for k, v in models.items()})
        with self.assertRaisesRegex(ValueError, 'exact training prefix'):
            compose_late(p, np.arange(61), specs[2], [models['daily_control'], models['prior_m1']], c)
        with self.assertRaisesRegex(ValueError, '50/50'):
            compose_late(p, train, {**specs[2], 'weights': [.3, .7]}, [models['daily_control'], models['prior_m1']], c)

    def test_future_labels_cannot_change_fit_and_labels_are_not_needed_at_inference(self):
        c, specs, p = fixture(); train = np.arange(60); q = copy.deepcopy(p); q.y[60:] = 1-q.y[60:]
        a, b = fit_group(p, train, specs, c), fit_group(q, train, specs, c)
        for spec in specs:
            name = spec['id']; self.assertEqual(a[name].diagnostics, b[name].diagnostics)
            if name != 'late_mean':
                for sa, sb in zip(a[name].states, b[name].states, strict=True):
                    for key in sa:
                        self.assertTrue(torch.equal(sa[key], sb[key]), key)
            q.y = None
            np.testing.assert_array_equal(predict_members(a[name], p, np.arange(60, 63), c), predict_members(a[name], q, np.arange(60, 63), c))

    def test_early_train_normalizer_dates_are_checked(self):
        c, specs, p = fixture(); train = np.arange(60); spec = specs[-1]
        model = fit_candidate(p, train, spec, c); bad = copy.deepcopy(model.diagnostics)
        bad['early_normalizer_fit_dates'].append('2099-01-01')
        with self.assertRaisesRegex(ValueError, 'nontraining'):
            verify_fit(bad, p, train, spec, c, {})


if __name__ == '__main__':
    unittest.main()
