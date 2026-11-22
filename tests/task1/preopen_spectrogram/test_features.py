from __future__ import annotations

import copy
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd
import torch

from src.task1.preopen_cnn.data import sha256
from src.task1.preopen_cnn.features import window_positions
from src.task1.preopen_spectrogram.experiment import candidates, load_config
from src.task1.preopen_spectrogram.features import InputTransform, build_packs, load_daily, log_spectrogram


def fixture():
    config = load_config()
    dates = pd.bdate_range("2016-08-25", periods=420)
    config.update(histories={"recent": str(dates[120].date()), "extended": str(dates[0].date())},
                  source_seam=str(dates[120].date()), outer_splits=2, outer_test_size=12,
                  inner_splits=2, inner_test_size=8, seeds=[340])
    config["training"] = {**config["training"], "device": "cpu", "max_epochs": 2, "min_epochs": 1,
                          "patience": 1, "early_stop_min_rows": 8}
    rng = np.random.default_rng(340)
    rows = []
    for symbol in config["symbols"]:
        close = 142 + np.cumsum(rng.choice([-.5, 0, .5], size=len(dates)))
        for i, day in enumerate(dates):
            opened = close[max(0, i-1)]
            rows.append({"symbol": symbol, "trade_date": day, "source": "yahoo_chart" if i < 120 else "setsmart_eod",
                         "interval": "1d", "open": opened, "high": max(opened, close[i])+.5,
                         "low": min(opened, close[i])-.5, "close": close[i], "volume": float(rng.integers(1000, 99999)),
                         "is_complete": True, "available_at": day.tz_localize("Asia/Bangkok")+pd.Timedelta("18:00:00")})
    daily = pd.DataFrame(rows)
    packs, frames, catalog = build_packs(daily, config)
    return config, daily, packs, frames, catalog


class SpectrogramTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.config, cls.daily, cls.packs, cls.frames, cls.catalog = fixture()

    def test_shapes_and_torch_stft_reference(self):
        x = np.random.default_rng(9).normal(size=(3, 4, 60))
        for n, hop, expected in [(16, 4, (3, 4, 9, 12)), (32, 8, (3, 4, 17, 4))]:
            actual = log_spectrogram(x, n, hop)
            offset = (60-n) % hop
            w = torch.hann_window(n, periodic=True, dtype=torch.float64)
            z = torch.stft(torch.tensor(x[..., offset:]).reshape(12, -1), n, hop_length=hop,
                           window=w, center=False, return_complex=True)
            reference = torch.log1p(z.abs().square()/w.square().sum()).reshape(expected).numpy()
            self.assertEqual(actual.shape, expected)
            np.testing.assert_allclose(actual, reference, rtol=1e-6, atol=1e-7)

    def test_frequency_axis_and_channel_isolation(self):
        n = 16
        signal = np.sin(2*np.pi*3*np.arange(60)/n)[None, None, :]
        x = np.concatenate([signal, np.zeros_like(signal)], axis=1)
        result = log_spectrogram(x, n, 4)
        self.assertEqual(int(result[0, 0].mean(axis=1).argmax()), 3)
        np.testing.assert_array_equal(result[:, 1], 0)

    def test_latest_observation_not_dropped_and_sign_loss_documented(self):
        x = np.zeros((1, 1, 60))
        for n, hop in [(16, 4), (32, 8)]:
            changed = x.copy()
            changed[..., -1] = 1
            result = log_spectrogram(changed, n, hop)
            self.assertGreater(float(result[..., -1].sum()), 0)
            np.testing.assert_array_equal(result, log_spectrogram(-changed, n, hop))

    def test_invalid_spectrogram_input_rejected(self):
        for x, n, h in [(np.ones((1, 60)), 16, 4), (np.full((1, 1, 60), np.nan), 16, 4),
                        (np.ones((1, 1, 60)), 64, 4), (np.ones((1, 1, 60)), 16, 0)]:
            with self.assertRaises(ValueError):
                log_spectrogram(x, n, h)

    def test_train_only_unique_sessions_and_image_statistics(self):
        pack = self.packs["extended"]["ADVANC"]
        training = np.arange(60)
        for normalization in ["standard", "robust"]:
            spec = next(s for s in candidates(self.config) if s["history"] == "extended" and s["profile"] == "price10"
                        and s["normalization"] == normalization and s["representation"] == "spectrogram")
            prep = InputTransform(spec, self.config).fit(pack, training)
            positions = np.unique(window_positions(pack, training, 60))
            np.testing.assert_array_equal(prep.sequence.training_observation_positions, positions)
            values = pack.observations[np.ix_(positions, prep.sequence.column_indices)]
            imputer = prep.sequence.pipeline.named_steps["imputer"]
            np.testing.assert_allclose(imputer.statistics_, np.nanmedian(values, axis=0))
            selected = prep.sequence.pipeline.named_steps["selector"].transform(imputer.transform(values))
            scaler = prep.sequence.pipeline.named_steps["scaler"]
            if normalization == "standard":
                np.testing.assert_allclose(scaler.mean_, selected.mean(axis=0))
                np.testing.assert_allclose(scaler.var_, selected.var(axis=0))
            else:
                np.testing.assert_allclose(scaler.center_, np.median(selected, axis=0))
                expected_scale = np.percentile(selected, 75, axis=0)-np.percentile(selected, 25, axis=0)
                expected_scale[expected_scale < 10*np.finfo(float).eps] = 1
                np.testing.assert_allclose(scaler.scale_, expected_scale)
            images = prep.unscaled_images(prep.sequence.transform(pack, training)).astype(float)
            np.testing.assert_allclose(prep.image_mean, images.mean(axis=(0, 2, 3), keepdims=True))
            np.testing.assert_allclose(prep.image_std, np.maximum(images.std(axis=(0, 2, 3), keepdims=True), self.config["spectral_std_floor"]))
            changed = copy.deepcopy(pack)
            changed.observations[positions[-1]+1:] = 999999
            changed.y[:] = 1-changed.y
            other = InputTransform(spec, self.config).fit(changed, training)
            np.testing.assert_array_equal(prep.transform(pack, training), other.transform(changed, training))
            np.testing.assert_array_equal(prep.image_mean, other.image_mean)

    def test_volume_independence_across_entire_history(self):
        changed = self.daily.copy()
        changed["volume"] = np.arange(len(changed), dtype=float)*1000000
        packs, _, _ = build_packs(changed, self.config)
        for history in packs:
            for symbol, pack in packs[history].items():
                np.testing.assert_array_equal(pack.observations, self.packs[history][symbol].observations)
                np.testing.assert_array_equal(pack.y, self.packs[history][symbol].y)

    def test_future_prices_and_all_volume_cannot_change_earlier_inputs(self):
        target = self.packs["recent"]["ADVANC"].target_dates[40]
        changed = self.daily.copy()
        changed.loc[changed.trade_date >= target, ["open", "high", "low", "close"]] += 20.5
        changed["volume"] *= 100
        _, frames, _ = build_packs(changed, self.config)
        names = [item["feature"] for item in self.catalog]
        self.assertFalse(any("volume" in name for name in names))
        for history in frames:
            mask = frames[history].target_date <= target
            np.testing.assert_array_equal(frames[history].loc[mask, names], self.frames[history].loc[mask, names])

    def test_loader_predicate_before_bad_sealed_row_and_source_seam(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)/"daily.parquet"
            bad = self.daily.iloc[:1].copy()
            bad["trade_date"] = pd.Timestamp(self.config["sealed_start"])
            bad[["open", "high", "low", "close", "volume"]] = -999
            pd.concat([self.daily.drop(columns="available_at"), bad.drop(columns="available_at")]).to_parquet(path, index=False)
            cfg = {**self.config, "daily_path": str(path), "daily_sha256": sha256(path)}
            loaded, audit = load_daily(cfg)
            self.assertEqual(len(loaded), len(self.daily))
            self.assertFalse(audit["sealed_prices_loaded_by_this_loader"])
            wrong = self.daily.drop(columns="available_at").copy()
            wrong.loc[0, "source"] = "setsmart_eod"
            path2 = Path(directory)/"wrong.parquet"
            wrong.to_parquet(path2, index=False)
            with self.assertRaisesRegex(ValueError, "seam"):
                load_daily({**cfg, "daily_path": str(path2), "daily_sha256": sha256(path2)})


if __name__ == "__main__":
    unittest.main()
