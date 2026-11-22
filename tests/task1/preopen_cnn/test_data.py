from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import pandas as pd

from src.task1.preopen_cnn.data import clean_daily, load_config, read_daily, read_development
from src.task1.preopen_cnn.features import feature_frame, make_sequences
from src.task1.preopen_v3.target import close_parity


def fixture():
    config = load_config()
    config = {**config, "minimum_history": 30, "lookbacks": [5, 10], "seeds": [340, 341],
              "outer_splits": 2, "outer_test_size": 10, "inner_splits": 2, "inner_test_size": 10,
              "feature_profiles": ["balanced8"], "normalizations": ["standard"],
              "architectures": [{"name": "test", "width": 4, "kernel": 3, "dropout": .1,
                                 "weight_decay": .02, "normalizations": ["standard"]}],
              "baselines": [{"name": "logistic", "C": .1, "max_iter": 2000}],
              "bootstrap_repeats": 20,
              "training": {**config["training"], "device": "cpu", "cpu_threads": 1,
                           "max_epochs": 4, "min_epochs": 2, "patience": 2,
                           "early_stop_min_rows": 8, "early_stop_fraction": .15}}
    rows = []
    for offset, symbol in enumerate(config["symbols"]):
        for i, date in enumerate(pd.bdate_range("2025-01-02", periods=150)):
            close = 150 + .5 * ((i + offset) % 13)
            rows.append({"symbol": symbol, "trade_date": date, "source": config["daily_source"], "interval": "1d",
                         "open": close - .5 * (i % 2), "high": close + .5 * (1 + i % 4),
                         "low": close - 1, "close": close, "volume": 1000 + (i % 11) * 100 + offset * 250,
                         "is_complete": True})
    raw = pd.DataFrame(rows)
    daily, audit = clean_daily(raw, config, historical=True)
    frame, catalog = feature_frame(daily, config, sessions=audit["session_dates"])
    packs = make_sequences(daily, frame, catalog, config)
    return config, raw, daily, frame, catalog, packs


class DataTests(unittest.TestCase):
    def test_new_label_is_integer_baht_not_tick(self):
        self.assertEqual([close_parity(p) for p in ["150.25", "150.50", "151.00", "506"]], [0, 0, 1, 0])

    def test_arrow_filters_sealed_dates_before_cleaning(self):
        config, raw, *_ = fixture()
        bad = raw.iloc[:1].copy()
        bad["trade_date"] = pd.Timestamp(config["sealed_start"])
        bad["close"] = -999.
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "synthetic.parquet"
            pd.concat([raw, bad], ignore_index=True).to_parquet(path, index=False)
            actual, audit = read_daily(path, config, historical=True)
            self.assertEqual(len(actual), len(raw))
            self.assertEqual(audit["quarantined_rows"], 0)
            self.assertLess(actual.trade_date.max(), pd.Timestamp(config["sealed_start"]))

    def test_checksum_mismatch_and_duplicate_input_fail(self):
        config, raw, *_ = fixture()
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            clean_daily(pd.concat([raw, raw.iloc[:1]], ignore_index=True), config, historical=True)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "synthetic.parquet"
            raw.to_parquet(path, index=False)
            with self.assertRaisesRegex(ValueError, "checksum"):
                read_development({**config, "daily_path": str(path), "daily_sha256": "0" * 64})
