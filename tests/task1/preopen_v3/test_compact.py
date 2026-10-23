from __future__ import annotations

import unittest
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.preprocessing import RobustScaler, StandardScaler

from src.task1.preopen_v3.config import load_config
from src.task1.preopen_v3.data import clean_daily
from src.task1.preopen_v3.evaluate import comparison_choices, nested_validation
from src.task1.preopen_v3.features import build_features, feature_columns, training_rows
from src.task1.preopen_v3.models import candidates, fit_candidate, predict_probability, retained_columns
from src.task1.preopen_v3.predict import predict_preopen


def compact_fixture():
    days = pd.bdate_range("2025-01-02", periods=140)
    rows = []
    for symbol in ("ADVANC", "KBANK"):
        for i, day in enumerate(days):
            close = 150 + 0.5 * ((i + (symbol == "KBANK")) % 7)
            rows.append({"symbol": symbol, "trade_date": day, "source": "setsmart_eod", "interval": "1d",
                         "open": close - 0.5, "high": close + 0.5 * (1 + i % 3), "low": close - 1,
                         "close": close, "volume": 1000 + i, "is_complete": True})
    return pd.DataFrame(rows)


class CompactTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.config = load_config(Path("src/task1/preopen_v3/config_compact.json"))
        cls.raw = compact_fixture()
        cls.daily, cls.audit = clean_daily(cls.raw, cls.config, historical=True)
        cls.frame, cls.catalog = build_features(cls.daily, cls.config, sessions=cls.audit["session_dates"])
        cls.rows = training_rows(cls.daily, cls.frame, cls.config)

    def test_compact_has_only_three_predictors_and_exact_two_three_profiles(self):
        self.assertEqual(len(self.catalog), 3)
        self.assertEqual(feature_columns(self.catalog, "phase2"), ["position_mod2_sin", "position_mod2_cos"])
        self.assertEqual(feature_columns(self.catalog, "phase3"), ["position_mod2_sin", "position_mod2_cos", "atr_baht_20"])
        self.assertFalse(set(feature_columns(self.catalog, "phase3")) & {"target", "previous_close", "previous_integer_parity"})
        self.assertTrue(self.rows.position_mod2_sin.abs().le(1).all())
        self.assertTrue(self.rows.position_mod2_cos.abs().le(1).all())

    def test_formula_matches_previous_complete_session_and_manual_atr(self):
        stock = self.daily.loc[self.daily.symbol == "ADVANC"].reset_index(drop=True)
        row = self.frame.loc[self.frame.symbol == "ADVANC"].iloc[90]
        true_range = pd.concat([stock.high - stock.low, (stock.high - stock.close.shift()).abs(),
                                (stock.low - stock.close.shift()).abs()], axis=1).max(axis=1)
        self.assertAlmostEqual(row.atr_baht_20, true_range.iloc[70:90].mean())
        self.assertAlmostEqual(row.position_mod2_sin, np.sin(np.pi * stock.close.iloc[89]))
        self.assertAlmostEqual(row.position_mod2_cos, np.cos(np.pi * stock.close.iloc[89]))

    def test_future_and_current_day_mutation_preserves_prior_features(self):
        day = sorted(self.daily.trade_date.unique())[100]
        changed = self.daily.copy()
        changed.loc[changed.trade_date >= day, ["open", "high", "low", "close", "volume"]] = 99999
        actual, _ = build_features(changed, self.config)
        columns = ["symbol", "target_date", *feature_columns(self.catalog, "phase3")]
        pd.testing.assert_frame_equal(self.frame.loc[self.frame.target_date <= day, columns].reset_index(drop=True),
                                      actual.loc[actual.target_date <= day, columns].reset_index(drop=True))

    def test_quarantined_session_is_not_bridged(self):
        raw = self.raw.copy()
        day = sorted(raw.trade_date.unique())[89]
        raw.loc[raw.trade_date == day, "high"] = 1
        clean, audit = clean_daily(raw, self.config, historical=True)
        frame, _ = build_features(clean, self.config, sessions=audit["session_dates"])
        following = sorted(raw.trade_date.unique())[90]
        self.assertTrue(frame.loc[frame.target_date == following, "previous_close"].isna().all())
        self.assertFalse(training_rows(clean, frame, self.config).target_date.eq(following).any())

    def test_integer_and_half_baht_phase_has_no_amplified_roundoff(self):
        frame = self.frame.dropna(subset=["previous_close"])
        integer = frame.previous_close.mod(1).eq(0)
        self.assertTrue(frame.loc[integer, "position_mod2_sin"].eq(0).all())
        self.assertTrue(frame.loc[~integer, "position_mod2_cos"].eq(0).all())
        raw = self.raw.copy()
        # Most ADVANC closes on integer baht, with a small number on half baht:
        # this makes true sine IQR=0, while sin(pi*large_price) has tiny residue.
        indices = np.arange(len(raw))
        raw["close"] = 200.0 + indices % 100
        raw.loc[indices % 20 == 0, "close"] = 199.5
        raw["open"] = raw.close
        raw["high"] = (raw.close + 1).where(raw.close >= 200, 200.0)
        raw["low"] = raw.close - 1
        daily, audit = clean_daily(raw, self.config, historical=True)
        stable, catalog = build_features(daily, self.config, sessions=audit["session_dates"])
        rows = training_rows(daily, stable, self.config).loc[lambda x: x.symbol.eq("ADVANC")]
        self.assertTrue(rows.position_mod2_sin.abs().eq(1).any())
        columns = feature_columns(catalog, "phase2")
        model, failure = fit_candidate({"name": "logistic", "C": .1, "normalization": "robust"}, rows, columns, self.config)
        self.assertIsNone(failure)
        transformed = model.named_steps["scaler"].transform(model.named_steps["selector"].transform(model.named_steps["imputer"].transform(rows[columns])))
        self.assertLessEqual(float(np.abs(transformed).max()), 2.0)

    def test_all_26_candidate_ids_are_distinct_and_legacy_defaults_unchanged(self):
        specs = candidates(self.config, self.catalog)
        self.assertEqual(len(specs), 26)
        self.assertEqual(len({spec["id"] for spec in specs}), 26)
        original = load_config()
        old = candidates(original, [{"feature": "x", "family": "intraday"}])
        self.assertEqual(len(old), 22)
        self.assertTrue(all("normalization" not in spec for spec in old))

    def test_scalers_fit_training_only_and_passthrough_is_unscaled(self):
        stock = self.rows.loc[self.rows.symbol == "ADVANC"].iloc[:50].copy()
        columns = feature_columns(self.catalog, "phase3")
        future = stock.iloc[:2].copy()
        future["atr_baht_20"] = [1e8, np.nan]
        for name in ("none", "standard", "robust"):
            with self.subTest(scaler=name):
                model, failure = fit_candidate({"name": "logistic", "C": .1, "normalization": name}, stock, columns, self.config)
                self.assertIsNone(failure)
                self.assertLessEqual(len(retained_columns(model, columns)), 3)
                scaler = model.named_steps["scaler"]
                self.assertTrue(np.isfinite(predict_probability(model, future, columns)).all())
                imputed = model.named_steps["imputer"].transform(stock[columns])
                selected = model.named_steps["selector"].transform(imputed)
                if name == "standard":
                    self.assertIsInstance(scaler, StandardScaler)
                    np.testing.assert_allclose(scaler.mean_, selected.mean(axis=0))
                elif name == "robust":
                    self.assertIsInstance(scaler, RobustScaler)
                    np.testing.assert_allclose(scaler.center_, np.median(selected, axis=0))
                else:
                    self.assertEqual(scaler, "passthrough")

    def test_group_choices_use_supplied_inner_scores_and_exclude_baselines(self):
        specs = candidates(self.config, self.catalog)
        scores = [{"order": i, "failure": None, "accuracy": 1.0 if i < 2 else i / 100,
                   "balanced_accuracy": .5} for i in range(len(specs))]
        winners = comparison_choices(specs, scores, self.config)
        self.assertEqual(len(winners), 6)
        self.assertTrue(all(spec["name"] == "mlp" for spec in winners.values()))
        self.assertTrue(all(spec["profile"].startswith("phase") for spec in winners.values()))

    def test_nested_comparisons_use_identical_days_without_outer_selection(self):
        config = {**self.config, "models": [{"name": "logistic", "C": .1}],
                  "outer_splits": 2, "outer_test_size": 10, "inner_test_size": 10,
                  "permutation_repeats": 1, "bootstrap_repeats": 20}
        specs = candidates(config, self.catalog)
        evaluation = nested_validation(self.rows.loc[self.rows.symbol == "ADVANC"], specs, self.catalog, config)
        frame = evaluation["predictions"]
        selected_dates = set(frame.loc[frame.candidate.eq("selected_workflow"), "target_date"])
        summaries = {row["candidate"]: row for row in evaluation["summary"]}
        for group in config["comparison_groups"]:
            name = f"workflow/{group['profile']}/{group['normalization']}"
            self.assertEqual(set(frame.loc[frame.candidate.eq(name), "target_date"]), selected_dates)
            self.assertTrue(summaries[name]["all_outer_rows"])
        self.assertEqual(len(evaluation["group_selections"]), 12)

    def test_compact_predict_uses_same_training_features_and_max_three_inputs(self):
        models = {}
        for symbol in self.config["symbols"]:
            stock = self.rows.loc[self.rows.symbol == symbol]
            columns = feature_columns(self.catalog, "phase3")
            spec = {"name": "logistic", "C": .1, "profile": "phase3", "normalization": "robust"}
            model, failure = fit_candidate(spec, stock, columns, self.config)
            self.assertIsNone(failure)
            models[symbol] = {"model": model, "features": columns, "selected_candidate": spec}
        previous = self.daily.trade_date.max()
        target = previous + pd.offsets.BDay(1)
        bundle = {"config": self.config, "metadata": {"train_end": str(previous.date()), "release_id": "test", "status": "EXPLORATORY"}, "models": models}
        output = predict_preopen(bundle, self.raw, target, expected_previous_session=previous,
                                 replay_at=target.tz_localize("Asia/Bangkok") + pd.Timedelta("08:00:00"))
        frame, _ = build_features(self.daily, self.config, sessions=[*self.audit["session_dates"], str(target.date())])
        for row in output.itertuples():
            info = models[row.symbol]
            expected = predict_probability(info["model"], frame.loc[(frame.symbol == row.symbol) & (frame.target_date == target)], info["features"])[0]
            self.assertAlmostEqual(row.probability_odd, expected)
            self.assertEqual(len(info["features"]), 3)


if __name__ == "__main__":
    unittest.main()
