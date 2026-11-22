from __future__ import annotations

import unittest

import pandas as pd

from src.task1.pooled_flip_v3.features import profile_columns
from src.task1.preopen_v2.train import _candidates, _features
from src.task1.preopen_v2.config import load_config


class PreopenV2TrainingTests(unittest.TestCase):
    def test_per_symbol_candidate_policies_match_researched_searches(self):
        config = load_config()
        self.assertEqual(len(_candidates("ADVANC", config)), 10)
        self.assertEqual(len(_candidates("KBANK", config)), 2)

    def test_nonconstant_selector_drops_only_training_constant_columns(self):
        frame = pd.DataFrame(0.0, index=range(4), columns=profile_columns("core"))
        frame["cutoff_parity"] = [0, 1, 0, 1]
        frame["prior_flip_20"] = [0.4, 0.4, 0.4, 0.4]
        self.assertEqual(
            _features("core", frame, "nonconstant"),
            ["cutoff_parity"],
        )


if __name__ == "__main__":
    unittest.main()
