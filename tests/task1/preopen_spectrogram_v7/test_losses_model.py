import copy
import unittest

import numpy as np
import torch
from torch.nn import functional as F

from src.task1.preopen_cnn.model import seed_everything
from src.task1.preopen_spectrogram_v4.model import network_for as old_network
from src.task1.preopen_spectrogram_v7.experiment import candidates, load_config
from src.task1.preopen_spectrogram_v7.losses import binary_loss, fit_class_weights
from src.task1.preopen_spectrogram_v7.model import frequency_band_map, network_for


class LossModelTests(unittest.TestCase):
    def setUp(self):
        self.c = load_config(); self.specs = candidates(self.c)

    def test_bce_is_exact_old_operation(self):
        z = torch.tensor([-3., 0., 2.], requires_grad=True); y = torch.tensor([0., 1., 1.])
        self.assertTrue(torch.equal(binary_loss(z, y, self.specs[0], torch.ones(2)), F.binary_cross_entropy_with_logits(z, y)))

    def test_focal_formula(self):
        z = torch.tensor([-3., 0., 2.], dtype=torch.float64); y = torch.tensor([0., 1., 1.], dtype=torch.float64)
        p = torch.sigmoid(z); pt = torch.where(y == 1, p, 1-p)
        expected = (-(1-pt)**2*torch.log(pt)).mean()
        torch.testing.assert_close(binary_loss(z, y, self.specs[2], torch.ones(2)), expected)

    def test_cb_formula_and_normalization(self):
        spec = self.specs[3]; counts, weights = fit_class_weights([0, 0, 0, 1], spec)
        expected = np.array([(1-spec['beta'])/(1-spec['beta']**n) for n in counts])
        expected *= 2/expected.sum()
        np.testing.assert_allclose(weights, expected, rtol=1e-13)
        self.assertGreater(weights[1], weights[0]); self.assertAlmostEqual(sum(weights), 2.)

    def test_balanced_counts_give_unit_weights(self):
        self.assertEqual(fit_class_weights([0, 0, 1, 1], self.specs[3])[1], [1., 1.])

    def test_cb_beta_zero_gives_unit_weights(self):
        self.assertEqual(fit_class_weights([0]*10+[1], {**self.specs[3], 'beta': 0.})[1], [1., 1.])

    def test_cb_loss_applies_label_specific_weights(self):
        z = torch.zeros(4); y = torch.tensor([0., 0., 0., 1.]); weights = torch.tensor([.5, 1.5])
        expected = F.binary_cross_entropy_with_logits(z, y, reduction='none')*.25*weights[y.long()]
        torch.testing.assert_close(binary_loss(z, y, self.specs[3], weights), expected.mean())

    def test_extreme_logits_loss_and_gradients_finite(self):
        for spec in self.specs:
            z = torch.tensor([-1000., 1000., -1000., 1000.], requires_grad=True)
            y = torch.tensor([0., 1., 1., 0.])
            loss = binary_loss(z, y, spec, torch.ones(2)); loss.backward()
            self.assertTrue(torch.isfinite(loss)); self.assertTrue(torch.isfinite(z.grad).all())

    def test_bad_cb_counts_and_labels_refused(self):
        for y in [[], [0, 0], [0, np.nan], [0, 2]]:
            with self.assertRaises(ValueError):
                fit_class_weights(y, self.specs[3])

    def test_uniform_frequency_gate_matches_old_network(self):
        seed_everything(340); old = old_network(self.specs[0], 30).eval()
        seed_everything(340); gated = network_for(self.specs[1], 30).eval()
        x = torch.randn(3, 30, 9, 39)
        self.assertTrue(torch.equal(old(x), gated(x)))
        self.assertEqual(sum(p.numel() for p in gated.parameters())-sum(p.numel() for p in old.parameters()), 3)

    def test_same_physical_frequency_band_across_scales(self):
        mapping = frequency_band_map(self.specs[1])
        self.assertEqual(mapping.shape, (9, 39))
        self.assertEqual(mapping[2, 0], mapping[1, 12])  # f=1/8 on N16 and N8
        self.assertEqual(mapping[4, 0], mapping[2, 12])  # f=1/4
        self.assertEqual(mapping[0, 0], 0)

    def test_gate_gradients_and_positive_normalized_gains(self):
        seed_everything(340); net = network_for(self.specs[1], 30)
        loss = net(torch.randn(4, 30, 9, 39)).square().mean(); loss.backward()
        self.assertGreater(float(net.gate_logits.grad.norm()), 0.)
        values = torch.softmax(net.gate_logits.detach(), 0)*3
        self.assertTrue((values > 0).all()); self.assertAlmostEqual(float(values.sum()), 3.)

    def test_four_fixed_candidates_and_no_intraday_admission(self):
        self.assertEqual([s['id'] for s in self.specs], ['bce_control', 'frequency_gate_bce', 'focal_g2', 'cb_focal_g2'])
        self.assertEqual(len({tuple(s['columns']) for s in self.specs}), 1)
        self.assertEqual(len(self.specs[0]['columns']), 10)
        self.assertFalse(self.c['minute_data_admitted'])
        self.assertEqual(self.c['histories'], {'recent': '2021-01-04'})


if __name__ == '__main__':
    unittest.main()
