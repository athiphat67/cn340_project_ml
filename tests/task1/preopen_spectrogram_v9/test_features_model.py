import copy
import unittest

import numpy as np
import torch

from src.task1.preopen_spectrogram_v4.features import InputTransform
from src.task1.preopen_spectrogram_v8.features import MinuteTransform
from src.task1.preopen_spectrogram_v9.experiment import candidates, load_config
from src.task1.preopen_spectrogram_v9.features import DualTransform, chronological_indices
from src.task1.preopen_spectrogram_v9.model import DualCNN
from tests.task1.preopen_spectrogram_v8.test_data_features import signal_pack


def fixture():
    _, _, pack = signal_pack(); c = load_config(); c['clock_end'] = '10:40:00'; c['seeds'] = [340]
    c['training'] = {**c['training'], 'device': 'cpu', 'max_epochs': 2, 'min_epochs': 1, 'patience': 1, 'early_stop_min_rows': 8}
    return c, candidates(c), pack


class FeatureModelTests(unittest.TestCase):
    def test_four_candidates_and_unchanged_contract(self):
        c = load_config(); specs = candidates(c)
        self.assertEqual([s['id'] for s in specs], c['candidate_ids'])
        self.assertEqual(specs[2]['weights'], [.5, .5])
        self.assertEqual(c['target_definition'], 'floor(raw_official_close_in_baht) % 2')
        self.assertEqual((c['deadline_exclusive'], c['sealed_start'], c['threshold']), ('08:30:00', '2026-06-12', .5))
        self.assertEqual((c['outer_splits'], c['outer_test_size'], c['inner_splits'], c['inner_test_size']), (4, 100, 2, 60))

    def test_paired_transforms_are_exact_parent_images(self):
        c, specs, p = fixture(); train = np.arange(60); query = np.arange(60, 63)
        prep = DualTransform(specs[-1], c).fit(p, train); a, b = prep.transform(p, query)
        np.testing.assert_array_equal(a, InputTransform(specs[0], c).fit(p, train).transform(p, query))
        np.testing.assert_array_equal(b, MinuteTransform(specs[1], c).fit(p, train).transform(p, query))

    def test_future_observations_and_labels_cannot_fit_either_normalizer(self):
        c, specs, p = fixture(); train = np.arange(60)
        a = DualTransform(specs[-1], c).fit(p, train)
        q = copy.deepcopy(p); q.observations[q.ends[59]+1:] = 1e6
        for values, _ in q.minute.values():
            values[60:] = 1e6
        q.y = None; b = DualTransform(specs[-1], c).fit(q, train)
        for x, y in zip(a.transform(p, train), b.transform(q, train), strict=True):
            np.testing.assert_array_equal(x, y)

    def test_bad_training_indices_rejected(self):
        _, _, p = fixture()
        for index in [[], [2, 1], [1, 1], [-1], [len(p)]]:
            with self.subTest(index=index), self.assertRaises(ValueError):
                chronological_indices(p, index)

    def test_two_encoders_have_finite_gradients_and_1913_parameters(self):
        c, specs, p = fixture(); x = DualTransform(specs[-1], c).fit(p, np.arange(60)).transform(p, np.arange(4))
        net = DualCNN(specs[-1], [v.shape[1] for v in x]); xt = tuple(torch.tensor(v) for v in x)
        net(xt).square().mean().backward()
        self.assertEqual(sum(p.numel() for p in net.parameters()), 1913)
        for name, parameter in net.named_parameters():
            self.assertIsNotNone(parameter.grad, name); self.assertTrue(torch.isfinite(parameter.grad).all(), name)
        net.eval(); self.assertEqual(net(tuple(v[:1] for v in xt)).shape, (1,))
        with self.assertRaisesRegex(ValueError, 'Aligned'):
            net((xt[0], xt[1][:2]))

    def test_masked_minute_pixels_cannot_change_joint_logits(self):
        c, specs, p = fixture(); a, b = DualTransform(specs[-1], c).fit(p, np.arange(60)).transform(p, np.arange(3))
        net = DualCNN(specs[-1], [a.shape[1], b.shape[1]]); net.eval()
        changed = b.copy(); changed[:, :-1] = np.where(changed[:, -1:] == 0, 1e6, changed[:, :-1])
        with torch.inference_mode():
            torch.testing.assert_close(net((torch.tensor(a), torch.tensor(b))), net((torch.tensor(a), torch.tensor(changed))), atol=0, rtol=0)


if __name__ == '__main__':
    unittest.main()
