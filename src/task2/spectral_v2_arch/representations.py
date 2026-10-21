"""Cutoff-prefix transforms retaining signed real/imaginary coefficients."""
from __future__ import annotations

import numpy as np
import pywt
from importlib.metadata import version


def transform(prices: np.ndarray, representation: str, cfg: dict) -> np.ndarray:
    prices = np.asarray(prices,dtype=np.float64)
    if prices.ndim != 1 or len(prices)<2 or not np.isfinite(prices).all() or (prices<=0).any():
        raise ValueError('spectral history requires positive finite prices')
    signal = (np.diff(np.log(prices)) if representation=='complex_return'
              else np.log(prices[1:]/prices[1]))
    if representation in {'complex_return','complex_price'}:
        window,hop = int(cfg['window']),int(cfg['hop'])
        if window<2 or hop<1 or len(signal)<window:
            raise ValueError('invalid STFT window or insufficient history')
        hann = .5-.5*np.cos(2*np.pi*np.arange(window)/window)
        frames = np.lib.stride_tricks.sliding_window_view(signal,window)[::hop]
        coefficients = np.fft.rfft(frames*hann,axis=1).T/np.sqrt(np.sum(hann**2))
    elif representation=='signed_cwt':
        scales = np.geomspace(cfg['cwt_min_scale'],cfg['cwt_max_scale'],cfg['cwt_scales'])
        frequencies = pywt.scale2frequency(cfg['cwt_wavelet'],scales,precision=cfg['cwt_precision'])
        if (frequencies<=0).any() or (frequencies>.5).any():
            raise ValueError('wavelet scales violate Nyquist and risk aliasing')
        # PyWavelets convolution extends the bounded signal with zeros. These
        # edge coefficients are deterministic, not estimates of future prices.
        coefficients,_ = pywt.cwt(signal,scales,cfg['cwt_wavelet'],sampling_period=1.,
            method=cfg['cwt_method'],precision=cfg['cwt_precision'])
    else:
        raise ValueError(f'unsupported representation {representation}')
    result = np.stack((coefficients.real,coefficients.imag)).astype(np.float32)
    if not np.isfinite(result).all():
        raise ValueError('nonfinite spectral coefficients')
    return result


def wavelet_metadata(cfg: dict) -> dict:
    scales = np.geomspace(cfg['cwt_min_scale'],cfg['cwt_max_scale'],cfg['cwt_scales'])
    wavelet = pywt.ContinuousWavelet(cfg['cwt_wavelet'])
    return {'backend':'PyWavelets','distribution_version':version('PyWavelets'),
            'module_version':pywt.__version__,'scales':scales.tolist(),
            'frequencies_per_observation':pywt.scale2frequency(wavelet,scales).tolist(),
            'boundary':'zero extension of cutoff-bounded prefix; no future observations',
            'support_half_width_observations':(scales*max(abs(wavelet.lower_bound),abs(wavelet.upper_bound))).tolist(),
            'edge_warning':'large scales near either edge are boundary affected; no full invertibility claim'}
