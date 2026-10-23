from __future__ import annotations

import unittest

import numpy as np
import torch

from src.task1.preopen_spectrogram.model import network_for as old_network
from src.task1.preopen_cnn.model import seed_everything
from src.task1.preopen_spectrogram_v2.features import time_frequency
from src.task1.preopen_spectrogram_v3.experiment import candidates, load_config
from src.task1.preopen_spectrogram_v3.model import band_readout, network_for


class ModelTests(unittest.TestCase):
    def test_original_weights_logits_are_bitwise_legacy(self):
        spec = candidates(load_config())[0]
        torch.manual_seed(8); old = old_network(spec, 30).eval()
        torch.manual_seed(8); new = network_for(spec, 30).eval()
        for name, value in old.state_dict().items():
            self.assertTrue(torch.equal(value, new.state_dict()[name]))
        x = torch.randn(3, 30, 9, 12)
        self.assertTrue(torch.equal(old(x), new(x)))

    def test_four_shapes_finite_logits_gradients_and_parameter_counts(self):
        for spec in candidates(load_config()):
            x = time_frequency(np.random.default_rng(4).normal(size=(3, 10, 60)), spec['n_fft'], spec['hop'], 'hann', 'combined')
            self.assertEqual(x.shape, (3, 30, spec['n_fft']//2+1, 1+(60-spec['n_fft'])//spec['hop']))
            net = network_for(spec, 30)
            logits = net(torch.tensor(x))
            self.assertEqual(tuple(logits.shape), (3,))
            self.assertTrue(torch.isfinite(logits).all())
            logits.square().mean().backward()
            self.assertTrue(all(p.grad is not None and torch.isfinite(p.grad).all() for p in net.parameters()))
            self.assertEqual(sum(p.numel() for p in net.parameters()), 2769 if spec['readout'] == 'original' else 2801)

    def test_bands_distinguish_frequency_locations_hidden_by_old_pooling(self):
        low = torch.zeros(1, 1, 9, 4); low[:, :, 0, :] = 1
        high = torch.flip(low, dims=[2])
        self.assertTrue(torch.equal(low.mean((2, 3)), high.mean((2, 3))))
        self.assertTrue(torch.equal(low[:, :, :, -1].mean(2), high[:, :, :, -1].mean(2)))
        self.assertFalse(torch.equal(band_readout(low, 3), band_readout(high, 3)))
        self.assertEqual(tuple(band_readout(low, 3).shape), (1, 6))

    def test_latest_frame_is_still_distinguished(self):
        first = torch.zeros(1, 1, 5, 4); first[:, :, :, 0] = 1
        last = torch.flip(first, dims=[3])
        a, b = band_readout(first, 3), band_readout(last, 3)
        self.assertTrue(torch.equal(a[:, :3], b[:, :3]))
        self.assertFalse(torch.equal(a[:, 3:], b[:, 3:]))

    def test_short_stft_matches_torch_and_includes_latest_observation(self):
        x = np.random.default_rng(5).normal(size=(2, 3, 60))
        for n, hop in [(8, 2), (16, 4)]:
            win = torch.hann_window(n, periodic=True, dtype=torch.float64)
            z = torch.stft(torch.tensor(x).reshape(6, 60), n, hop_length=hop, window=win,
                           center=False, return_complex=True)/win.square().sum().sqrt()
            z = z.reshape(2, 3, n//2+1, 1+(60-n)//hop)
            expected = np.concatenate([np.log1p(np.abs(z.numpy())**2), np.arcsinh(z.real.numpy()), np.arcsinh(z.imag.numpy())], axis=1)
            np.testing.assert_allclose(time_frequency(x, n, hop, 'hann', 'combined'), expected, rtol=1e-6, atol=1e-7)
            impulse = np.zeros((1, 1, 60)); impulse[0, 0, -1] = 1
            image = time_frequency(impulse, n, hop, 'hann', 'combined')
            self.assertGreater(float(np.abs(image[..., -1]).sum()), 0)
            np.testing.assert_array_equal(image[..., :-1], 0)

    def test_unknown_readout_rejected(self):
        spec = {**candidates(load_config())[0], 'readout': 'unknown'}
        with self.assertRaises(ValueError):
            network_for(spec, 30)

    def test_explicit_bands_match_adaptive_pooling(self):
        for frequencies in (5, 9):
            x = torch.randn(3, 8, frequencies, 12)
            expected = torch.cat([torch.nn.functional.adaptive_avg_pool2d(x, (3, 1)).flatten(1),
                                  torch.nn.functional.adaptive_avg_pool1d(x[:, :, :, -1], 3).flatten(1)], dim=1)
            torch.testing.assert_close(band_readout(x, 3), expected, rtol=1e-6, atol=1e-7)

    @unittest.skipUnless(torch.cuda.is_available(), 'CUDA unavailable')
    def test_deterministic_gpu_training_both_resolutions(self):
        for spec in candidates(load_config())[2:]:
            seed_everything(340)
            net = network_for(spec, 30).cuda()
            x = torch.randn(3, 30, spec['n_fft']//2+1, 1+(60-spec['n_fft'])//spec['hop'], device='cuda')
            net(x).square().mean().backward()
            self.assertTrue(all(torch.isfinite(p.grad).all() for p in net.parameters()))


if __name__ == '__main__':
    unittest.main()
