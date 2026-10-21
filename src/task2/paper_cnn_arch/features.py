"""Causal numeric representations; no chart rendering or image interpolation."""
from __future__ import annotations

import numpy as np
import pandas as pd

CORE = ("cum_return", "mean_return", "volatility", "up_fraction", "dist_sma", "dist_ema", "rsi", "drawdown")
TATANE = ("rsi", "williams_r", "mfi", "macd", "ppo", "roc", "cmf", "cmo", "sma",
          "ema", "wma", "hma", "tema", "cci", "dpo", "kst", "eom", "dmi", "psar", "volume", "drawdown")


def _divide(a, b):
    return a / b.replace(0, np.nan)


def _wma(s: pd.Series, n: int) -> pd.Series:
    weights = np.arange(1, n + 1, dtype=float)
    return s.rolling(n).apply(lambda w: np.dot(w, weights) / weights.sum(), raw=True)


def _ema(s: pd.Series, n: int) -> pd.Series:
    return s.ewm(span=n, adjust=False, min_periods=n).mean()


def _psar(high: pd.Series, low: pd.Series, initial: float = 0.02, maximum: float = 0.2) -> pd.Series:
    """Past-only Parabolic SAR, initialized with the first two observations."""
    h, l = high.to_numpy(), low.to_numpy()
    result = np.full(len(h), np.nan)
    if len(h) < 2:
        return pd.Series(result, index=high.index)
    rising, sar, extreme, acceleration = True, l[0], h[0], initial
    for i in range(1, len(h)):
        sar += acceleration * (extreme - sar)
        if rising:
            sar = min(sar, l[i - 1], l[max(0, i - 2)])
            if l[i] < sar:
                rising, sar, extreme, acceleration = False, extreme, l[i], initial
            elif h[i] > extreme:
                extreme, acceleration = h[i], min(maximum, acceleration + initial)
        else:
            sar = max(sar, h[i - 1], h[max(0, i - 2)])
            if h[i] > sar:
                rising, sar, extreme, acceleration = True, extreme, h[i], initial
            elif l[i] < extreme:
                extreme, acceleration = l[i], min(maximum, acceleration + initial)
        result[i] = sar
    return pd.Series(result, index=high.index)


def core_features(close: pd.Series, periods: list[int]) -> np.ndarray:
    close = close.astype(float)
    returns = close.pct_change(fill_method=None)
    delta = close.diff()
    values = {name: [] for name in CORE}
    for n in periods:
        gain = delta.clip(lower=0).ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
        loss = (-delta).clip(lower=0).ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
        rsi = 100 - 100 / (1 + _divide(gain, loss))
        rsi = rsi.mask(loss.eq(0) & gain.gt(0), 100).mask(loss.eq(0) & gain.eq(0), 50)
        by_name = {
            "cum_return": close / close.shift(n) - 1,
            "mean_return": returns.rolling(n).mean(),
            "volatility": returns.rolling(n).std(),
            "up_fraction": returns.gt(0).where(returns.notna()).rolling(n).mean(),
            "dist_sma": close / close.rolling(n).mean() - 1,
            "dist_ema": close / _ema(close, n) - 1,
            "rsi": rsi,
            "drawdown": close.rolling(n).apply(lambda w: -np.min(w / np.maximum.accumulate(w) - 1), raw=True),
        }
        for name in CORE:
            values[name].append(by_name[name].to_numpy())
    return np.stack([np.stack(values[name], axis=1) for name in CORE], axis=1)


def indicator_candidates(daily: pd.DataFrame, periods: list[int]) -> tuple[np.ndarray, list[str]]:
    """21 families x 21 periods; drawdown explicitly replaces unavailable IBR.

    OHLCV is the own-stock cutoff aggregation, not current official close.
    Definitions for multi-parameter indicators are fixed adaptations below.
    Warm-up NaNs remain for training-only median imputation.
    """
    c, h, l, v = (daily[name].astype(float).reset_index(drop=True) for name in ("close", "high", "low", "volume"))
    typical = (h + l + c) / 3
    flow = typical * v
    tr = pd.concat([h - l, (h - c.shift()).abs(), (l - c.shift()).abs()], axis=1).max(axis=1)
    up, down = h.diff(), -l.diff()
    plus = up.where(up.gt(down) & up.gt(0), 0.0)
    minus = down.where(down.gt(up) & down.gt(0), 0.0)
    midpoint = (h + l) / 2
    sar = _psar(h, l)
    core = core_features(c, periods)
    values = {name: [] for name in TATANE}
    for j, n in enumerate(periods):
        ema1 = _ema(c, n)
        ema2, ema3 = _ema(ema1, n), _ema(_ema(ema1, n), n)
        fast = _ema(c, max(2, n // 2))
        positive_flow = flow.where(typical.diff().gt(0), 0).rolling(n).sum()
        negative_flow = flow.where(typical.diff().lt(0), 0).rolling(n).sum()
        mfi = 100 * _divide(positive_flow, positive_flow + negative_flow)
        gains, losses = c.diff().clip(lower=0).rolling(n).sum(), (-c.diff()).clip(lower=0).rolling(n).sum()
        mad = typical.rolling(n).apply(lambda w: np.mean(np.abs(w - w.mean())), raw=True)
        kst = sum(k * c.pct_change(k * n, fill_method=None).rolling(max(2, n // 3)).mean() for k in range(1, 5))
        smoothed_tr = tr.ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
        plus_di = 100 * _divide(plus.ewm(alpha=1 / n, adjust=False, min_periods=n).mean(), smoothed_tr)
        minus_di = 100 * _divide(minus.ewm(alpha=1 / n, adjust=False, min_periods=n).mean(), smoothed_tr)
        money_multiplier = _divide(2 * c - h - l, h - l).fillna(0)
        by_name = {
            "rsi": pd.Series(core[:, CORE.index("rsi"), j]),
            "williams_r": -100 * _divide(h.rolling(n).max() - c, h.rolling(n).max() - l.rolling(n).min()),
            "mfi": mfi,
            "macd": fast - ema1,
            "ppo": 100 * (fast / ema1 - 1),
            "roc": c.pct_change(n, fill_method=None),
            "cmf": _divide((money_multiplier * v).rolling(n).sum(), v.rolling(n).sum()),
            "cmo": 100 * _divide(gains - losses, gains + losses),
            "sma": c.rolling(n).mean(), "ema": ema1, "wma": _wma(c, n),
            "hma": _wma(2 * _wma(c, max(2, n // 2)) - _wma(c, n), max(2, int(np.sqrt(n)))),
            "tema": 3 * ema1 - 3 * ema2 + ema3,
            "cci": _divide(typical - typical.rolling(n).mean(), 0.015 * mad),
            # Trailing DPO: historical shift, never a centered/future shift.
            "dpo": c.shift(n // 2 + 1) - c.rolling(n).mean(),
            "kst": kst,
            "eom": _divide(midpoint.diff() * (h - l), v).rolling(n).mean(),
            "dmi": plus_di - minus_di,
            # Average historical SAR distance makes the period meaningful.
            "psar": (c / sar - 1).rolling(n).mean(),
            "volume": v.rolling(n).mean(),
            "drawdown": pd.Series(core[:, CORE.index("drawdown"), j]),
        }
        for name in TATANE:
            values[name].append(by_name[name].to_numpy())
    names = [f"{name}_{n}" for name in TATANE for n in periods]
    matrix = np.stack([np.stack(values[name], axis=1) for name in TATANE], axis=1)
    return matrix.reshape(len(c), -1), names


def filter_bank(settings: dict) -> tuple[np.ndarray, np.ndarray]:
    bins = settings["window"] // 2 + 1
    edges = np.linspace(0, bins - 1, settings["bands"] + 2) ** settings["spacing_exponent"]
    edges *= (bins - 1) / edges[-1]
    frequencies = np.arange(bins)
    filters = []
    for left, center, right in zip(edges[:-2], edges[1:-1], edges[2:]):
        triangle = np.maximum(0, np.minimum((frequencies - left) / (center - left), (right - frequencies) / (right - center)))
        if triangle.sum() <= 0:
            raise ValueError("frequency band has no sampled support")
        filters.append(triangle / triangle.sum())
    weights = 1 - (1 - settings["high_frequency_weight"]) * edges[1:-1] / (bins - 1)
    return np.asarray(filters), weights.astype(np.float32)


def jia_image(prices: np.ndarray, settings: dict) -> np.ndarray:
    """Log power then triangular aggregation, using only the supplied prefix."""
    prices = np.asarray(prices, dtype=float)
    window, hop = settings["window"], settings["hop"]
    if len(prices) < window or not np.isfinite(prices).all() or (prices <= 0).any():
        raise ValueError("invalid bounded price history")
    hann = 0.5 - 0.5 * np.cos(2 * np.pi * np.arange(window) / window)
    frames = np.lib.stride_tricks.sliding_window_view(prices, window)[::hop]
    coefficients = np.fft.rfft(frames * hann, axis=1).T
    log_power = np.log(np.maximum(np.abs(coefficients) ** 2 / np.sum(hann ** 2), settings["power_floor"]))
    bank, _ = filter_bank(settings)
    return (bank @ log_power)[None].astype(np.float32)
