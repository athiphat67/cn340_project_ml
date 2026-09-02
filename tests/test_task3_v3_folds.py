"""T1 contract tests for Task 3 v3 module M6 — fold machinery.

The tests exercise protocol 03b sections 6.3-6.8 without reading sealed row
values: folds and fit blocks are derived from ordered eligible trading dates.
"""

from __future__ import annotations

import unittest
from datetime import date

import pandas as pd

from src.task3.versions3.pipeline.errors import ContractError
from src.task3.versions3.pipeline.evaluate import folds
from src.task3.versions3.pipeline import paths
from src.task3.versions3.pipeline.io import registries


BREAK = date(2024, 3, 25)


def eligible_dates() -> dict[str, tuple[date, ...]]:
    regime_a = tuple(
        stamp.date()
        for stamp in pd.bdate_range(end="2024-03-22", periods=781)
    )
    regime_b = tuple(
        stamp.date()
        for stamp in pd.bdate_range(start="2024-03-25", periods=340)
    )
    shared = regime_a + regime_b
    return {"ADVANC": shared, "KBANK": shared}


class FoldGeneratorTest(unittest.TestCase):
    def setUp(self) -> None:
        self.days = eligible_dates()
        self.section = folds.build_fold_section(
            self.days,
            s0_eligible_counts={"ADVANC": 847, "KBANK": 850},
            target_derived_lookbacks=(1, 5, 22),
            target_horizon_days=0,
        )

    def test_policy_is_derived_from_the_registered_horizons(self) -> None:
        policy = self.section["policy"]
        self.assertEqual(policy["scheme"], "expanding_walk_forward_forward_only")
        self.assertEqual(policy["k_folds"], 3)
        self.assertEqual(policy["embargo_days"], 22)
        self.assertEqual(policy["purge_days"], 0)
        self.assertEqual(policy["fit_block_days"], 22)
        self.assertEqual(policy["embargo_derivation"]["target_derived_max_lookback"], 22)
        self.assertEqual(policy["sample_size"]["minimum_required_rows"], 576)

    def test_three_folds_cover_exactly_510_unique_dates(self) -> None:
        entries = self.section["folds"]
        self.assertEqual([entry["fold_id"] for entry in entries], ["F1", "F2", "F3"])
        self.assertEqual([entry["n_val"] for entry in entries], [170, 170, 170])
        self.assertEqual(
            [(entry["regime_a"], entry["regime_b"]) for entry in entries],
            [(170, 0), (0, 170), (0, 170)],
        )
        self.assertEqual(entries[1]["val_start"], BREAK.isoformat())

    def test_each_fold_is_split_into_eight_fit_blocks(self) -> None:
        blocks = self.section["fit_blocks"]
        self.assertEqual(len(blocks), 24)
        for fold_id in ("F1", "F2", "F3"):
            sizes = [entry["n_predict"] for entry in blocks if entry["fold_id"] == fold_id]
            self.assertEqual(sizes, [22, 22, 22, 22, 22, 22, 22, 16])
        self.assertEqual(sum(entry["n_predict"] for entry in blocks), 510)

    def test_first_block_counts_use_model_ready_s0_rows(self) -> None:
        first = self.section["fit_blocks"][0]
        self.assertEqual(first["n_train_model_b"], 589)
        self.assertEqual(
            first["n_train_model_a"],
            {"ADVANC": 1436, "KBANK": 1439},
        )
        self.assertEqual(first["staleness_min"], 23)
        self.assertEqual(first["staleness_max"], 44)

    def test_asof_is_the_end_of_the_training_day_in_bangkok(self) -> None:
        first = self.section["fit_blocks"][0]
        self.assertEqual(
            first["asof_ts"],
            f'{first["train_end"]}T23:59:59+07:00',
        )

    def test_v1_through_v8_structural_assertions_pass(self) -> None:
        results = folds.evaluate_assertions(self.section, self.days)
        self.assertEqual(set(results), {f"V{number}" for number in range(1, 9)})
        self.assertTrue(all(result.passed for result in results.values()))

    def test_symbol_calendar_drift_is_rejected(self) -> None:
        drifted = dict(self.days)
        drifted["KBANK"] = drifted["KBANK"][:-1]
        with self.assertRaises(ContractError) as caught:
            folds.build_fold_section(
                drifted,
                s0_eligible_counts={"ADVANC": 847, "KBANK": 850},
                target_derived_lookbacks=(1, 5, 22),
                target_horizon_days=0,
            )
        self.assertEqual(caught.exception.gate_id, "T10-G4_TIME_SPLIT")

    def test_purge_is_derived_from_the_target_horizon(self) -> None:
        self.assertEqual(folds.derive_purge_days(target_horizon_days=0), 0)
        self.assertEqual(folds.derive_purge_days(target_horizon_days=2), 2)


class CommittedFoldRegistryTest(unittest.TestCase):
    def setUp(self) -> None:
        root = paths.repo_root()
        self.registry = registries.load_split_registry(
            root / "src/task3/versions3/registries/split_registry.json"
        )
        self.section = self.registry.require_folds()

    def test_generated_f1_values_replace_the_old_m6_placeholders(self) -> None:
        first_fold = self.section["folds"][0]
        first_block = self.section["fit_blocks"][0]
        self.assertEqual(first_fold["val_start"], "2023-07-17")
        self.assertEqual(first_fold["embargo_start"], "2023-06-15")
        self.assertEqual(first_block["train_end"], "2023-06-14")
        self.assertEqual(first_block["n_train_model_b"], 589)
        self.assertEqual(
            first_block["n_train_model_a"],
            {"ADVANC": 1436, "KBANK": 1439},
        )

    def test_confirmation_keeps_the_sealed_window_closed(self) -> None:
        confirmation = self.section["confirmation"]
        self.assertEqual(confirmation["evaluation_split"], "S2_SEALED")
        self.assertEqual(confirmation["n_fits"], 1)
        self.assertEqual(
            confirmation["required_order"],
            ["confirm-predict", "lock-hash", "confirm-score"],
        )


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
