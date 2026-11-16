"""T2 metamorphic tests for M6 fit-block scope (protocol T10-G3)."""

from __future__ import annotations

import unittest

import pandas as pd

from src.task3.versions3.pipeline.build.transforms import fit_standardizer
from src.task3.versions3.pipeline.evaluate import folds
from src.task3.versions3.pipeline.gates import leakage
from src.task3.versions3.pipeline.gates.report import STATUS_PASS

from tests.test_task3_v3_folds import eligible_dates


class RealFitBlockScopeTest(unittest.TestCase):
    def setUp(self) -> None:
        self.days = eligible_dates()
        self.section = folds.build_fold_section(
            self.days,
            s0_eligible_counts={"ADVANC": 3, "KBANK": 3},
            target_derived_lookbacks=(1, 5, 22),
            target_horizon_days=0,
        )
        s0 = tuple(stamp.date() for stamp in pd.bdate_range(end="2020-12-30", periods=3))
        all_days = s0 + self.days["ADVANC"]
        self.frame = pd.DataFrame(
            {
                "symbol": pd.Series(["ADVANC"] * len(all_days), dtype="string"),
                "trade_date": all_days,
                "split_id": pd.Series(
                    ["S0_SILVER_TRAIN"] * len(s0)
                    + ["S1_GOLD_DEV"] * len(self.days["ADVANC"]),
                    dtype="string",
                ),
                "fallback_layer": pd.Series([1] * len(all_days), dtype="int64"),
                "f0_ret_30m": pd.Series(range(len(all_days)), dtype="float64"),
            }
        )

    def test_model_b_scope_contains_only_eligible_s1_training_rows(self) -> None:
        block = self.section["fit_blocks"][0]
        training = folds.training_partition(self.frame, block, model_variant="B")
        self.assertEqual(len(training), block["n_train_model_b"])
        self.assertEqual(set(training["split_id"]), {"S1_GOLD_DEV"})
        self.assertLessEqual(training["trade_date"].max().isoformat(), block["train_end"])

    def test_model_a_adds_only_model_ready_s0_rows(self) -> None:
        block = self.section["fit_blocks"][0]
        training = folds.training_partition(self.frame, block, model_variant="A")
        self.assertEqual(len(training), block["n_train_model_a"]["ADVANC"])
        self.assertEqual(set(training["split_id"]), {"S0_SILVER_TRAIN", "S1_GOLD_DEV"})

    def test_fallback_rows_are_excluded_from_fit_not_prediction(self) -> None:
        block = self.section["fit_blocks"][0]
        bad_day = self.frame.loc[
            self.frame["split_id"].eq("S1_GOLD_DEV"), "trade_date"
        ].iloc[0]
        self.frame.loc[self.frame["trade_date"].eq(bad_day), "fallback_layer"] = 2
        training = folds.training_partition(self.frame, block, model_variant="B")
        prediction = folds.prediction_partition(self.frame, block)
        self.assertNotIn(bad_day, set(training["trade_date"]))
        self.assertEqual(len(prediction), block["n_predict"])

    def test_perturbing_every_row_outside_scope_cannot_move_parameters(self) -> None:
        block = self.section["fit_blocks"][0]
        scope = folds.fit_scope(self.frame, block, model_variant="B")
        baseline = fit_standardizer(self.frame, ["f0_ret_30m"], scope)

        perturbed = self.frame.copy()
        outside = [
            (str(row.symbol), row.trade_date) not in scope.keys
            for row in perturbed.itertuples(index=False)
        ]
        perturbed.loc[outside, "f0_ret_30m"] += 1_000_000.0
        after = fit_standardizer(perturbed, ["f0_ret_30m"], scope)
        self.assertEqual(after.params, baseline.params)

    def test_fit_scope_gate_uses_all_real_m6_blocks(self) -> None:
        verdict = leakage.gate_fit_scope(
            samples={"ADVANC": self.frame}, fold_section=self.section
        )
        self.assertEqual(verdict.status, STATUS_PASS)
        self.assertEqual(verdict.coverage, "M6_SCOPE")
        self.assertEqual(verdict.evidence["ADVANC"]["n_fit_blocks"], 24)

    def test_time_split_gate_reports_v1_through_v8(self) -> None:
        verdict = leakage.gate_time_split(
            fold_section=self.section,
            samples={"ADVANC": self.frame},
        )
        self.assertEqual(verdict.status, STATUS_PASS)
        self.assertEqual(verdict.coverage, "M6_SCOPE")
        self.assertEqual(
            {item.name for item in verdict.checks},
            {f"V{number}" for number in range(1, 9)},
        )


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
