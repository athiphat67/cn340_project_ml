from __future__ import annotations

import unittest

import torch

from src.task1.preopen_cnn.model import seed_everything
from src.task1.preopen_spectrogram_v3.model import network_for as old_network
from src.task1.preopen_spectrogram_v4.experiment import candidates, load_config
from src.task1.preopen_spectrogram_v4.features import image_layout
from src.task1.preopen_spectrogram_v4.model import network_for, ordered_readout


class ModelTests(unittest.TestCase):
    def test_control_has_exact_historical_logits_and_weights(self):
        spec = candidates(load_config())[0]
        torch.manual_seed(3); a = old_network(spec, 30).eval()
        torch.manual_seed(3); b = network_for(spec, 30).eval()
        x = torch.randn(3, 30, 9, 12)
        self.assertTrue(torch.equal(a(x), b(x)))
        self.assertTrue(all(torch.equal(v, b.state_dict()[k]) for k, v in a.state_dict().items()))

    def test_four_shapes_parameter_counts_and_gradients(self):
        for spec in candidates(load_config()):
            layout = image_layout(spec)
            x = torch.randn(3, 30, max(f for f, _ in layout), sum(t for _, t in layout))
            net = network_for(spec, 30)
            y = net(x)
            self.assertEqual(tuple(y.shape), (3,))
            y.square().mean().backward()
            self.assertTrue(all(p.grad is not None and torch.isfinite(p.grad).all() for p in net.parameters()))
            self.assertEqual(sum(p.numel() for p in net.parameters()), 2769 if spec['model_kind'] == 'control' else 1281)

    def test_coarse_readout_preserves_frequency_and_time_locations(self):
        x = torch.zeros(1, 1, 9, 12); x[:, :, 0, 0] = 1
        for y in [torch.flip(x, [2]), torch.flip(x, [3])]:
            self.assertTrue(torch.equal(x.mean((2, 3)), y.mean((2, 3))))
            self.assertFalse(torch.equal(ordered_readout(x, 3, 3), ordered_readout(y, 3, 3)))

    def test_frequency_padding_never_enters_multiscale_encoder(self):
        spec = candidates(load_config())[-1]; net = network_for(spec, 30).eval()
        a = torch.randn(2, 30, 9, 39); b = a.clone(); b[:, :, 5:, 12:] = 1e6
        self.assertTrue(torch.equal(net(a), net(b)))

    def test_malformed_layout_rejected(self):
        with self.assertRaisesRegex(ValueError, 'layout'):
            network_for(candidates(load_config())[-1], 30)(torch.randn(2, 30, 9, 38))

    @unittest.skipUnless(torch.cuda.is_available(), 'CUDA unavailable')
    def test_deterministic_cuda_backward_all_compact_cases(self):
        for spec in candidates(load_config())[1:]:
            seed_everything(340)
            layout = image_layout(spec)
            net = network_for(spec, 30).cuda()
            x = torch.randn(3, 30, max(f for f, _ in layout), sum(t for _, t in layout), device='cuda')
            net(x).square().mean().backward()
            self.assertTrue(all(torch.isfinite(p.grad).all() for p in net.parameters()))


if __name__ == '__main__':
    unittest.main()
