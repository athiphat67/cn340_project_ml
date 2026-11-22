"""Training-only signal and valid-pixel normalization; no filling clock gaps."""
from __future__ import annotations

import copy

import numpy as np


def spectrum(values, mask, scale):
    """Left-clock-aligned periodic Hann STFT; no padding, detrending or gap join."""
    n, hop = scale['n_fft'], scale['hop']
    frames = np.lib.stride_tricks.sliding_window_view(values, n, axis=-1)[..., ::hop, :]
    support = np.lib.stride_tricks.sliding_window_view(mask, n, axis=-1)[:, ::hop].all(-1)
    window = .5-.5*np.cos(2*np.pi*np.arange(n)/n)
    z = np.fft.rfft(frames*window, axis=-1)/np.sqrt(np.square(window).sum())
    z = z.swapaxes(-1, -2)
    images = np.concatenate([np.log1p(abs(z)**2), np.arcsinh(z.real), np.arcsinh(z.imag)], axis=1)
    images = np.where(support[:, None, None, :], images, 0.)
    return images, support


def moments(values, mask, floor):
    # [N,C,L] or [N,C,F,T], mask [N,L/T]. Statistics use ONLY valid TRAIN support.
    axes = tuple(i for i in range(values.ndim) if i != 1)
    weight = mask[:, None, :] if values.ndim == 3 else np.broadcast_to(mask[:, None, None, :], (len(mask), 1, values.shape[2], values.shape[3]))
    count = weight.sum(axis=axes, keepdims=True)
    if not np.all(count > 0):
        raise ValueError('Training prefix contains no complete spectral support')
    mean = (values*weight).sum(axis=axes, keepdims=True)/count
    std = np.sqrt((np.square(values-mean)*weight).sum(axis=axes, keepdims=True)/count)
    return mean, np.maximum(std, floor)


class MinuteTransform:
    def __init__(self, spec, config):
        self.spec = copy.deepcopy(spec)
        self.std_floor = config['spectral_std_floor']
        self.retained_columns = list(config['minute_signals'])
        self.image_channels = 3*len(self.retained_columns)

    def fit(self, pack, indices):
        indices = np.asarray(indices, dtype=int)
        self.fit_dates = list(pack.target_dates[indices].strftime('%Y-%m-%d'))
        self.source_dates = list(pack.minute_source_dates[indices].strftime('%Y-%m-%d'))
        self.parameters = []
        for scale in self.spec['minute_scales']:
            values, mask = pack.minute[scale['interval']]
            values, mask = values[indices].astype(float), mask[indices]
            mean, std = moments(values, mask, self.std_floor)
            normalized = np.where(mask[:, None, :], (values-mean)/std, 0.)
            images, support = spectrum(normalized, mask, scale)
            image_mean, image_std = moments(images, support, self.std_floor)
            self.parameters.append((mean, std, image_mean, image_std))
        return self

    def transform(self, pack, indices):
        pieces = []
        max_freq = max(s['n_fft']//2+1 for s in self.spec['minute_scales'])
        for scale, (mean, std, image_mean, image_std) in zip(self.spec['minute_scales'], self.parameters, strict=True):
            values, mask = pack.minute[scale['interval']]
            values, mask = values[indices].astype(float), mask[indices]
            values = np.where(mask[:, None, :], (values-mean)/std, 0.)
            image, support = spectrum(values, mask, scale)
            image = np.where(support[:, None, None, :], (image-image_mean)/image_std, 0.)
            support_image = np.broadcast_to(support[:, None, None, :], (len(indices), 1, image.shape[2], image.shape[3]))
            image = np.concatenate([image, support_image], axis=1)
            pieces.append(np.pad(image, ((0, 0), (0, 0), (0, max_freq-image.shape[2]), (0, 0))))
        result = np.ascontiguousarray(np.concatenate(pieces, axis=-1), dtype=np.float32)
        if not np.isfinite(result).all():
            raise ValueError('Nonfinite minute images')
        return result
