from __future__ import annotations

import unittest

import numpy as np

from src.task3.versions5.pipeline.models import (
    OrdinaryLeastSquares,
    inverse_target,
    make_extratrees_anchor,
    make_ridge_anchor,
    no_change_prediction,
    predict_training_mean,
    transform_target,
)


class TargetRepresentationTests(unittest.TestCase):
    def test_every_target_round_trips_to_official_close(self):
        cutoff = np.array([100.0, 200.0])
        official = np.array([101.0, 198.0])
        for name in ("T0_RAW_CLOSE", "T1_GAP", "T2_SIMPLE_RETURN", "T3_LOG_RETURN"):
            transformed = transform_target(name, official, cutoff)
            np.testing.assert_allclose(inverse_target(name, transformed, cutoff), official)

    def test_zero_move_maps_to_no_change_for_relative_targets(self):
        cutoff = np.array([100.0, 200.0])
        for name in ("T1_GAP", "T2_SIMPLE_RETURN", "T3_LOG_RETURN"):
            np.testing.assert_allclose(transform_target(name, cutoff, cutoff), 0.0)


class BaselineTests(unittest.TestCase):
    def test_no_change_and_training_mean_follow_the_frozen_contract(self):
        cutoff = np.array([100.0, 110.0])
        np.testing.assert_array_equal(no_change_prediction(cutoff), cutoff)
        target_train = np.array([-1.0, 1.0, 3.0])
        prediction = predict_training_mean(
            "T1_GAP", target_train, cutoff_prices=cutoff
        )
        np.testing.assert_allclose(prediction, cutoff + 1.0)

    def test_ols_uses_intercept_and_pseudoinverse_without_scaling(self):
        x = np.array([[0.0], [1.0], [2.0]])
        y = np.array([1.0, 3.0, 5.0])
        model = OrdinaryLeastSquares().fit(x, y)
        np.testing.assert_allclose(model.predict(np.array([[3.0]])), [7.0])


class AnchorTests(unittest.TestCase):
    def test_ridge_scaler_is_fit_on_training_rows_only(self):
        model = make_ridge_anchor()
        model.fit(np.array([[0.0], [2.0]]), np.array([0.0, 1.0]))
        self.assertEqual(model.named_steps["scale"].mean_[0], 1.0)

    def test_extratrees_parameters_and_seed_are_frozen(self):
        model = make_extratrees_anchor(seed=340)
        self.assertEqual(model.random_state, 340)
        self.assertEqual(model.n_estimators, 300)
        self.assertEqual(model.min_samples_leaf, 5)
        self.assertEqual(model.n_jobs, 1)


if __name__ == "__main__":
    unittest.main()
