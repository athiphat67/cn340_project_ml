"""F3 causal wavelet features (protocol 03a section 5.10)."""

from __future__ import annotations

import numpy as np
import pywt

from .registry import FeatureContext, FeatureValue, feature_value, nan_value

WINDOW = 16
WAVELET = "db2"
LEVEL = 2
MODE = "symmetric"


def _coefficients(
    context: FeatureContext,
) -> tuple[np.ndarray, np.ndarray, np.ndarray] | None:
    close = context.bars["close"].to_numpy(dtype="float64")
    if len(close) < WINDOW + 1:
        return None
    trailing = close[-(WINDOW + 1) :]
    if not np.isfinite(trailing).all() or bool((trailing <= 0.0).any()):
        return None
    returns = np.diff(np.log(trailing))
    c_a2, c_d2, c_d1 = pywt.wavedec(
        returns, WAVELET, mode=MODE, level=LEVEL
    )
    return (
        np.asarray(c_a2, dtype="float64"),
        np.asarray(c_d2, dtype="float64"),
        np.asarray(c_d1, dtype="float64"),
    )


def _energy_ratios(
    context: FeatureContext,
) -> tuple[float, float] | None:
    coefficients = _coefficients(context)
    if coefficients is None:
        return None
    c_a2, c_d2, c_d1 = coefficients
    total = float(np.square(c_a2).sum() + np.square(c_d2).sum() + np.square(c_d1).sum())
    if not np.isfinite(total) or total <= 0.0:
        return None
    return float(np.square(c_d1).sum() / total), float(np.square(c_d2).sum() / total)


def f3_wav_a2_last(context: FeatureContext) -> FeatureValue:
    coefficients = _coefficients(context)
    if coefficients is None:
        return nan_value(context.intraday_edge_ts)
    return feature_value(float(coefficients[0][-1]), context.intraday_edge_ts)


def f3_wav_a2_slope(context: FeatureContext) -> FeatureValue:
    coefficients = _coefficients(context)
    if coefficients is None or len(coefficients[0]) < 2:
        return nan_value(context.intraday_edge_ts)
    values = coefficients[0]
    slope = np.polyfit(np.arange(len(values), dtype="float64"), values, 1)[0]
    return feature_value(float(slope), context.intraday_edge_ts)


def f3_wav_re_d1(context: FeatureContext) -> FeatureValue:
    ratios = _energy_ratios(context)
    return nan_value(context.intraday_edge_ts) if ratios is None else feature_value(
        ratios[0], context.intraday_edge_ts
    )


def f3_wav_re_d2(context: FeatureContext) -> FeatureValue:
    ratios = _energy_ratios(context)
    return nan_value(context.intraday_edge_ts) if ratios is None else feature_value(
        ratios[1], context.intraday_edge_ts
    )


def f3_wav_d1_std(context: FeatureContext) -> FeatureValue:
    coefficients = _coefficients(context)
    if coefficients is None or len(coefficients[2]) < 2:
        return nan_value(context.intraday_edge_ts)
    return feature_value(float(coefficients[2].std(ddof=1)), context.intraday_edge_ts)
