import copy
import unittest

import numpy as np
import torch

from src.task1.preopen_spectrogram_v8.features import MinuteTransform as ParentTransform
from src.task1.preopen_spectrogram_v8.model import MinuteCNN
from src.task1.preopen_spectrogram_v8.training import fit_candidate as parent_fit
from src.task1.preopen_spectrogram_v10.audit import verify_fit
from src.task1.preopen_spectrogram_v10.experiment import candidates, load_config
from src.task1.preopen_spectrogram_v10.features import MinuteTransform
from src.task1.preopen_spectrogram_v10.training import fit_candidate, gradient_check, predict_members
from tests.task1.preopen_spectrogram_v8.test_data_features import signal_pack


def fixture():
    _, _, pack = signal_pack(); c = load_config(); c['clock_end'] = '10:40:00'; c['seeds'] = [340]
    c['training'] = {**c['training'], 'device': 'cpu', 'max_epochs': 1, 'min_epochs': 1, 'patience': 1, 'early_stop_min_rows': 8}
    return c, candidates(c), pack


class FeatureTrainingTests(unittest.TestCase):
    def test_exact_seven_one_factor_candidates_and_contract(self):
        c = load_config(); specs = candidates(c)
        self.assertEqual([s['id'] for s in specs], c['candidate_ids'])
        self.assertEqual(len(specs), 7)
        for spec, delta in zip(specs, c['ablations'], strict=True):
            baseline = {**specs[0], **delta, 'id': spec['id']}
            self.assertEqual(spec, baseline)
        self.assertEqual((c['threshold'], c['sealed_start'], c['deadline_exclusive']), (.5, '2026-06-12', '08:30:00'))
        self.assertEqual((c['outer_splits'], c['outer_test_size'], c['inner_splits'], c['inner_test_size']), (4, 100, 2, 60))

    def test_component_and_signal_ablation_are_exact_channel_subsets(self):
        c, specs, p = fixture(); train = np.arange(60); query = np.arange(60, 63)
        old = ParentTransform(specs[0], c).fit(p, train).transform(p, query)
        expected = [list(range(13))]*5+[[0, 1, 2, 3, 12], [0, 1, 4, 5, 8, 9, 12]]
        for spec, channels in zip(specs, expected, strict=True):
            prep = MinuteTransform(spec, c).fit(p, train)
            np.testing.assert_array_equal(prep.transform(p, query), old[:, channels])
            self.assertEqual(prep.image_channels+1, len(channels))

    def test_future_features_and_labels_cannot_change_training_normalizers(self):
        c, specs, p = fixture(); train = np.arange(60); q = copy.deepcopy(p)
        q.y = None
        for values, _ in q.minute.values():
            values[60:] = 1e6
        for spec in specs:
            a, b = MinuteTransform(spec, c).fit(p, train), MinuteTransform(spec, c).fit(q, train)
            np.testing.assert_array_equal(a.transform(p, train), b.transform(q, train))

    def test_bad_indices_and_component_names_rejected(self):
        c, specs, p = fixture()
        for indices in [[], [2, 1], [1, 1], [-1], [len(p)]]:
            with self.subTest(indices=indices), self.assertRaises(ValueError):
                MinuteTransform(specs[0], c).fit(p, indices)
        with self.assertRaisesRegex(ValueError, 'Unregistered'):
            MinuteTransform({**specs[0], 'spectral_components': 'custom'}, c)

    def test_masks_and_parameter_counts_for_every_variant(self):
        c, specs, p = fixture()
        for spec, count in zip(specs, [633, 633, 281, 633, 633, 345, 417], strict=True):
            x = MinuteTransform(spec, c).fit(p, np.arange(60)).transform(p, np.arange(3))
            net = MinuteCNN(spec, x.shape[1]); net.eval()
            self.assertEqual(sum(v.numel() for v in net.parameters()), count)
            changed = x.copy(); changed[:, :-1] = np.where(x[:, -1:] == 0, 1e6, changed[:, :-1])
            with torch.inference_mode():
                torch.testing.assert_close(net(torch.tensor(x)), net(torch.tensor(changed)), atol=0, rtol=0)

    def test_parent_control_states_and_diagnostics_reproduce_exactly(self):
        c, specs, p = fixture(); train = np.arange(60)
        a, b = fit_candidate(p, train, specs[0], c), parent_fit(p, train, specs[0], c)
        self.assertEqual({k: v for k, v in a.diagnostics.items() if k != 'fit_key'}, b.diagnostics)
        for left, right in zip(a.states, b.states, strict=True):
            for key in left:
                self.assertTrue(torch.equal(left[key], right[key]), key)

    def test_future_labels_do_not_change_any_fitted_network_and_inference_is_label_free(self):
        c, specs, p = fixture(); train = np.arange(60); q = copy.deepcopy(p); q.y[60:] = 1-q.y[60:]
        for spec in specs:
            a, b = fit_candidate(p, train, spec, c), fit_candidate(q, train, spec, c)
            self.assertEqual(a.diagnostics, b.diagnostics)
            for left, right in zip(a.states, b.states, strict=True):
                for key in left:
                    self.assertTrue(torch.equal(left[key], right[key]), key)
            no_labels = copy.copy(q); no_labels.y = None
            np.testing.assert_array_equal(predict_members(a, p, np.arange(60, 63), c), predict_members(a, no_labels, np.arange(60, 63), c))
            verify_fit(a.diagnostics, p, train, spec, c)

    def test_wrong_early_normalizer_dates_and_component_shape_are_rejected(self):
        c, specs, p = fixture(); train = np.arange(60); spec = specs[-2]
        model = fit_candidate(p, train, spec, c)
        bad = copy.deepcopy(model.diagnostics); bad['early_normalizer_fit_dates'].append('2099-01-01')
        with self.assertRaisesRegex(ValueError, 'nontraining'):
            verify_fit(bad, p, train, spec, c)
        bad = copy.deepcopy(model.diagnostics); bad['image_channels'] = 12
        with self.assertRaisesRegex(ValueError, 'image shape'):
            verify_fit(bad, p, train, spec, c)

    def test_single_step_gradient_check_is_not_a_memorization_score(self):
        c, specs, p = fixture(); result = gradient_check(p, np.arange(60), specs, c)
        self.assertEqual(result['status'], 'PASS'); self.assertEqual(len(result['records']), 7)
        self.assertIn('NOT_FORECAST', result['scope'])
        self.assertNotIn('accuracy', result)


if __name__ == '__main__':
    unittest.main()
