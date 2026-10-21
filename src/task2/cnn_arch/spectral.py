"""Cutoff-bounded numerical STFT inputs, without plotting or extra features."""

from __future__ import annotations

import numpy as np


def spectrogram(closes: np.ndarray, window: int, hop: int) -> np.ndarray:
    """Return single-channel log-power, using one leading close for returns."""
    prices = np.asarray(closes, dtype=np.float64)
    if not np.isfinite(prices).all() or (prices <= 0).any():
        raise ValueError("spectrogram history requires positive finite closes")
    returns = np.diff(np.log(prices))
    if len(returns) < window:
        raise ValueError("insufficient history for the STFT window")
    # A periodic Hann matches the standard FFT window convention. No padding.
    hann = 0.5 - 0.5 * np.cos(2 * np.pi * np.arange(window) / window)
    frames = np.lib.stride_tricks.sliding_window_view(returns, window)[::hop]
    transformed = np.fft.rfft(frames * hann, axis=1)
    power = np.abs(transformed) ** 2 / np.sum(hann ** 2)
    return np.log1p(power).T[np.newaxis].astype(np.float32)


class SpectralNormalizer:
    """Per-frequency standardization fitted exclusively on training tensors."""

    def __init__(self, floor: float) -> None:
        self.floor = floor

    def fit(self, tensors: np.ndarray) -> SpectralNormalizer:
        self.mean = tensors.mean(axis=(0, 3), keepdims=True, dtype=np.float64)
        self.std = np.maximum(tensors.std(axis=(0, 3), keepdims=True, dtype=np.float64), self.floor)
        return self

    def transform(self, tensors: np.ndarray) -> np.ndarray:
        result = ((tensors - self.mean) / self.std).astype(np.float32)
        if not np.isfinite(result).all():
            raise ValueError("nonfinite normalized spectrogram")
        return result
