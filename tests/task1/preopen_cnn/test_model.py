from __future__ import annotations

import copy
import unittest

import numpy as np
import torch

from test_data import fixture
from src.task1.preopen_cnn.data import load_config
from src.task1.preopen_cnn.evaluate import candidates, chronological_splits, nested_evaluation
from src.task1.preopen_cnn.model import CausalCNN, early_stop_split, fit_candidate, predict_members, predict_probability


class ModelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.config, _, _, _, _, packs = fixture()
        cls.pack = packs["ADVANC"]
        cls.spec = candidates(cls.config)[0]

    def test_registered_search_has_24_cnn_and_18_tabular_candidates(self):
        specs = candidates(load_config())
        self.assertEqual(sum(s["kind"] == "cnn" for s in specs), 24)
        self.assertEqual(sum(s["kind"] == "tabular" for s in specs), 18)

    def test_encoder_is_causal_and_model_outputs_one_logit_per_sample(self):
        net = CausalCNN(8, width=4).eval()
        original = torch.randn(2, 8, 20)
        changed = original.clone()
        changed[:, :, 10:] = 999.
        with torch.inference_mode():
            np.testing.assert_array_equal(net.encode(original)[:, :, :10].numpy(), net.encode(changed)[:, :, :10].numpy())
            self.assertEqual(tuple(net(original).shape), (2,))

    def test_early_stopping_tail_is_inside_training_with_gap(self):
        training = np.arange(60)
        early, tail = early_stop_split(training, self.config)
        self.assertGreater(tail.min() - early.max(), self.config["gap_sessions"])
        self.assertLessEqual(tail.max(), training.max())
        with self.assertRaisesRegex(ValueError, "chronological"):
            early_stop_split([2, 1, 0], self.config)

    def test_seed_ensemble_repeatability_and_future_mutation(self):
        training = np.arange(60)
        fitted = fit_candidate(self.pack, training, self.spec, self.config)
        changed = copy.deepcopy(self.pack)
        changed.observations[self.pack.ends[training[-1]] + 1:] = 9999.
        changed.y[60:] = 0
        again = fit_candidate(changed, training, self.spec, self.config)
        for a, b in zip(fitted.states, again.states, strict=True):
            for name in a:
                np.testing.assert_array_equal(a[name].numpy(), b[name].numpy())
        members = predict_members(fitted, self.pack, [60, 61], self.config)
        self.assertEqual(members.shape, (2, 2))
        np.testing.assert_array_equal(members.mean(axis=0), predict_probability(fitted, self.pack, [60, 61], self.config))
        self.assertTrue(np.isfinite(members).all())

    def test_nested_workflows_and_seeds_use_identical_outer_dates(self):
        evaluation = nested_evaluation(self.pack, candidates(self.config), self.config)
        predictions = evaluation["predictions"]
        expected = predictions.loc[predictions.workflow == "selected_cnn", ["fold", "target_date", "target"]].reset_index(drop=True)
        self.assertEqual(len(expected), 20)
        for _, group in predictions.groupby("workflow", sort=False):
            from pandas.testing import assert_frame_equal
            assert_frame_equal(expected, group[["fold", "target_date", "target"]].reset_index(drop=True))
        for training, valid in chronological_splits(np.arange(len(self.pack)), self.config, inner=False):
            self.assertGreater(valid.min() - training.max(), self.config["gap_sessions"])
