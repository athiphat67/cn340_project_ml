import unittest
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.dummy import DummyRegressor
from sklearn.linear_model import Ridge
from sklearn.preprocessing import RobustScaler

from src.task3.versions2.v2_06_preprocess import (
    FitScopeJournal,
    FitScopeProbe,
    NonFiniteFeatureError,
    PreprocessingError,
    as_model_matrix,
    assert_finite,
    build_pipeline,
    column_transformer,
    fold_windows,
    prove_fold_scope,
    roundtrip_max_delta,
    scope_violations,
)
from src.task3.versions2.v2_07_train import (
    GATE3_MEDIAN_SKILL,
    KEEP_MARGIN,
    SIMPLICITY_MARGIN,
    TRIAL_BUDGET,
    TRIAL_CAP,
    TrainingError,
    _number,
    behavioral_checks,
    build_estimator,
    decide_bundle,
    fold_metrics,
    run_trial,
    trial_summary,
)

REPO = Path(__file__).resolve().parents[1]
COLUMNS = ["last_eligible_close", "last_bar_move_ticks"]


def sample_frame(days: int = 24, symbols: tuple[str, ...] = ("KBANK",)) -> pd.DataFrame:
    """A minimal feature frame with the columns the screen actually reads."""
    rows = []
    for symbol in symbols:
        day = date(2025, 6, 5)
        for index in range(days):
            anchor = 100.0 + 0.25 * index
            move = float(index % 5) - 2.0
            gap = -0.1 * move
            rows.append(
                {
                    "symbol": symbol,
                    "trade_date": day,
                    "last_eligible_close": anchor,
                    "last_bar_move_ticks": move,
                    "official_close": anchor + gap,
                    "target_gap": gap,
                }
            )
            day += timedelta(days=1)
    return pd.DataFrame(rows)


def windows_over(frame: pd.DataFrame, fit_days: int) -> list[dict]:
    dates = sorted(frame["trade_date"].unique())
    return [
        {"fold": 1, "fit": set(dates[:fit_days]), "validation": set(dates[fit_days:])},
    ]


class PipelineStructureTests(unittest.TestCase):
    def test_scaled_and_passthrough_families_follow_the_section_13_table(self):
        scaled = column_transformer("ridge", COLUMNS).transformers[0][1]
        trees = column_transformer("gradient_boosting", COLUMNS).transformers[0][1]
        self.assertIsInstance(scaled, RobustScaler)
        self.assertEqual(trees, "passthrough")
        with self.assertRaises(PreprocessingError):
            column_transformer("lstm", COLUMNS)

    def test_pipeline_has_no_imputer_and_keeps_the_probe_ahead_of_the_transformers(self):
        pipeline = build_pipeline("ridge", COLUMNS, Ridge(alpha=1.0))
        self.assertEqual([name for name, _ in pipeline.steps], ["scope", "columns", "model"])
        self.assertIsInstance(pipeline.named_steps["scope"], FitScopeProbe)
        self.assertIsInstance(pipeline.named_steps["columns"], ColumnTransformer)
        flat = repr(pipeline).lower()
        self.assertNotIn("imputer", flat)

    def test_the_probe_is_an_identity_step(self):
        frame = sample_frame(days=4)
        matrix = as_model_matrix(frame, COLUMNS)
        passed = FitScopeProbe("columns", None).fit(matrix).transform(matrix)
        pd.testing.assert_frame_equal(passed, matrix)

    def test_a_non_finite_matrix_raises_instead_of_being_repaired(self):
        frame = sample_frame(days=4)
        frame.loc[1, "last_bar_move_ticks"] = np.inf
        with self.assertRaises(NonFiniteFeatureError) as raised:
            assert_finite(as_model_matrix(frame, COLUMNS))
        self.assertIn("last_bar_move_ticks", str(raised.exception))

    def test_duplicate_keys_cannot_reach_a_model(self):
        frame = pd.concat([sample_frame(days=2), sample_frame(days=2)], ignore_index=True)
        with self.assertRaises(PreprocessingError):
            as_model_matrix(frame, COLUMNS)


class FitScopeProofTests(unittest.TestCase):
    def setUp(self):
        self.frame = sample_frame()
        self.window = windows_over(self.frame, fit_days=16)[0]

    def test_a_clean_fold_records_a_fit_and_a_transform_and_reports_no_violation(self):
        scope, _, _ = prove_fold_scope(
            self.frame, COLUMNS, "ridge", "KBANK", self.window
        )
        self.assertEqual(scope["status"], "PASS")
        self.assertEqual(scope["violations"], [])
        stages = {(item["stage"], item["call"]) for item in scope["transformer_calls"]}
        self.assertIn(("fit", "fit"), stages)
        self.assertIn(("predict", "transform"), stages)
        self.assertNotIn(("predict", "fit"), stages)

    def test_the_proof_fails_when_a_transformer_is_fitted_on_fold_validation_rows(self):
        journal = FitScopeJournal()
        pipeline = build_pipeline("ridge", COLUMNS, DummyRegressor(), journal)
        leaked = self.frame[self.frame["trade_date"].isin(self.window["validation"])]
        with journal.staged("fit"):
            pipeline.fit(as_model_matrix(leaked, COLUMNS), leaked["target_gap"].to_numpy(float))
        violations = scope_violations(journal, self.window["fit"], self.window["validation"])
        self.assertTrue(violations)
        self.assertTrue(any("outside its window" in item["reason"] for item in violations))

    def test_the_proof_fails_when_a_transformer_is_fitted_at_predict_time(self):
        journal = FitScopeJournal()
        pipeline = build_pipeline("ridge", COLUMNS, DummyRegressor(), journal)
        fit_rows = self.frame[self.frame["trade_date"].isin(self.window["fit"])]
        with journal.staged("fit"):
            pipeline.fit(as_model_matrix(fit_rows, COLUMNS), fit_rows["target_gap"].to_numpy(float))
        with journal.staged("predict"):
            pipeline.fit(as_model_matrix(fit_rows, COLUMNS), fit_rows["target_gap"].to_numpy(float))
        violations = scope_violations(journal, self.window["fit"], self.window["validation"])
        self.assertTrue(any("fitted while predicting" in item["reason"] for item in violations))

    def test_a_silent_probe_is_reported_rather_than_passing_by_default(self):
        self.assertTrue(scope_violations(FitScopeJournal(), set(), set()))

    def test_a_reloaded_pipeline_predicts_the_same_values(self):
        _, pipeline, matrix = prove_fold_scope(
            self.frame, COLUMNS, "ridge", "KBANK", self.window, Ridge(alpha=1.0)
        )
        self.assertLess(roundtrip_max_delta(pipeline, matrix), 1e-12)

    def test_fold_windows_carry_the_fold_boundaries_as_date_sets(self):
        folds = fold_windows(
            [{"fold": 1, "fit_dates": ["2025-06-05"], "validation_dates": ["2025-06-06"]}]
        )
        self.assertEqual(folds[0]["fit"], {date(2025, 6, 5)})
        self.assertEqual(folds[0]["validation"], {date(2025, 6, 6)})


class MetricTests(unittest.TestCase):
    def test_a_zero_gap_prediction_scores_exactly_the_b1_baseline(self):
        anchor = np.array([100.0, 101.0, 102.0])
        target_gap = np.array([0.5, -0.5, 1.0])
        actual = anchor + target_gap
        metrics = fold_metrics(actual, anchor, anchor, np.zeros(3), target_gap, mase_scale=1.0)
        self.assertAlmostEqual(metrics["skill_vs_b1"], 0.0)
        self.assertAlmostEqual(metrics["mae_level"], metrics["mae_b1_level"])

    def test_a_perfect_gap_prediction_scores_skill_one(self):
        anchor = np.array([100.0, 101.0])
        target_gap = np.array([0.5, -0.5])
        actual = anchor + target_gap
        metrics = fold_metrics(actual, actual, anchor, target_gap, target_gap, mase_scale=0.5)
        self.assertAlmostEqual(metrics["skill_vs_b1"], 1.0)
        self.assertAlmostEqual(metrics["mae_level"], 0.0)
        self.assertAlmostEqual(metrics["mase"], 0.0)

    def test_an_undefined_metric_is_null_rather_than_nan(self):
        self.assertIsNone(_number(float("nan")))
        anchor = np.array([100.0, 101.0])
        target_gap = np.array([0.0, 0.0])
        metrics = fold_metrics(anchor, anchor, anchor, np.zeros(2), target_gap, mase_scale=1.0)
        self.assertIsNone(metrics["corr_gap"])
        self.assertIsNone(metrics["dir_acc_gap"])

    def test_behavioral_checks_catch_a_broken_reconstruction(self):
        anchor = np.array([100.0, 100.0])
        gap = np.array([0.5, 0.5])
        self.assertTrue(behavioral_checks(anchor + gap, anchor, gap)["reconstruction_ok"])
        self.assertFalse(behavioral_checks(anchor + gap + 1e-6, anchor, gap)["reconstruction_ok"])

    def test_predictions_far_from_the_anchor_leave_the_allowed_band(self):
        anchor = np.array([100.0])
        self.assertFalse(behavioral_checks(np.array([300.0]), anchor, np.array([200.0]))["predictions_in_band"])


class TrialTests(unittest.TestCase):
    def test_a_trial_scores_every_fold_and_keeps_the_b1_sample_keys(self):
        frame = sample_frame()
        windows = windows_over(frame, fit_days=16)
        run = run_trial(
            frame, windows, symbol="KBANK", family="ridge", bundle="BUNDLE_FOCUS",
            columns=COLUMNS, config={"config_id": "ridge-a1", "params": {"alpha": 1.0}},
            seed=42, mase_scale=0.5,
        )
        self.assertEqual(run["status"], "ok")
        self.assertEqual(len(run["folds"]), 1)
        self.assertTrue(all(item["equal"] for item in run["sample_key_parity"]))
        self.assertEqual(run["fit_scope_violations"], [])
        self.assertEqual(len(run["oof"]), 8)

    def test_a_failing_run_is_recorded_rather_than_raised(self):
        frame = sample_frame()
        windows = windows_over(frame, fit_days=16)
        run = run_trial(
            frame, windows, symbol="KBANK", family="ridge", bundle="BUNDLE_FOCUS",
            columns=COLUMNS, config={"config_id": "bad", "params": {"alpha": "not-a-number"}},
            seed=42, mase_scale=0.5,
        )
        self.assertEqual(run["status"], "failed")
        self.assertIsNotNone(run["failure"])

    def test_an_unknown_family_cannot_enter_the_screen(self):
        with self.assertRaises(TrainingError):
            build_estimator("lstm", {}, 42)


def synthetic_runs(skills_by_seed: dict[int, list[float]]) -> list[dict]:
    return [
        {
            "status": "ok",
            "seed": seed,
            "folds": [
                {"fold": index + 1, "skill_vs_b1": value, "mae_level": 1.0,
                 "mae_b1_level": 1.0, "b1_equivalent": False}
                for index, value in enumerate(values)
            ],
        }
        for seed, values in skills_by_seed.items()
    ]


class Gate3Tests(unittest.TestCase):
    def test_gate_three_passes_only_with_skill_stability_and_seed_agreement(self):
        summary = trial_summary(synthetic_runs({42: [0.03, 0.03, 0.03, 0.03]}))
        self.assertEqual(summary["gate3"]["status"], "PASS")
        self.assertEqual(summary["gate3"]["positive_folds"], 4)
        self.assertEqual(summary["gate3"]["seed_std"], 0.0)

    def test_two_negative_folds_fail_the_stability_requirement(self):
        summary = trial_summary(synthetic_runs({42: [0.30, 0.30, -0.01, -0.01]}))
        self.assertEqual(summary["gate3"]["positive_folds"], 2)
        self.assertFalse(summary["gate3"]["positive_folds_passes"])
        self.assertEqual(summary["gate3"]["status"], "FAIL")

    def test_a_median_below_the_practical_threshold_fails_even_when_every_fold_is_positive(self):
        summary = trial_summary(synthetic_runs({42: [0.01, 0.01, 0.01, 0.01]}))
        self.assertEqual(summary["gate3"]["positive_folds"], 4)
        self.assertLess(summary["gate3"]["median_skill_fold_x_seed"], GATE3_MEDIAN_SKILL)
        self.assertEqual(summary["gate3"]["status"], "FAIL")

    def test_seed_disagreement_fails_the_gate(self):
        summary = trial_summary(
            synthetic_runs({42: [0.10, 0.10, 0.10, 0.10], 43: [0.03, 0.03, 0.03, 0.03],
                            44: [0.03, 0.03, 0.03, 0.03]})
        )
        self.assertGreater(summary["gate3"]["seed_std"], 0.02)
        self.assertFalse(summary["gate3"]["seed_std_passes"])
        self.assertEqual(summary["gate3"]["status"], "FAIL")

    def test_a_trial_with_no_completed_run_reports_failure(self):
        self.assertEqual(trial_summary([{"status": "failed", "folds": []}])["status"], "failed")


def skill_table(**bundles: tuple[float, int]) -> dict:
    return {
        name: {
            "median_skill": skill,
            "n_features": size,
            "fold_median_skill": {str(fold): skill for fold in range(1, 5)},
            "gate3": "FAIL",
            "by_family": {"ridge": {"median_skill": skill}},
        }
        for name, (skill, size) in bundles.items()
    }


class BundleDecisionTests(unittest.TestCase):
    def test_a_gain_below_the_margin_stops_the_chain(self):
        table = skill_table(
            BUNDLE_F0=(0.10, 3), BUNDLE_F1=(0.102, 9), BUNDLE_F2=(0.30, 14), BUNDLE_F3=(0.40, 17)
        )
        decision = decide_bundle(table, nulls_pass=True)
        self.assertLess(table["BUNDLE_F1"]["median_skill"] - table["BUNDLE_F0"]["median_skill"],
                        KEEP_MARGIN)
        self.assertEqual(decision["chain_winner"], "BUNDLE_F0")

    def test_a_gain_that_costs_two_folds_is_not_kept(self):
        table = skill_table(BUNDLE_F0=(0.10, 3), BUNDLE_F1=(0.20, 9))
        table["BUNDLE_F0"]["fold_median_skill"] = {"1": 0.10, "2": 0.10, "3": 0.10, "4": 0.10}
        table["BUNDLE_F1"]["fold_median_skill"] = {"1": 0.60, "2": 0.09, "3": 0.09, "4": 0.20}
        decision = decide_bundle(table, nulls_pass=True)
        self.assertEqual(decision["chain"][0]["folds_worse_count"], 2)
        self.assertFalse(decision["chain"][0]["keep"])
        self.assertEqual(decision["chain_winner"], "BUNDLE_F0")

    def test_the_smaller_bundle_wins_a_tie_within_the_simplicity_margin(self):
        table = skill_table(BUNDLE_F0=(0.10, 3), BUNDLE_FOCUS=(0.102, 5))
        decision = decide_bundle(table, nulls_pass=True)
        self.assertEqual(decision["best_by_skill"], "BUNDLE_FOCUS")
        self.assertEqual(decision["selected_bundle"], "BUNDLE_F0")

    def test_focus_beats_f4_when_it_is_close_and_much_smaller(self):
        table = skill_table(
            BUNDLE_F0=(0.10, 3), BUNDLE_F1=(0.12, 9), BUNDLE_F2=(0.14, 14),
            BUNDLE_F3=(0.16, 17), BUNDLE_F4=(0.20, 19), BUNDLE_FOCUS=(0.198, 5),
        )
        decision = decide_bundle(table, nulls_pass=True)
        self.assertIn("BUNDLE_F4", decision["candidates"])
        self.assertLessEqual(
            table["BUNDLE_F4"]["median_skill"] - table["BUNDLE_FOCUS"]["median_skill"],
            SIMPLICITY_MARGIN,
        )
        self.assertEqual(decision["selected_bundle"], "BUNDLE_FOCUS")

    def test_f4_cannot_be_kept_when_its_features_failed_their_nulls(self):
        table = skill_table(
            BUNDLE_F0=(0.10, 3), BUNDLE_F1=(0.12, 9), BUNDLE_F2=(0.14, 14),
            BUNDLE_F3=(0.16, 17), BUNDLE_F4=(0.30, 19),
        )
        blocked = decide_bundle(table, nulls_pass=False)
        self.assertFalse(blocked["phenomenon_step_f3_to_f4"]["keep"])
        self.assertNotIn("BUNDLE_F4", blocked["candidates"])
        self.assertTrue(decide_bundle(table, nulls_pass=True)["phenomenon_step_f3_to_f4"]["keep"])


class BudgetTests(unittest.TestCase):
    def test_the_screen_and_the_phenomenon_block_fit_inside_the_cap(self):
        self.assertEqual(sum(TRIAL_BUDGET.values()), TRIAL_CAP)
        self.assertEqual(TRIAL_BUDGET["bundle_screen"], 8)
        self.assertEqual(TRIAL_BUDGET["phenomenon_block"], 4)


if __name__ == "__main__":
    unittest.main()
