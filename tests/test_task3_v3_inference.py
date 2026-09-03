"""Contract tests for Task 3 v3 M9 inference and deterministic selection."""

from __future__ import annotations

import unittest

import numpy as np
import pandas as pd

from src.task3.versions3.pipeline.evaluate import inference


def score_frame(candidate_scale: float = 0.6) -> pd.DataFrame:
    rows: list[dict[str, object]] = []
    for fold_index, fold_id in enumerate(("F1", "F2", "F3")):
        for offset in range(30):
            b0_error = 1.0 + ((offset + fold_index) % 5) / 10.0
            error = candidate_scale * b0_error
            rows.append(
                {
                    "fold_id": fold_id,
                    "squared_error": error**2,
                    "b0_squared_error": b0_error**2,
                }
            )
    return pd.DataFrame(rows)


class StationaryBootstrapTest(unittest.TestCase):
    def test_fold_local_indices_are_deterministic_and_preserve_fold_sizes(self) -> None:
        folds = np.repeat(np.array(["F1", "F2", "F3"], dtype=object), 12)
        first = inference.stationary_bootstrap_indices(
            folds,
            replications=25,
            expected_block_length=22,
            random_state=3403,
        )
        second = inference.stationary_bootstrap_indices(
            folds,
            replications=25,
            expected_block_length=22,
            random_state=3403,
        )
        np.testing.assert_array_equal(first, second)
        self.assertEqual(first.shape, (25, 36))
        for draw in first:
            for start, stop in ((0, 12), (12, 24), (24, 36)):
                self.assertTrue(bool(((draw[start:stop] >= start) & (draw[start:stop] < stop)).all()))

    def test_paired_bootstrap_reports_positive_skill_for_a_strong_candidate(self) -> None:
        result = inference.paired_bootstrap(
            score_frame(),
            replications=1_000,
            expected_block_length=22,
            random_state=3403,
        )
        self.assertGreater(result["r2_os"]["point"], 0.02)
        self.assertGreater(result["r2_os"]["ci95"][0], 0.0)
        self.assertGreater(result["delta_rmse"]["point"], 0.0)
        self.assertEqual(result["valid_replications"], 1_000)

    def test_zero_observed_b0_denominator_is_inconclusive(self) -> None:
        scores = score_frame()
        scores["b0_squared_error"] = 0.0
        result = inference.paired_bootstrap(
            scores, replications=100, random_state=3403
        )
        decision = inference.development_decision(scores, bootstrap=result)
        self.assertEqual(result["status"], "INCONCLUSIVE_DENOM_ZERO")
        self.assertEqual(result["valid_replications"], 0)
        self.assertEqual(decision["status"], "INCONCLUSIVE")


class DecisionRuleTest(unittest.TestCase):
    def test_candidate_is_eligible_only_when_every_rule_passes(self) -> None:
        decision = inference.development_decision(
            score_frame(),
            bootstrap={"r2_os": {"point": 0.64, "ci95": [0.30, 0.80]}},
        )
        self.assertEqual(decision["status"], "DEV_ELIGIBLE")
        self.assertEqual(decision["positive_folds"], 3)
        self.assertGreater(decision["leave_best_fold_out_r2_os"], 0.0)

    def test_ranking_uses_rmse_then_ladder_order(self) -> None:
        champion = inference.select_champion(
            [
                {"config_id": "C08", "status": "DEV_ELIGIBLE", "rmse_raw": 0.50},
                {"config_id": "C05", "status": "DEV_ELIGIBLE", "rmse_raw": 0.50},
                {"config_id": "C06", "status": "NOT_SUPPORTED", "rmse_raw": 0.40},
            ]
        )
        self.assertEqual(champion["config_id"], "C05")

    def test_no_eligible_candidate_falls_back_to_random_walk(self) -> None:
        champion = inference.select_champion(
            [{"config_id": "C05", "status": "NOT_SUPPORTED", "rmse_raw": 0.4}]
        )
        self.assertEqual(champion["config_id"], "C00")
        self.assertEqual(champion["algorithm"], "B0_RW")


class SecondaryDiagnosticTest(unittest.TestCase):
    def test_dm_hln_reports_the_registered_hac_lag(self) -> None:
        scores = score_frame(candidate_scale=0.8)
        result = inference.dm_hln(scores)
        self.assertEqual(result["status"], "OK")
        self.assertEqual(result["horizon"], 1)
        self.assertEqual(result["hac_lag"], 3)
        self.assertLess(result["p_value_one_sided"], 0.05)

    def test_holm_adjustment_is_monotone_in_sorted_p_values(self) -> None:
        adjusted = inference.holm_adjust({"ADVANC": 0.01, "KBANK": 0.04, "OTHER": 0.03})
        self.assertAlmostEqual(adjusted["ADVANC"], 0.03)
        self.assertAlmostEqual(adjusted["OTHER"], 0.06)
        self.assertAlmostEqual(adjusted["KBANK"], 0.06)


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
