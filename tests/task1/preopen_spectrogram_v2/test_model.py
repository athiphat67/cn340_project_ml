from __future__ import annotations

import copy
import unittest

import numpy as np
import torch

from test_features import fixture
from src.task1.preopen_spectrogram.model import fit_candidate as old_fit
from src.task1.preopen_spectrogram_v2.experiment import initial_specs
from src.task1.preopen_spectrogram_v2.features import time_frequency
from src.task1.preopen_spectrogram_v2.model import fit_candidate, network_for, predict_probability, train_network


class ModelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c, _, cls.packs, _, _ = fixture()

    def test_power_hann_reproduces_prior_training_weights(self):
        c = copy.deepcopy(self.c)
        spec = next(s for s in initial_specs(c) if s["image_mode"] == "power" and s["window"] == "hann")
        pack = self.packs[spec["history"]]["ADVANC"]
        indices = np.arange(60)
        old, new = old_fit(pack, indices, spec, c), fit_candidate(pack, indices, spec, c)
        self.assertEqual(old.diagnostics["selected_epochs"], new.diagnostics["selected_epochs"])
        self.assertEqual(old.diagnostics["early_curves"], new.diagnostics["early_curves"])
        for a, b in zip(old.states, new.states, strict=True):
            for name in a:
                self.assertTrue(torch.equal(a[name], b[name]))

    def test_image_only_network_and_component_channels(self):
        for mode, multiplier in [("power", 1), ("complex", 2), ("combined", 3)]:
            spec = next(s for s in initial_specs(self.c) if s["image_mode"] == mode)
            model = fit_candidate(self.packs["recent"]["ADVANC"], np.arange(50), spec, self.c)
            count = len(model.normalizer.retained_columns)*multiplier
            self.assertEqual(model.diagnostics["input_shape"][0], count)
            net = network_for(spec, count)
            self.assertIsInstance(net.conv1, torch.nn.Conv2d)
            self.assertEqual(net.output.in_features, 2*spec["width"])

    def test_future_labels_features_do_not_affect_fit_and_label_free_prediction(self):
        pack = self.packs["recent"]["ADVANC"]
        spec = next(s for s in initial_specs(self.c) if s["image_mode"] == "combined")
        training = np.arange(60)
        a = fit_candidate(pack, training, spec, self.c)
        changed = copy.deepcopy(pack)
        changed.y[60:] = 1-changed.y[60:]
        changed.observations[pack.ends[59]+1:] = 1e6
        b = fit_candidate(changed, training, spec, self.c)
        self.assertEqual(a.diagnostics, b.diagnostics)
        for one, two in zip(a.states, b.states, strict=True):
            for name in one:
                self.assertTrue(torch.equal(one[name], two[name]))
        targetless = copy.copy(pack); targetless.y = None
        np.testing.assert_array_equal(predict_probability(a, pack, [61], self.c), predict_probability(a, targetless, [61], self.c))

    def test_network_can_learn_synthetic_sign_missing_from_power(self):
        """Capacity sanity only: deliberately encoded toy labels, NOT stock skill."""
        c = copy.deepcopy(self.c)
        c['training']['learning_rate'] = .01
        spec = next(s for s in initial_specs(c) if s['image_mode'] == 'complex')
        spec.update(dropout=.1, weight_decay=0.)
        y = np.tile([0, 1], 16)
        sequence = np.broadcast_to((2*y-1)[:, None, None], (32, len(spec['columns']), 60)).copy()
        power = time_frequency(sequence, 16, 4, 'hann', 'power')
        np.testing.assert_array_equal(power[::2], power[1::2])
        x = time_frequency(sequence, 16, 4, 'hann', 'complex')
        mean = x.mean(axis=(0, 2, 3), keepdims=True)
        scale = np.maximum(x.std(axis=(0, 2, 3), keepdims=True), 1e-6)
        state, _, _ = train_network(np.ascontiguousarray((x-mean)/scale), y, spec, c, 340, 80)
        net = network_for(spec, x.shape[1]); net.load_state_dict(state); net.eval()
        # New amplitudes, same sign relation; no stock data or outer feedback.
        heldout = time_frequency(sequence[:4]*1.7, 16, 4, 'hann', 'complex')
        with torch.inference_mode():
            predicted = net(torch.tensor((heldout-mean)/scale)).numpy() >= 0
        np.testing.assert_array_equal(predicted, y[:4])


if __name__ == "__main__":
    unittest.main()
