from __future__ import annotations

import itertools
import unittest

from src.task3.versions5.pipeline.diagnostics_selection import (
    FROZEN_POOL,
    backward_path,
    forward_path,
    pair_grid,
)


class StubScorer:
    """Objective where feature `a` is worth 3, `b` 2, `c` 1 and `d` is pure noise.

    The greedy loops only touch `columns`, `rmse` and `score`, so a stub is enough to
    pin the search order without fitting anything.
    """

    columns = ["a", "b", "c", "d"]
    VALUE = {"a": 3.0, "b": 2.0, "c": 1.0, "d": -0.5}

    def score(self, features):
        return {"pooled": {"rmse": self.rmse(features), "mae": 0.0}}

    def rmse(self, features):
        return 10.0 - sum(self.VALUE[name] for name in features)


class SearchOrderTests(unittest.TestCase):
    def setUp(self):
        self.scorer = StubScorer()

    def test_frozen_pool_is_the_eleven_registered_features(self):
        self.assertEqual(len(FROZEN_POOL), 11)
        self.assertEqual(len(set(FROZEN_POOL)), 11)
        self.assertIn("last30m_return", FROZEN_POOL)
        self.assertIn("overnight_gap", FROZEN_POOL)

    def test_forward_adds_the_best_feature_first_and_the_harmful_one_last(self):
        steps = forward_path(self.scorer)

        self.assertEqual([step["added"] for step in steps], ["a", "b", "c", "d"])
        self.assertEqual([step["n_features"] for step in steps], [1, 2, 3, 4])
        self.assertEqual(len(steps[0]["candidates"]), 4)
        self.assertAlmostEqual(min(step["rmse"] for step in steps), 4.0)

    def test_backward_starts_at_the_full_pool_and_drops_the_harmful_one_first(self):
        steps = backward_path(self.scorer)

        self.assertEqual(steps[0]["removed"], None)
        self.assertEqual(steps[0]["n_features"], 4)
        self.assertEqual([step["removed"] for step in steps[1:]], ["d", "c", "b"])
        self.assertEqual([step["n_features"] for step in steps], [4, 3, 2, 1])

    def test_pair_grid_covers_every_pair_and_reports_the_pairing_gain(self):
        grid = pair_grid(self.scorer)

        self.assertEqual(len(grid["pairs"]), len(list(itertools.combinations("abcd", 2))))
        self.assertEqual(grid["singles"]["a"], 7.0)
        best = grid["pairs"][0]
        self.assertEqual({best["feature_a"], best["feature_b"]}, {"a", "b"})
        self.assertAlmostEqual(best["gain_vs_best_single"], 2.0)


if __name__ == "__main__":
    unittest.main()
