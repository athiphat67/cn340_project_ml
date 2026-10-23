"""Causal conditional-state features and signed complex time-frequency maps."""
from __future__ import annotations

import copy

import numpy as np
import pandas as pd

from ..preopen_cnn.features import make_sequences
from ..preopen_cnn_v2.features import SequenceNormalizer, feature_frame as base_frame
from ..preopen_spectrogram.features import load_daily
from ..preopen_v3.target import close_parity


def conditional_probability(close, window, minimum, beta):
    """At completed date i, estimate next Odd from ONLY transitions ending <= i.

    Match previous parity of historical pairs against today's known parity.
    Beta smoothing; fall back to smoothed unconditional past Odd share if fewer
    than minimum matching pairs. A missing session never becomes a 2-day pair.
    Caller shifts this completed-date statistic once to target date i+1.
    """
    parity = close.map(lambda v: close_parity(v) if pd.notna(v) else np.nan)
    previous = parity.shift()
    result = pd.Series(np.nan, index=close.index)
    for i in range(window, len(close)):
        current = parity.iloc[i]
        if pd.isna(current):
            continue
        y = parity.iloc[i-window+1:i+1].to_numpy()
        state = previous.iloc[i-window+1:i+1].to_numpy()
        valid = np.isfinite(y) & np.isfinite(state)
        if int(valid.sum()) != window:
            continue
        matching = valid & (state == current)
        chosen = y[matching] if int(matching.sum()) >= minimum else y[valid]
        result.iloc[i] = (chosen.sum()+beta)/(len(chosen)+2*beta)
    return result


def build_packs(daily, config, *, sessions=None, prediction_date=None):
    packs, frames, catalog = {}, {}, None
    grid = pd.DatetimeIndex(pd.to_datetime(sessions if sessions is not None else daily.trade_date.unique())).sort_values()
    columns = list(dict.fromkeys(n for names in config["feature_profiles"].values() for n in names))
    known = [n for n in columns if n != "conditional_odd_probability60"]
    for history, start in config["histories"].items():
        subset = daily.loc[daily.trade_date >= pd.Timestamp(start)].copy()
        local = {**config, "feature_profiles": {"catalog": known}}
        dates = grid[grid >= pd.Timestamp(start)]
        frame, items = base_frame(subset, local, sessions=dates)
        for symbol in config["symbols"]:
            close = subset.loc[subset.symbol.eq(symbol)].set_index("trade_date").reindex(dates).close
            statistic = conditional_probability(close, config["conditional_window"],
                                                config["conditional_min_pairs"], config["conditional_beta"])
            frame.loc[frame.symbol.eq(symbol), "conditional_odd_probability60"] = statistic.shift().to_numpy()
        items.append({"feature": "conditional_odd_probability60", "family": "past_state",
                      "formula": "Beta-smoothed Odd transitions ending <=t-1, conditioned on parity(C[t-1]); window60",
                      "rationale": "Known previous integer parity selects historical transition state; no target-day label",
                      "availability": "Completed prior sessions only; inherited EOD availability assumption"})
        catalog = [next(item for item in items if item["feature"] == n) for n in columns]
        frames[history] = frame
        packs[history] = make_sequences(subset, frame, catalog, config, prediction_date=prediction_date)
    return packs, frames, catalog


def time_frequency(sequence, n_fft, hop, window, mode):
    """Image channels are Fourier coefficients, NEVER appended raw/latest inputs.

    Power: log1p(|z|^2). Complex: asinh(Re z), asinh(Im z). Combined: all three.
    z is STFT/sqrt(window energy). Signed asinh is invertible and avoids phase
    angle discontinuities. Modes with complex coefficients distinguish x/-x.
    No padding, detrending or centering; right-aligned complete historical frames.
    """
    x = np.asarray(sequence, dtype=np.float64)
    if x.ndim != 3 or not np.isfinite(x).all() or n_fft < 2 or n_fft > x.shape[-1] or hop < 1:
        raise ValueError("Invalid finite sequence/STFT")
    if window == "hann":
        w = .5-.5*np.cos(2*np.pi*np.arange(n_fft)/n_fft)
    elif window == "rectangular":
        w = np.ones(n_fft)
    else:
        raise ValueError("Unregistered window")
    offset = (x.shape[-1]-n_fft) % hop
    blocks = np.lib.stride_tricks.sliding_window_view(x, n_fft, axis=-1)[..., offset::hop, :]
    raw = np.fft.rfft(blocks*w, axis=-1)
    energy = np.square(w).sum()
    z = (raw/np.sqrt(energy)).swapaxes(-2, -1)
    # Match V1 operation order exactly for the prespecified power control.
    power = np.log1p(np.square(np.abs(raw))/energy).swapaxes(-2, -1)
    real, imaginary = np.arcsinh(z.real), np.arcsinh(z.imag)
    if mode == "power":
        result = power
    elif mode == "complex":
        result = np.concatenate([real, imaginary], axis=1)
    elif mode == "combined":
        result = np.concatenate([power, real, imaginary], axis=1)
    else:
        raise ValueError("Unregistered image mode")
    return np.ascontiguousarray(result, dtype=np.float32)


class InputTransform:
    def __init__(self, spec, config):
        self.spec = copy.deepcopy(spec)
        names = spec["columns"]
        if not config["minimum_features"] <= len(names) <= config["maximum_features"] or len(set(names)) != len(names):
            raise ValueError("Candidate must contain 8-12 distinct features")
        if any("volume" in n for n in names):
            raise ValueError("Volume not approved")
        self.sequence = SequenceNormalizer(names, spec["normalization"], spec["lookback"],
                                          config["preprocessing"]["correlation_threshold"])
        self.std_floor = config["spectral_std_floor"]

    def raw_images(self, sequence):
        s = self.spec
        return time_frequency(sequence, s["n_fft"], s["hop"], s["window"], s["image_mode"])

    def fit(self, pack, indices):
        self.sequence.fit(pack, indices)
        self.retained_columns = list(self.sequence.retained_columns)
        factors = {"power": ["power"], "complex": ["real", "imaginary"], "combined": ["power", "real", "imaginary"]}
        self.image_channels = [f"{component}:{name}" for component in factors[self.spec["image_mode"]]
                               for name in self.retained_columns]
        images = self.raw_images(self.sequence.transform(pack, indices)).astype(float)
        self.image_mean = images.mean(axis=(0, 2, 3), keepdims=True)
        self.image_std = np.maximum(images.std(axis=(0, 2, 3), keepdims=True), self.std_floor)
        return self

    def transform(self, pack, indices):
        images = self.raw_images(self.sequence.transform(pack, indices))
        result = (images-self.image_mean)/self.image_std
        if not np.isfinite(result).all():
            raise ValueError("Nonfinite image")
        return np.ascontiguousarray(result, dtype=np.float32)
