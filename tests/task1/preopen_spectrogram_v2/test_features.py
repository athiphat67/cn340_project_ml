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
from src.task1.preopen_spectrogram.features import log_spectrogram
from src.task1.preopen_spectrogram_v2.experiment import initial_specs, load_config
from src.task1.preopen_spectrogram_v2.features import (InputTransform, build_packs, conditional_probability,
                                                     load_daily, time_frequency)


def fixture():
    c = load_config()
    dates = pd.bdate_range("2016-08-25", periods=420)
    c.update(histories={"recent": str(dates[120].date()), "extended": str(dates[0].date())},
             source_seam=str(dates[120].date()), outer_splits=2, outer_test_size=12,
             inner_splits=2, inner_test_size=8, seeds=[340])
    c["training"] = {**c["training"], "device": "cpu", "max_epochs": 2, "min_epochs": 1,
                     "patience": 1, "early_stop_min_rows": 8}
    rng = np.random.default_rng(340)
    rows = []
    for symbol in c["symbols"]:
        close = 142+np.cumsum(rng.choice([-.5, 0, .5], len(dates)))
        for i, day in enumerate(dates):
            op = close[max(0, i-1)]
            rows.append({"symbol": symbol, "trade_date": day, "source": "yahoo_chart" if i < 120 else "setsmart_eod",
                         "interval": "1d", "open": op, "high": max(op, close[i])+.5, "low": min(op, close[i])-.5,
                         "close": close[i], "volume": float(rng.integers(1000, 99999)), "is_complete": True,
                         "available_at": day.tz_localize("Asia/Bangkok")+pd.Timedelta("18:00:00")})
    daily = pd.DataFrame(rows)
    packs, frames, catalog = build_packs(daily, c)
    return c, daily, packs, frames, catalog


class FeatureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c, cls.daily, cls.packs, cls.frames, cls.catalog = fixture()

    def test_signed_components_match_torch_and_power_control(self):
        x = np.random.default_rng(7).normal(size=(2, 3, 60))
        for n, h in [(16, 4), (32, 8)]:
            for window in ["hann", "rectangular"]:
                w = torch.hann_window(n, periodic=True, dtype=torch.float64) if window == "hann" else torch.ones(n, dtype=torch.float64)
                offset = (60-n)%h
                z = torch.stft(torch.tensor(x[..., offset:]).reshape(6, -1), n, hop_length=h,
                               window=w, center=False, return_complex=True)/w.square().sum().sqrt()
                shape = (2, 3, n//2+1, 1+(60-n)//h)
                z = z.reshape(shape)
                expected = np.concatenate([np.arcsinh(z.real.numpy()), np.arcsinh(z.imag.numpy())], axis=1)
                np.testing.assert_allclose(time_frequency(x, n, h, window, "complex"), expected, rtol=1e-6, atol=1e-7)
            np.testing.assert_array_equal(time_frequency(x, n, h, "hann", "power"), log_spectrogram(x, n, h))

    def test_sign_is_preserved_and_no_raw_channel_added(self):
        x = np.random.default_rng(9).normal(size=(2, 3, 60))
        for mode, factor in [("power", 1), ("complex", 2), ("combined", 3)]:
            a, b = time_frequency(x, 16, 4, "hann", mode), time_frequency(-x, 16, 4, "hann", mode)
            self.assertEqual(a.shape, (2, factor*3, 9, 12))
            if mode == "power":
                np.testing.assert_array_equal(a, b)
            elif mode == "complex":
                np.testing.assert_array_equal(a, -b)
            else:
                np.testing.assert_array_equal(a[:, :3], b[:, :3])
                np.testing.assert_array_equal(a[:, 3:], -b[:, 3:])

    def test_right_alignment_latest_session_and_channel_isolation(self):
        for n, h in [(16, 4), (32, 8)]:
            x = np.zeros((1, 2, 60)); x[0, 0, -1] = 1
            image = time_frequency(x, n, h, "hann", "complex")
            self.assertGreater(float(np.abs(image[0, 0, :, -1]).sum()), 0)
            np.testing.assert_array_equal(image[0, [1, 3]], 0)

    def test_invalid_transforms_fail(self):
        x = np.ones((1, 2, 60))
        for values in [(x, 64, 4, "hann", "power"), (x, 16, 0, "hann", "power"),
                       (x, 16, 4, "bad", "power"), (x, 16, 4, "hann", "bad")]:
            with self.assertRaises(ValueError):
                time_frequency(*values)

    def test_transition_formula_smoothing_and_missing_session(self):
        values = pd.Series([150., 151., 150., 151., 151., 150., 150., 151.])
        actual = conditional_probability(values, 4, 1, 2.)
        for i in range(4, len(values)):
            y = values.astype(int).to_numpy()%2
            selected = [y[k] for k in range(i-3, i+1) if y[k-1] == y[i]]
            expected = (sum(selected)+2)/(len(selected)+4)
            self.assertAlmostEqual(actual.iloc[i], expected)
        missing = values.copy(); missing.iloc[4] = np.nan
        self.assertTrue(conditional_probability(missing, 4, 1, 2.).iloc[5:].isna().all())

    def test_future_prices_and_all_volumes_do_not_change_earlier_inputs(self):
        target = self.packs["recent"]["ADVANC"].target_dates[40]
        modified = self.daily.copy()
        modified.loc[modified.trade_date >= target, ["open", "high", "low", "close"]] += 20.5
        modified["volume"] *= 1000
        _, frames, _ = build_packs(modified, self.c)
        names = [r["feature"] for r in self.catalog]
        for h in frames:
            mask = frames[h].target_date <= target
            np.testing.assert_array_equal(frames[h].loc[mask, names], self.frames[h].loc[mask, names])
        modified = self.daily.copy(); modified["volume"] = 999.
        packs, _, _ = build_packs(modified, self.c)
        for h in packs:
            for s in packs[h]:
                np.testing.assert_array_equal(packs[h][s].observations, self.packs[h][s].observations)

    def test_train_only_moments_and_unique_session_fit(self):
        pack = self.packs["extended"]["ADVANC"]
        idx = np.arange(60)
        for mode in self.c["image_modes"]:
            for normalization in self.c["normalizations"]:
                spec = dict(next(s for s in initial_specs(self.c) if s["image_mode"] == mode), normalization=normalization)
                prep = InputTransform(spec, self.c).fit(pack, idx)
                positions = np.unique(window_positions(pack, idx, 60))
                np.testing.assert_array_equal(prep.sequence.training_observation_positions, positions)
                images = prep.raw_images(prep.sequence.transform(pack, idx)).astype(float)
                np.testing.assert_array_equal(prep.image_mean, images.mean(axis=(0, 2, 3), keepdims=True))
                np.testing.assert_array_equal(prep.image_std, np.maximum(images.std(axis=(0, 2, 3), keepdims=True), self.c["spectral_std_floor"]))
                changed = copy.deepcopy(pack); changed.observations[positions[-1]+1:] = 1e9; changed.y[:] = 1-changed.y
                other = InputTransform(spec, self.c).fit(changed, idx)
                np.testing.assert_array_equal(prep.transform(pack, idx), other.transform(changed, idx))

    def test_sealed_predicate_still_precedes_bad_row_cleaning(self):
        with tempfile.TemporaryDirectory() as directory:
            raw = self.daily.drop(columns="available_at")
            bad = raw.iloc[:1].copy(); bad["trade_date"] = pd.Timestamp(self.c["sealed_start"])
            bad[["open", "high", "low", "close", "volume"]] = -999
            path = Path(directory)/"data.parquet"
            pd.concat([raw, bad]).to_parquet(path, index=False)
            c = {**self.c, "daily_path": str(path), "daily_sha256": sha256(path)}
            loaded, audit = load_daily(c)
            self.assertEqual(len(loaded), len(raw))
            self.assertFalse(audit["sealed_prices_loaded_by_this_loader"])


if __name__ == "__main__":
    unittest.main()
