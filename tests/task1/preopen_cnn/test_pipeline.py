from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import joblib
import numpy as np
import pandas as pd
import sklearn
import torch

from test_data import fixture
from src.task1.preopen_cnn.data import sha256
from src.task1.preopen_cnn.evaluate import candidates
from src.task1.preopen_cnn.features import feature_frame, make_sequences
from src.task1.preopen_cnn.model import fit_candidate, predict_probability
from src.task1.preopen_cnn.predict import load_bundle, predict_preopen
from src.task1.preopen_cnn.train import train


class PipelineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.config, cls.raw, cls.daily, _, cls.catalog, cls.packs = fixture()
        spec = candidates(cls.config)[0]
        cls.models = {symbol: fit_candidate(pack, np.arange(len(pack)), spec, cls.config) for symbol, pack in cls.packs.items()}
        cls.previous = cls.daily.trade_date.max()
        cls.target = cls.previous + pd.offsets.BDay(1)
        cls.at = cls.target.tz_localize("Asia/Bangkok") + pd.Timedelta("08:00:00")
        cls.bundle = {"config": cls.config, "models": cls.models, "catalog": cls.catalog,
                      "metadata": {"train_end": str(cls.previous.date()), "release_id": "test",
                                   "status": "EXPLORATORY", "target_definition": cls.config["target_definition"],
                                   "environment": {"torch": str(torch.__version__), "sklearn": sklearn.__version__}}}

    def predict(self, daily=None, **kwargs):
        return predict_preopen(self.bundle, self.raw if daily is None else daily, self.target,
                               expected_previous_session=self.previous, **kwargs)

    def test_replay_matches_training_builder_and_future_rows_do_not_matter(self):
        actual = self.predict(replay_at=self.at)
        sessions = sorted(set(self.daily.trade_date) | {self.target})
        frame, catalog = feature_frame(self.daily, self.config, sessions=sessions)
        packs = make_sequences(self.daily, frame, catalog, self.config, prediction_date=self.target)
        for row in actual.itertuples():
            expected = predict_probability(self.models[row.symbol], packs[row.symbol], [0], self.config)[0]
            self.assertEqual(row.probability_odd, expected)
            self.assertEqual(row.status, "HISTORICAL_REPLAY_NOT_LIVE")
        future = self.raw.iloc[:2].copy()
        future["trade_date"] = self.target
        future[["open", "high", "low", "close", "volume"]] = -999.
        changed = self.predict(pd.concat([self.raw, future], ignore_index=True), replay_at=self.at)
        np.testing.assert_array_equal(actual.probability_odd, changed.probability_odd)

    def test_deadline_wrong_day_and_naive_timestamp_rejected(self):
        for timestamp in (self.at.normalize() + pd.Timedelta("08:30:00"), self.at + pd.Timedelta(days=1), self.at.tz_localize(None)):
            with self.assertRaisesRegex(ValueError, "08:30|timezone-aware"):
                self.predict(replay_at=timestamp)

    def test_live_requires_real_availability_and_checks_completion_deadline(self):
        with patch("src.task1.preopen_cnn.predict.clock_now", return_value=self.at):
            with self.assertRaisesRegex(ValueError, "real available_at"):
                self.predict()
        live = self.raw.copy()
        live["available_at"] = live.trade_date.dt.tz_localize("Asia/Bangkok") + pd.Timedelta("18:00:00")
        with patch("src.task1.preopen_cnn.predict.clock_now", return_value=self.at):
            self.assertEqual(len(self.predict(live)), 2)
        late = self.at.normalize() + pd.Timedelta("08:30:00")
        with patch("src.task1.preopen_cnn.predict.clock_now", side_effect=[self.at, late]):
            with self.assertRaisesRegex(ValueError, "finished after"):
                self.predict(live)

    def test_missing_previous_session_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "expected previous session"):
            self.predict(self.raw.loc[self.raw.trade_date < self.previous], replay_at=self.at)

    def test_bundle_checksum_and_metadata_integrity(self):
        with tempfile.TemporaryDirectory() as directory:
            directory = Path(directory)
            path = directory / "task1_preopen_cnn.joblib"
            joblib.dump(self.bundle, path)
            manifest = {**self.bundle["metadata"], "bundle_sha256": sha256(path)}
            (directory / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
            loaded = load_bundle(directory)
            self.assertEqual(loaded["metadata"], self.bundle["metadata"])
            path.write_bytes(path.read_bytes() + b"corrupt")
            with self.assertRaisesRegex(ValueError, "checksum"):
                load_bundle(directory)

    def test_existing_experiment_is_not_overwritten(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaisesRegex(FileExistsError, "Refusing to overwrite"):
                train(output=directory)
