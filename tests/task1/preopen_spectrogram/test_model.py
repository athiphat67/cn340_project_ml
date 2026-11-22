from __future__ import annotations

import copy
import unittest

import numpy as np
import torch

from test_features import fixture
from src.task1.preopen_cnn.model import _train_network
from src.task1.preopen_spectrogram.experiment import candidates
from src.task1.preopen_spectrogram.model import fit_candidate, network_for, predict_probability, train_network


class ModelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.config, _, cls.packs, _, _ = fixture()

    def test_1d_optimizer_equivalent_to_legacy(self):
        spec = next(s for s in candidates(self.config) if s["representation"] == "sequence")
        x = np.random.default_rng(4).normal(size=(40, 3, 60)).astype(np.float32)
        y = np.arange(40) % 2
        for validation in [None, (x[-8:], y[-8:])]:
            old = _train_network(x[:30], y[:30], spec, self.config, 340, 3, validation)
            new = train_network(x[:30], y[:30], spec, self.config, 340, 3, validation)
            self.assertEqual(old[1:], new[1:])
            for name in old[0]:
                self.assertTrue(torch.equal(old[0][name], new[0][name]))

    def test_2d_network_shape_and_no_numerical_skip(self):
        spec = next(s for s in candidates(self.config) if s["representation"] == "spectrogram")
        net = network_for(spec, 8)
        self.assertEqual(tuple(net(torch.zeros(5, 8, 9, 12)).shape), (5,))
        self.assertEqual(net.output.in_features, 2*spec["width"])
        self.assertIsInstance(net.conv1, torch.nn.Conv2d)

    def test_training_can_learn_a_deliberately_separable_toy_image(self):
        # A plumbing check only; these label-coded synthetic images NEVER enter
        # the stock experiment and their accuracy is NOT a stock result.
        config = copy.deepcopy(self.config)
        config["training"]["learning_rate"] = .01
        spec = dict(next(s for s in candidates(config) if s["representation"] == "spectrogram"),
                    dropout=0., weight_decay=0.)
        rng = np.random.default_rng(2)
        y = np.arange(64)%2
        x = (rng.normal(0, .1, (64, 4, 9, 12)) + (2*y-1)[:, None, None, None]).astype(np.float32)
        state, _, history = train_network(x[:48], y[:48], spec, config, 340, 20)
        net = network_for(spec, 4)
        net.load_state_dict(state)
        net.eval()
        with torch.inference_mode():
            predicted = (net(torch.tensor(x[48:])).numpy() >= 0).astype(int)
        self.assertGreaterEqual(float((predicted == y[48:]).mean()), .95)
        self.assertLess(history[-1]["train_loss"], history[0]["train_loss"])

    def test_fit_repeatable_and_future_rows_labels_do_not_affect_fit(self):
        pack = self.packs["recent"]["ADVANC"]
        training = np.arange(60)
        spec = next(s for s in candidates(self.config) if s["representation"] == "spectrogram")
        first = fit_candidate(pack, training, spec, self.config)
        changed = copy.deepcopy(pack)
        changed.observations[pack.ends[training[-1]]+1:] = 1e6
        changed.y[60:] = 1-changed.y[60:]
        second = fit_candidate(changed, training, spec, self.config)
        self.assertEqual(first.diagnostics, second.diagnostics)
        for one, two in zip(first.states, second.states, strict=True):
            for name in one:
                self.assertTrue(torch.equal(one[name], two[name]))
        original = predict_probability(first, pack, [61], self.config)
        targetless = copy.copy(pack)
        targetless.y = None
        np.testing.assert_array_equal(original, predict_probability(first, targetless, [61], self.config))
        self.assertLess(first.diagnostics["early_training_end"], first.diagnostics["early_tail_start"])


if __name__ == "__main__":
    unittest.main()
