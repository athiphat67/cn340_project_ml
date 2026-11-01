"""Reuse frozen STFT/normalizers; pack multiple images without interpolation."""
from __future__ import annotations

import copy

import numpy as np

from ..preopen_spectrogram_v2.features import InputTransform as SingleTransform


def image_layout(spec):
    return [(s['n_fft']//2+1, 1+(spec['lookback']-s['n_fft'])//s['hop']) for s in spec['scales']]


class InputTransform:
    """Fit each resolution using training only and the exact old implementation.

    Packing pads frequency to the maximum and joins time. The model crops each
    image BEFORE convolution, so neither padding nor the join enters its CNN.
    A single-scale input is bitwise identical to the original image transform.
    """
    def __init__(self, spec, config):
        self.spec = copy.deepcopy(spec)
        self.transforms = [SingleTransform({**spec, **scale}, config) for scale in spec['scales']]

    def fit(self, pack, indices):
        for transform in self.transforms:
            transform.fit(pack, indices)
        self.retained_columns = list(self.transforms[0].retained_columns)
        self.image_channels = list(self.transforms[0].image_channels)
        if any(t.retained_columns != self.retained_columns for t in self.transforms):
            raise ValueError('Different feature filtering across resolutions')
        return self

    def transform(self, pack, indices):
        images = [t.transform(pack, indices) for t in self.transforms]
        max_frequency = max(x.shape[2] for x in images)
        packed = np.concatenate([np.pad(x, ((0, 0), (0, 0), (0, max_frequency-x.shape[2]), (0, 0))) for x in images], axis=3)
        if not np.isfinite(packed).all():
            raise ValueError('Nonfinite image pack')
        return np.ascontiguousarray(packed, dtype=np.float32)
