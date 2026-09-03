import hashlib
import pickle
import unittest
from datetime import date, timedelta

import numpy as np
import pandas as pd
from sklearn.ensemble import GradientBoostingRegressor, RandomForestRegressor
from sklearn.linear_model import Ridge
from sklearn.neural_network import MLPRegressor

from src.task3.versions2.v2_06_preprocess import (
    FitScopeJournal,
    as_model_matrix,
    build_pipeline,
)
from src.task3.versions2.v2_07_train import (
    TRIAL_BUDGET,
    TRIAL_CAP,
    TrainingError,
    build_estimator,
    run_trial,
)
from src.task3.versions2.v2_08_select import (
    FAMILY_COMPLEXITY,
    FAMILY_SCREEN_CONFIGS,
    INELIGIBLE_STAGES,
    MAX_CONFIGS_PER_FAMILY,
    MAX_TUNED_FAMILIES,
    MAX_TUNING_TRIALS,
    PRIMARY_TIE_MARGIN,
    SEARCH_SPACE,
    _params_json,
    _slice_thresholds,
    choose_primary,
)

COLUMNS = ["last_eligible_close", "last_bar_move_ticks"]


def sample_frame(days: int = 24, symbols: tuple[str, ...] = ("KBANK",)) -> pd.DataFrame:
    rows = []
    for offset, symbol in enumerate(symbols):
        day = date(2025, 6, 5)
        for index in range(days):
            anchor = 100.0 + 50.0 * offset + 0.25 * index
            move = float(index % 5) - 2.0
            gap = -0.1 * move
            rows.append(
                {
                    "symbol": symbol,
                    "trade_date": day,
                    "last_eligible_close": anchor,
                    "last_bar_move_ticks": move,
                    "pre_cutoff_realized_vol": 0.001 * (index % 7 + 1),
                    "n_flat_bars_pre_cutoff": float(index % 6),
                    "official_close": anchor + gap,
                    "target_gap": gap,
                }
            )
            day += timedelta(days=1)
    return pd.DataFrame(rows)


def one_window(frame: pd.DataFrame, fit_days: int) -> list[dict]:
    dates = sorted(frame["trade_date"].unique())
    return [{"fold": 1, "fit": set(dates[:fit_days]), "validation": set(dates[fit_days:])}]


RIDGE = {"config_id": "ridge-a1", "params": {"alpha": 1.0, "fit_intercept": False}}


class FamilyTests(unittest.TestCase):
    def test_all_four_section_14_1_families_are_buildable(self):
        for family, expected in (
            ("ridge", Ridge),
            ("gradient_boosting", GradientBoostingRegressor),
            ("random_forest", RandomForestRegressor),
            ("mlp", MLPRegressor),
        ):
            estimator = build_estimator(family, FAMILY_SCREEN_CONFIGS[family]["params"], 42)
            self.assertIsInstance(estimator, expected)

    def test_mlp_cannot_use_early_stopping(self):
        params = dict(FAMILY_SCREEN_CONFIGS["mlp"]["params"], early_stopping=True)
        with self.assertRaises(TrainingError) as raised:
            build_estimator("mlp", params, 42)
        self.assertIn("chronological", str(raised.exception))

    def test_the_screened_mlp_stays_inside_the_section_14_2_envelope(self):
        params = FAMILY_SCREEN_CONFIGS["mlp"]["params"]
        self.assertEqual(params["hidden_layer_sizes"], (64, 32))
        self.assertFalse(params["early_stopping"])
        self.assertIn("alpha", params)
        self.assertNotIn("validation_fraction", params)
        self.assertNotIn("n_iter_no_change", params)

    def test_a_fifth_family_is_rejected(self):
        with self.assertRaises(TrainingError):
            build_estimator("lstm", {}, 42)


class SearchSpaceTests(unittest.TestCase):
    def test_every_family_has_a_frozen_ordered_space_within_its_cap(self):
        self.assertEqual(sorted(SEARCH_SPACE), sorted(FAMILY_SCREEN_CONFIGS))
        for family, configs in SEARCH_SPACE.items():
            self.assertLessEqual(len(configs), MAX_CONFIGS_PER_FAMILY, family)
            ids = [item["config_id"] for item in configs]
            self.assertEqual(len(ids), len(set(ids)), family)

    def test_the_tuning_caps_cannot_exceed_the_section_14_3_allowance(self):
        self.assertLessEqual(MAX_TUNED_FAMILIES * MAX_CONFIGS_PER_FAMILY, MAX_TUNING_TRIALS)
        self.assertEqual(MAX_TUNING_TRIALS, TRIAL_BUDGET["tuning"])

    def test_the_whole_budget_still_lands_on_the_cap(self):
        self.assertEqual(sum(TRIAL_BUDGET.values()), TRIAL_CAP)

    def test_every_mlp_config_keeps_early_stopping_off(self):
        for config in SEARCH_SPACE["mlp"]:
            self.assertFalse(config["params"]["early_stopping"])

    def test_params_are_json_ready(self):
        rendered = _params_json(SEARCH_SPACE["mlp"][0]["params"])
        self.assertEqual(rendered["hidden_layer_sizes"], [64, 32])
        self.assertNotIsInstance(rendered["hidden_layer_sizes"], tuple)


def candidate(family: str, config_id: str, skill: float, n_features: int = 3,
              stage: str = "family_screen") -> dict:
    return {"family": family, "config_id": config_id, "median_skill_vs_b1": skill,
            "n_features": n_features, "stage": stage}


class PrimaryChoiceTests(unittest.TestCase):
    def test_the_best_train_cv_skill_wins_outright(self):
        chosen = choose_primary([
            candidate("ridge", "a", -0.09),
            candidate("random_forest", "b", -0.02),
        ])
        self.assertEqual(chosen["config_id"], "b")

    def test_within_the_tie_margin_the_simpler_family_wins(self):
        chosen = choose_primary([
            candidate("ridge", "simple", -0.0215),
            candidate("mlp", "complex", -0.0200),
        ])
        self.assertLess(0.0215 - 0.0200, PRIMARY_TIE_MARGIN)
        self.assertEqual(chosen["config_id"], "simple")

    def test_outside_the_tie_margin_complexity_does_not_rescue_the_simpler_model(self):
        chosen = choose_primary([
            candidate("ridge", "simple", -0.030),
            candidate("mlp", "complex", -0.020),
        ])
        self.assertEqual(chosen["config_id"], "complex")

    def test_the_complexity_order_covers_every_family(self):
        self.assertEqual(sorted(FAMILY_COMPLEXITY), sorted(FAMILY_SCREEN_CONFIGS))
        self.assertEqual(min(FAMILY_COMPLEXITY, key=FAMILY_COMPLEXITY.get), "ridge")

    def test_the_price_level_diagnostic_can_never_be_promoted(self):
        self.assertIn("price_level_diagnostic", INELIGIBLE_STAGES)


class PreRegisteredDiagnosticTests(unittest.TestCase):
    def test_a_pooled_trial_fits_on_both_symbols_and_scores_one(self):
        frame = sample_frame(symbols=("KBANK", "ADVANC"))
        windows = one_window(frame, fit_days=16)
        run = run_trial(
            frame, windows, symbol="KBANK", family="ridge", bundle="BUNDLE_FOCUS",
            columns=COLUMNS, config=RIDGE, seed=42, mase_scale=0.5,
            categorical=("symbol",), pooled=True,
        )
        self.assertEqual(run["status"], "ok")
        self.assertEqual(run["fit_scope_violations"], [])
        self.assertEqual(set(run["oof"]["symbol"]), {"KBANK"})
        self.assertEqual(run["folds"][0]["n"], 8)

    def test_a_level_model_derives_its_gap_from_the_predicted_close(self):
        frame = sample_frame()
        windows = one_window(frame, fit_days=16)
        run = run_trial(
            frame, windows, symbol="KBANK", family="ridge", bundle="BUNDLE_F0",
            columns=COLUMNS, config=RIDGE, seed=42, mase_scale=0.5, target="official_close",
        )
        self.assertEqual(run["status"], "ok")
        oof = run["oof"]
        np.testing.assert_allclose(
            oof["predicted_gap"], oof["predicted_close"] - oof["last_eligible_close"], atol=0
        )
        self.assertTrue(all(fold["reconstruction_ok"] for fold in run["folds"]))

    def test_a_gap_model_keeps_its_own_prediction_bit_for_bit(self):
        frame = sample_frame()
        windows = one_window(frame, fit_days=16)
        run = run_trial(
            frame, windows, symbol="KBANK", family="ridge", bundle="BUNDLE_F0",
            columns=COLUMNS, config=RIDGE, seed=42, mase_scale=0.5,
        )
        oof = run["oof"]
        # the close is reconstructed from the gap, never the other way round
        np.testing.assert_array_equal(
            oof["predicted_close"].to_numpy(),
            oof["last_eligible_close"].to_numpy() + oof["predicted_gap"].to_numpy(),
        )


class SliceThresholdTests(unittest.TestCase):
    def test_thresholds_are_per_symbol_and_come_only_from_the_rows_given(self):
        frame = sample_frame(symbols=("KBANK", "ADVANC"))
        thresholds = _slice_thresholds(frame)
        self.assertEqual(sorted(thresholds), ["ADVANC", "KBANK"])
        for symbol, item in thresholds.items():
            low, high = item["by_volatility_terciles_pre_cutoff_realized_vol"]
            self.assertLess(low, high, symbol)
            self.assertEqual(item["n_train_rows"], 24)
            self.assertGreaterEqual(item["by_large_gap_p90_abs_target_gap"], 0.0)

    def test_a_later_row_cannot_move_a_threshold_that_was_already_computed(self):
        frame = sample_frame()
        before = _slice_thresholds(frame)["KBANK"]
        extended = pd.concat([frame, sample_frame(days=4)], ignore_index=True)
        self.assertNotEqual(before["n_train_rows"], _slice_thresholds(extended)["KBANK"]["n_train_rows"])
        self.assertEqual(before, _slice_thresholds(frame)["KBANK"])


class SerializedModelTests(unittest.TestCase):
    def test_the_same_fitted_pipeline_hashes_the_same_whatever_journal_recorded_it(self):
        frame = sample_frame()
        matrix = as_model_matrix(frame, COLUMNS)
        target = frame["target_gap"].to_numpy(dtype=float)
        digests = []
        for _ in range(2):
            pipeline = build_pipeline("ridge", COLUMNS, Ridge(alpha=100.0, fit_intercept=False),
                                      FitScopeJournal())
            pipeline.fit(matrix, target)
            digests.append(hashlib.sha256(pickle.dumps(pipeline)).hexdigest())
        self.assertEqual(digests[0], digests[1])

    def test_a_reloaded_pipeline_has_no_journal_and_still_predicts(self):
        frame = sample_frame()
        matrix = as_model_matrix(frame, COLUMNS)
        pipeline = build_pipeline("ridge", COLUMNS, Ridge(alpha=1.0), FitScopeJournal())
        pipeline.fit(matrix, frame["target_gap"].to_numpy(dtype=float))
        self.assertIsNotNone(pipeline.named_steps["scope"].journal_token)
        reloaded = pickle.loads(pickle.dumps(pipeline))
        self.assertIsNone(reloaded.named_steps["scope"].journal_token)
        np.testing.assert_allclose(reloaded.predict(matrix), pipeline.predict(matrix), atol=0)


if __name__ == "__main__":
    unittest.main()
