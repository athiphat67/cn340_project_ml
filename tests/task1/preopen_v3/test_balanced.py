from __future__ import annotations

import unittest
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.preprocessing import RobustScaler, StandardScaler

from src.task1.preopen_v3.config import load_config
from src.task1.preopen_v3.data import clean_daily
from src.task1.preopen_v3.evaluate import nested_validation
from src.task1.preopen_v3.features import build_features, feature_columns, training_rows
from src.task1.preopen_v3.models import candidates, fit_candidate, predict_probability, retained_columns
from src.task1.preopen_v3.predict import predict_preopen


def daily_fixture():
    rows = []
    for offset, symbol in enumerate(("ADVANC", "KBANK")):
        for i, day in enumerate(pd.bdate_range("2025-01-02", periods=140)):
            close = 150 + .5 * ((i + offset) % 9)
            opening = close - .5 * (i % 2)
            rows.append({"symbol": symbol, "trade_date": day, "source": "setsmart_eod", "interval": "1d",
                         "open": opening, "high": close + .5 * (1 + i % 4), "low": opening - .5,
                         "close": close, "volume": 1000 + (i % 10) * 100 + offset * 300,
                         "is_complete": True})
    return pd.DataFrame(rows)


class BalancedTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.config = load_config(Path("src/task1/preopen_v3/config_balanced.json"))
        cls.raw = daily_fixture()
        cls.daily, cls.audit = clean_daily(cls.raw, cls.config, historical=True)
        cls.frame, cls.catalog = build_features(cls.daily, cls.config, sessions=cls.audit["session_dates"])
        cls.rows = training_rows(cls.daily, cls.frame, cls.config)

    def test_exact_nested_profiles_and_twelve_predictor_catalog(self):
        self.assertEqual(len(self.catalog), 12)
        columns = [feature_columns(self.catalog, f"balanced{count}") for count in (8, 10, 12)]
        self.assertEqual([len(value) for value in columns], [8, 10, 12])
        self.assertEqual(columns[0], columns[1][:8])
        self.assertEqual(columns[1], columns[2][:10])
        self.assertFalse(set(columns[2]) & {"target", "close", "previous_close", "target_date"})
        self.assertTrue(np.isfinite(self.rows[columns[2]].to_numpy()).all())

    def test_formulas_match_hand_calculation_on_prior_twenty_sessions(self):
        stock = self.daily.loc[self.daily.symbol == "ADVANC"].reset_index(drop=True)
        row = self.frame.loc[self.frame.symbol == "ADVANC"].iloc[70]
        move = stock.close.diff()
        tr = pd.concat([stock.high - stock.low, (stock.high - stock.close.shift()).abs(),
                        (stock.low - stock.close.shift()).abs()], axis=1).max(axis=1)
        atr = tr.iloc[50:70].mean()
        parity = np.floor(stock.close).astype(int) % 2
        switches = parity.ne(parity.shift()).astype(float)
        self.assertAlmostEqual(row.previous_move_atr20, move.iloc[69] / atr)
        self.assertAlmostEqual(row.momentum5_atr20, (stock.close.iloc[69] - stock.close.iloc[64]) / atr)
        self.assertAlmostEqual(row.previous_close_location, (stock.close.iloc[69] - stock.low.iloc[69]) / (stock.high.iloc[69] - stock.low.iloc[69]))
        self.assertAlmostEqual(row.relative_log_volume20, np.log1p(stock.volume.iloc[69]) - np.log1p(stock.volume.iloc[50:70].mean()))
        self.assertAlmostEqual(row.odd_balance20, 2 * parity.iloc[50:70].mean() - 1)
        self.assertAlmostEqual(row.previous_body_atr20, (stock.close.iloc[69] - stock.open.iloc[69]) / atr)
        self.assertAlmostEqual(row.volatility_ratio5_20, move.iloc[65:70].std() / move.iloc[50:70].std())
        self.assertAlmostEqual(row.parity_switch20, switches.iloc[50:70].mean())

    def test_peer_uses_other_stock_prior_momentum_not_target_day_prices(self):
        date = sorted(self.frame.target_date.unique())[90]
        advanc = self.frame.loc[(self.frame.symbol == "ADVANC") & (self.frame.target_date == date)].iloc[0]
        kbank = self.frame.loc[(self.frame.symbol == "KBANK") & (self.frame.target_date == date)].iloc[0]
        self.assertEqual(advanc.peer_momentum5_atr20, kbank.momentum5_atr20)
        self.assertEqual(kbank.peer_momentum5_atr20, advanc.momentum5_atr20)
        changed = self.daily.copy()
        changed.loc[changed.trade_date >= date, ["open", "high", "low", "close", "volume"]] = 99999
        actual, _ = build_features(changed, self.config)
        columns = ["symbol", "target_date", *feature_columns(self.catalog, "balanced12")]
        pd.testing.assert_frame_equal(self.frame.loc[self.frame.target_date <= date, columns].reset_index(drop=True),
                                      actual.loc[actual.target_date <= date, columns].reset_index(drop=True))

    def test_prefix_replay_does_not_change_when_later_rows_are_truncated(self):
        date = sorted(self.frame.target_date.unique())[95]
        truncated, _ = build_features(self.daily.loc[self.daily.trade_date <= date], self.config)
        columns = ["symbol", "target_date", "max_used_at", *feature_columns(self.catalog, "balanced12")]
        pd.testing.assert_frame_equal(self.frame.loc[self.frame.target_date <= date, columns].reset_index(drop=True), truncated[columns].reset_index(drop=True))

    def test_flat_price_zero_volume_and_missing_previous_session(self):
        flat = self.raw.copy()
        flat[["open", "high", "low", "close"]] = 150.
        flat["volume"] = 0.
        daily, audit = clean_daily(flat, self.config, historical=True)
        frame, catalog = build_features(daily, self.config, sessions=audit["session_dates"])
        self.assertFalse(np.isinf(frame[feature_columns(catalog, "balanced12")].to_numpy()).any())
        self.assertTrue(frame.relative_log_volume20.dropna().eq(0).all())
        self.assertTrue(frame.previous_move_atr20.isna().all())
        raw = self.raw.copy()
        date = sorted(raw.trade_date.unique())[90]
        raw.loc[raw.trade_date == date, "high"] = 1.
        clean, audit = clean_daily(raw, self.config, historical=True)
        features, _ = build_features(clean, self.config, sessions=audit["session_dates"])
        next_day = sorted(raw.trade_date.unique())[91]
        self.assertTrue(features.loc[features.target_date == next_day, "previous_close"].isna().all())
        self.assertFalse(training_rows(clean, features, self.config).target_date.eq(next_day).any())

    def test_scalers_and_selector_fit_training_only_under_each_budget(self):
        training = self.rows.loc[self.rows.symbol == "ADVANC"].iloc[:50]
        for count in (8, 10, 12):
            columns = feature_columns(self.catalog, f"balanced{count}")
            for scaler_name in ("none", "standard", "robust"):
                with self.subTest(count=count, scaler=scaler_name):
                    model, failure = fit_candidate({"name": "logistic", "C": .1, "normalization": scaler_name}, training, columns, self.config)
                    self.assertIsNone(failure)
                    self.assertLessEqual(len(retained_columns(model, columns)), count)
                    imputed = model.named_steps["imputer"].transform(training[columns])
                    selected = model.named_steps["selector"].transform(imputed)
                    scaler = model.named_steps["scaler"]
                    future = training.iloc[:2].copy()
                    future["atr_baht_20"] = [1e8, np.nan]
                    medians = model.named_steps["imputer"].statistics_.copy()
                    self.assertTrue(np.isfinite(predict_probability(model, future, columns)).all())
                    np.testing.assert_array_equal(medians, model.named_steps["imputer"].statistics_)
                    if scaler_name == "standard":
                        self.assertIsInstance(scaler, StandardScaler)
                        np.testing.assert_allclose(scaler.mean_, selected.mean(axis=0))
                    elif scaler_name == "robust":
                        self.assertIsInstance(scaler, RobustScaler)
                        np.testing.assert_allclose(scaler.center_, np.median(selected, axis=0))
                    else:
                        self.assertEqual(scaler, "passthrough")

    def test_candidate_and_group_counts_and_same_outer_dates(self):
        specs = candidates(self.config, self.catalog)
        self.assertEqual(len(specs), 38)
        self.assertEqual(len({spec["id"] for spec in specs}), 38)
        config = {**self.config, "models": [{"name": "logistic", "C": .1}],
                  "outer_splits": 2, "outer_test_size": 10, "inner_test_size": 10,
                  "permutation_repeats": 1, "bootstrap_repeats": 20}
        evaluation = nested_validation(self.rows.loc[self.rows.symbol == "ADVANC"], candidates(config, self.catalog), self.catalog, config)
        predictions = evaluation["predictions"]
        expected = set(predictions.loc[predictions.candidate == "selected_workflow", "target_date"])
        for group in config["comparison_groups"]:
            name = f"workflow/{group['profile']}/{group['normalization']}"
            part = predictions.loc[predictions.candidate == name]
            self.assertEqual(set(part.target_date), expected)
            self.assertEqual(len(part), 20)
        self.assertEqual(len(evaluation["group_selections"]), 18)

    def test_prediction_uses_same_twelve_features_as_training_builder(self):
        models = {}
        for symbol in self.config["symbols"]:
            columns = feature_columns(self.catalog, "balanced12")
            spec = {"name": "logistic", "C": .1, "profile": "balanced12", "normalization": "robust"}
            model, failure = fit_candidate(spec, self.rows.loc[self.rows.symbol == symbol], columns, self.config)
            self.assertIsNone(failure)
            models[symbol] = {"model": model, "features": columns, "selected_candidate": spec}
        previous = self.daily.trade_date.max()
        target = previous + pd.offsets.BDay(1)
        bundle = {"config": self.config, "metadata": {"train_end": str(previous.date()), "release_id": "test", "status": "EXPLORATORY"}, "models": models}
        actual = predict_preopen(bundle, self.raw, target, expected_previous_session=previous,
                                 replay_at=target.tz_localize("Asia/Bangkok") + pd.Timedelta("08:00:00"))
        frame, _ = build_features(self.daily, self.config, sessions=[*self.audit["session_dates"], str(target.date())])
        for row in actual.itertuples():
            info = models[row.symbol]
            expected = predict_probability(info["model"], frame.loc[(frame.symbol == row.symbol) & (frame.target_date == target)], info["features"])[0]
            self.assertAlmostEqual(row.probability_odd, expected)


if __name__ == "__main__":
    unittest.main()
