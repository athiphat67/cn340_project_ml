from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd

from src.task1.preopen_v3.config import load_config
from src.task1.preopen_v3.data import clean_daily, read_daily
from src.task1.preopen_v3.evaluate import metrics, select_candidate, split_rows
from src.task1.preopen_v3.features import build_features, feature_columns, minute_summary, training_rows
from src.task1.preopen_v3.models import TrainFeatureSelector, fit_candidate, predict_probability
from src.task1.preopen_v3.predict import predict_preopen
from src.task1.preopen_v3.target import close_parity, integer_baht


def sample_daily(count=140):
    days = pd.bdate_range("2025-01-02", periods=count)
    records = []
    for symbol in ("ADVANC", "KBANK"):
        for i, day in enumerate(days):
            close = 150 + (i % 7) * 0.5 + (0.5 if symbol == "KBANK" else 0)
            records.append({"symbol": symbol, "trade_date": day, "source": "setsmart_eod", "interval": "1d",
                            "open": close - 0.5, "high": close + 0.5, "low": close - 1,
                            "close": close, "volume": 1000 + i * 10, "is_complete": True})
    return pd.DataFrame(records)


class TargetTests(unittest.TestCase):
    def test_explicit_examples_and_decimal_boundaries(self):
        for price, expected in [("150.25", 0), ("150.99", 0), ("151.00", 1),
                                ("151.50", 1), ("506", 0), ("502", 0),
                                ("149.999999999999999999", 1)]:
            with self.subTest(price=price):
                self.assertEqual(close_parity(price), expected)
        self.assertEqual(integer_baht("150.999999999999999999"), 150)

    def test_invalid_prices_fail(self):
        for price in (None, "bad", "NaN", "Infinity", 0, -1):
            with self.subTest(price=price), self.assertRaises(ValueError):
                close_parity(price)


class DataTests(unittest.TestCase):
    def setUp(self):
        self.config = load_config()

    def test_quarantine_has_reasons_and_keeps_zero_volume(self):
        frame = sample_daily(5)
        frame.loc[0, "high"] = 1
        frame.loc[1, "volume"] = 0
        clean, audit = clean_daily(frame, self.config, historical=True)
        self.assertEqual(audit["quarantined_rows"], 1)
        self.assertIn("invalid_ohlc", audit["quarantine"][0]["reasons"])
        self.assertEqual(audit["zero_volume_rows_retained"], 1)
        self.assertEqual(len(clean), 9)

    def test_duplicate_and_adjusted_source_rejected(self):
        frame = sample_daily(2)
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            clean_daily(pd.concat([frame, frame.iloc[:1]]), self.config, historical=True)
        frame.loc[0, "source"] = "adjusted_reference"
        with self.assertRaisesRegex(ValueError, "official"):
            clean_daily(frame, self.config, historical=True)

    def test_no_price_rounding_to_force_tick_alignment(self):
        frame = sample_daily(3)
        frame.loc[0, "close"] = 150.25
        _, audit = clean_daily(frame, self.config, historical=True)
        self.assertIn("off_tick_grid", audit["quarantine"][0]["reasons"])

    def test_live_publication_required_and_cannot_precede_close(self):
        frame = sample_daily(2)
        with self.assertRaisesRegex(ValueError, "available_at"):
            clean_daily(frame, self.config, historical=False)
        frame["available_at"] = frame.trade_date.dt.tz_localize("Asia/Bangkok") + pd.Timedelta("10:00:00")
        with self.assertRaisesRegex(ValueError, "closing auction"):
            clean_daily(frame, self.config, historical=False)
        frame["available_at"] = frame.trade_date.dt.tz_localize("Asia/Bangkok") + pd.Timedelta("16:36:00")
        self.assertEqual(len(clean_daily(frame, self.config, historical=False)[0]), len(frame))

    def test_arrow_filter_excludes_sealed_rows_before_cleaning(self):
        frame = sample_daily(4)
        frame.loc[0, "trade_date"] = pd.Timestamp("2026-06-12")
        frame.loc[0, "close"] = -99
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "input.parquet"
            frame.to_parquet(path, index=False)
            with patch("src.task1.preopen_v3.data.clean_daily", wraps=clean_daily) as cleaning:
                data, _ = read_daily(path, self.config, historical=True)
            passed = cleaning.call_args.args[0]
            self.assertTrue((passed.trade_date < pd.Timestamp("2026-06-12")).all())
            self.assertEqual(len(data), 7)


class FeatureTests(unittest.TestCase):
    def setUp(self):
        self.config = load_config()
        self.daily, self.audit = clean_daily(sample_daily(), self.config, historical=True)

    def test_features_equal_when_current_and_future_prices_mutate(self):
        original, catalog = build_features(self.daily, self.config)
        day = sorted(self.daily.trade_date.unique())[100]
        changed = self.daily.copy()
        changed.loc[changed.trade_date >= day, ["open", "high", "low", "close", "volume"]] = 9999
        mutated, _ = build_features(changed, self.config)
        columns = [row["feature"] for row in catalog]
        pd.testing.assert_frame_equal(original.loc[original.target_date <= day, columns], mutated.loc[mutated.target_date <= day, columns])

    def test_future_append_and_history_truncation_preserve_prefix(self):
        original, catalog = build_features(self.daily, self.config)
        cutoff = original.target_date.sort_values().iloc[180]
        truncated, _ = build_features(self.daily.loc[self.daily.trade_date <= cutoff], self.config)
        columns = ["symbol", "target_date", "max_used_at", *[row["feature"] for row in catalog]]
        pd.testing.assert_frame_equal(original.loc[original.target_date <= cutoff, columns].reset_index(drop=True), truncated[columns].reset_index(drop=True))

    def test_features_use_previous_full_session_and_new_label(self):
        frame, _ = build_features(self.daily, self.config)
        rows = training_rows(self.daily, frame, self.config)
        row = rows.loc[rows.symbol == "ADVANC"].iloc[0]
        previous = self.daily.loc[(self.daily.symbol == "ADVANC") & (self.daily.trade_date == row.feature_date)].iloc[0]
        self.assertEqual(row.previous_close, previous.close)
        self.assertEqual(row.previous_integer_parity, close_parity(previous.close))
        self.assertEqual(row.target, close_parity(row.close))
        self.assertLess(row.max_used_at, row.target_date.tz_localize("Asia/Bangkok") + pd.Timedelta("08:30:00"))

    def test_quarantined_previous_day_is_not_bridged(self):
        raw = sample_daily()
        day = sorted(raw.trade_date.unique())[90]
        raw.loc[(raw.symbol == "ADVANC") & (raw.trade_date == day), "high"] = 1
        daily, audit = clean_daily(raw, self.config, historical=True)
        frame, _ = build_features(daily, self.config, sessions=audit["session_dates"])
        next_day = sorted(raw.trade_date.unique())[91]
        row = frame.loc[(frame.symbol == "ADVANC") & (frame.target_date == next_day)].iloc[0]
        self.assertTrue(pd.isna(row.previous_close))
        rows = training_rows(daily, frame, self.config)
        self.assertFalse(((rows.symbol == "ADVANC") & (rows.target_date == next_day)).any())

    def test_catalog_has_explanations_and_no_target_features(self):
        frame, catalog = build_features(self.daily, self.config)
        for row in catalog:
            self.assertTrue(all(row.get(key) for key in ("feature", "family", "formula", "rationale", "availability")))
        self.assertFalse(set(feature_columns(catalog, "context")) & {"target", "close", "target_date"})
        self.assertFalse(np.isinf(frame[[row["feature"] for row in catalog]].to_numpy()).any())

    def test_minute_after_cutoff_cannot_change_summary(self):
        day = pd.Timestamp("2025-02-03")
        ends = pd.date_range("2025-02-03 15:15", periods=31, freq="min", tz="Asia/Bangkok")
        bars = pd.DataFrame({"symbol": "ADVANC", "trade_date": day, "bar_end": ends,
                             "open": 150., "high": 150.5, "low": 149.5, "close": 150., "fully_observed": True})
        expected = minute_summary(bars, self.config)
        after = bars.iloc[-1:].copy()
        after["bar_end"] = ends[-1] + pd.Timedelta(minutes=1)
        after[["open", "high", "low", "close"]] = 9999
        actual = minute_summary(pd.concat([bars, after], ignore_index=True), self.config)
        pd.testing.assert_frame_equal(expected, actual)


class ModelTests(unittest.TestCase):
    def setUp(self):
        self.config = load_config()
        daily, _ = clean_daily(sample_daily(), self.config, historical=True)
        frame, self.catalog = build_features(daily, self.config)
        self.rows = training_rows(daily, frame, self.config).loc[lambda x: x.symbol == "ADVANC"]

    def test_selector_drops_constants_and_correlated_duplicates(self):
        X = np.column_stack([np.arange(10), np.arange(10) * 2, np.ones(10), np.arange(10) % 3])
        selector = TrainFeatureSelector(maximum_features=2).fit(X, np.arange(10) % 2)
        self.assertEqual(selector.columns_.tolist(), [0, 3])
        before = selector.columns_.copy()
        selector.transform(np.full((1, 4), 1e9))
        np.testing.assert_array_equal(before, selector.columns_)

    def test_imputation_and_selection_fit_training_only(self):
        rows = self.rows.copy()
        rows["test_feature"] = np.arange(len(rows), dtype=float)
        rows.loc[rows.index[::3], "test_feature"] = np.nan
        cols = ["test_feature", "previous_integer_parity"]
        model, failure = fit_candidate({"name": "logistic", "C": 0.1}, rows, cols, self.config)
        self.assertIsNone(failure)
        median = model.named_steps["imputer"].statistics_.copy()
        future = rows.iloc[:2].copy()
        future["test_feature"] = [1e12, np.nan]
        predict_probability(model, future, cols)
        np.testing.assert_array_equal(median, model.named_steps["imputer"].statistics_)
        self.assertEqual(median[0], rows.test_feature.median())

    def test_time_splits_are_strict_and_have_configured_gap(self):
        config = {**self.config, "inner_test_size": 10, "outer_test_size": 10, "outer_splits": 2}
        for training, valid in split_rows(self.rows, config, inner=False):
            self.assertLess(training.target_date.max(), valid.target_date.min())
            between = self.rows.loc[(self.rows.target_date > training.target_date.max()) & (self.rows.target_date < valid.target_date.min())]
            self.assertEqual(len(between), config["gap_sessions"])

    def test_inner_selection_and_baselines_smoke(self):
        config = {**self.config, "inner_test_size": 10}
        specs = [{"name": "majority", "profile": "position", "id": "position/majority"},
                 {"name": "previous_parity", "profile": "position", "id": "position/previous_parity"}]
        winner, scores = select_candidate(self.rows, specs, self.catalog, config)
        self.assertIn(winner, specs)
        self.assertEqual(len(scores), 2)
        self.assertTrue(all(score["rows"] == 20 for score in scores))

    def test_metric_confusion_matrix_and_one_class_support(self):
        result = metrics([0, 0, 1, 1], [.1, .8, .6, .2])
        self.assertEqual(result["accuracy"], .5)
        self.assertEqual(result["true_even_pred_odd"], 1)
        self.assertIsNone(metrics([0, 0], [.1, .2])["roc_auc"])


class PredictionTests(unittest.TestCase):
    def setUp(self):
        self.config = load_config()
        self.daily = sample_daily()
        self.previous = self.daily.trade_date.max()
        self.target = self.previous + pd.offsets.BDay(1)
        self.replay = self.target.tz_localize("Asia/Bangkok") + pd.Timedelta("08:29:00")
        model = {"model": {"baseline": "previous_parity", "probability_odd": .5},
                 "features": ["previous_integer_parity"], "selected_candidate": {"profile": "position"}}
        self.bundle = {"config": self.config, "metadata": {"train_end": str((self.previous - pd.offsets.BDay(1)).date()),
                       "release_id": "test", "status": "EXPLORATORY"},
                       "models": {symbol: model for symbol in self.config["symbols"]}}

    def predict(self, **kwargs):
        return predict_preopen(self.bundle, kwargs.pop("daily", self.daily), self.target,
                               expected_previous_session=kwargs.pop("previous", self.previous),
                               replay_at=kwargs.pop("replay", self.replay), **kwargs)

    def test_replay_two_symbols_and_correct_target(self):
        output = self.predict()
        self.assertEqual(set(output.symbol), {"ADVANC", "KBANK"})
        self.assertTrue(output.status.eq("HISTORICAL_REPLAY_NOT_LIVE").all())
        for row in output.itertuples():
            last = self.daily.loc[(self.daily.symbol == row.symbol) & (self.daily.trade_date == self.previous)].iloc[0]
            self.assertEqual(row.predicted_class, close_parity(last.close))

    def test_same_day_injection_does_not_change_predictions(self):
        expected = self.predict()
        after = self.daily.iloc[:2].copy()
        after["trade_date"] = self.target
        after["close"] = -1
        actual = self.predict(daily=pd.concat([self.daily, after], ignore_index=True))
        pd.testing.assert_frame_equal(expected, actual)

    def test_deadline_is_exclusive_and_tz_required(self):
        with self.assertRaisesRegex(ValueError, "08:30"):
            self.predict(replay=self.replay + pd.Timedelta(minutes=1))
        with self.assertRaisesRegex(ValueError, "timezone"):
            self.predict(replay=self.replay.tz_localize(None))

    def test_stale_session_and_missing_stock_fail(self):
        with self.assertRaisesRegex(ValueError, "expected previous session"):
            self.predict(previous=self.previous - pd.offsets.BDay(1))
        with self.assertRaisesRegex(ValueError, "KBANK"):
            self.predict(daily=self.daily.loc[self.daily.symbol == "ADVANC"])

    def test_future_trained_model_rejected(self):
        self.bundle["metadata"]["train_end"] = str(self.target.date())
        with self.assertRaisesRegex(ValueError, "final training"):
            self.predict()

    def test_inference_preserves_both_stocks_quarantined_session(self):
        raw = self.daily.copy()
        bad_day = self.previous - pd.offsets.BDay(1)
        raw.loc[raw.trade_date == bad_day, "high"] = 1
        cleaned, audit = clean_daily(raw, self.config, historical=True)
        expected, _ = build_features(cleaned, self.config, sessions=[*audit["session_dates"], str(self.target.date())])
        expected = expected.loc[expected.target_date == self.target]
        captured = []

        def capture(model, stock, columns):
            captured.append(stock)
            return np.array([0.4])

        with patch("src.task1.preopen_v3.predict.predict_probability", side_effect=capture):
            self.predict(daily=raw)
            self.predict(daily=cleaned, session_dates=audit["session_dates"])
        for snapshot in captured:
            self.assertTrue(snapshot.return_1.isna().all())
            self.assertTrue(snapshot.previous_parity_switch.isna().all())
            symbol = snapshot.symbol.iloc[0]
            self.assertEqual(snapshot.feature_date.iloc[0], expected.loc[expected.symbol == symbol, "feature_date"].iloc[0])

    def test_missing_previous_minute_summary_matches_training_imputation_policy(self):
        old_day = self.previous - pd.offsets.BDay(5)
        ends = pd.date_range(old_day.tz_localize("Asia/Bangkok") + pd.Timedelta("15:15:00"), periods=31, freq="min")
        minutes = pd.DataFrame({"symbol": "ADVANC", "trade_date": old_day, "bar_end": ends,
                                "open": 150., "high": 150.5, "low": 149.5, "close": 150., "fully_observed": True})
        for model in self.bundle["models"].values():
            model["selected_candidate"]["profile"] = "intraday"
        output = self.predict(minutes=minutes)
        self.assertFalse(output.minute_summary_available.any())

    def test_live_uses_clock_and_rejects_late_completion(self):
        daily, _ = clean_daily(self.daily, self.config, historical=True)
        with patch("src.task1.preopen_v3.predict.clock_now", return_value=self.replay):
            output = self.predict(daily=daily, replay=None)
        self.assertTrue(output.status.eq("EXPLORATORY").all())
        with patch("src.task1.preopen_v3.predict.clock_now", side_effect=[self.replay, self.replay + pd.Timedelta(minutes=1)]):
            with self.assertRaisesRegex(ValueError, "finished after"):
                self.predict(daily=daily, replay=None)

    def test_live_rejects_late_publication_of_previous_session(self):
        daily, _ = clean_daily(self.daily, self.config, historical=True)
        daily.loc[daily.trade_date == self.previous, "available_at"] = self.replay + pd.Timedelta(minutes=1)
        with patch("src.task1.preopen_v3.predict.clock_now", return_value=self.replay):
            with self.assertRaisesRegex(ValueError, "expected previous session"):
                self.predict(daily=daily, replay=None)

    def test_fitted_intraday_model_imputes_empty_or_insufficient_minute_source(self):
        daily, audit = clean_daily(self.daily, self.config, historical=True)
        old_day = self.previous - pd.offsets.BDay(5)
        ends = pd.date_range(old_day.tz_localize("Asia/Bangkok") + pd.Timedelta("15:15:00"), periods=31, freq="min")
        minutes = pd.DataFrame({"symbol": "ADVANC", "trade_date": old_day, "bar_end": ends,
                                "open": 150., "high": 150.5, "low": 149.5, "close": 150., "fully_observed": True})
        frame, catalog = build_features(daily, self.config, sessions=audit["session_dates"], minutes=minutes)
        rows = training_rows(daily, frame, self.config)
        columns = feature_columns(catalog, "intraday")
        for symbol in self.config["symbols"]:
            model, failure = fit_candidate({"name": "logistic", "C": 0.1}, rows.loc[rows.symbol == symbol], columns, self.config)
            self.assertIsNone(failure)
            self.bundle["models"][symbol] = {"model": model, "features": columns, "selected_candidate": {"profile": "intraday"}}
        for sparse in (minutes.iloc[:0], minutes.iloc[:29]):
            with self.subTest(rows=len(sparse)):
                output = self.predict(minutes=sparse)
                self.assertEqual(len(output), 2)
                self.assertFalse(output.minute_summary_available.any())
                self.assertTrue(np.isfinite(output.probability_odd).all())
        with self.assertRaisesRegex(ValueError, "requires previous-session minute"):
            self.predict()


if __name__ == "__main__":
    unittest.main()
