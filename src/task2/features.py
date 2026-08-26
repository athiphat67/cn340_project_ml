"""Feature construction for Task 2 (build guide phase P2).

Zone discipline:
- Zone A columns use only information strictly before day ``t``; every rolling
  quantity is evaluated on data up to ``t-1`` via ``.shift(1)``.
- Zone B columns may additionally use day ``t``'s ``open`` (known at or before
  the 16:00 cutoff). Day ``t``'s close/high/low/volume are never read.

Owner decision (2026-08-25): stoch_k14, vol_ratio_5_20 and atr14_pct are
excluded from the feature matrix. Wilder ATR(14) is still computed internally
as the volatility normalizer for ``gap_atr`` but never exposed as a column.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

GROUP_FEATURES: dict[str, list[str]] = {
    "momentum": ["r1", "r2", "r3", "r5", "r10", "r20"],
    "trend": ["dist_sma20", "dist_sma50", "sma_spread_10_30"],
    "oscillator": ["rsi14"],
    "volatility": ["rv5", "rv20"],
    "volume": ["vol_z20", "vol_trend5"],
    "calendar": ["dow_sin", "dow_cos"],
    "gap": ["gap", "gap_atr"],
}

ZONE_A_GROUPS = [g for g in GROUP_FEATURES if g != "gap"]
ZONE_B_GROUP = "gap"
MOMENTUM_LAGS = [1, 2, 3, 5, 10, 20]
RSI_PERIOD = 14
ATR_PERIOD = 14


def enabled_features(groups_enabled: list[str] | None = None) -> list[str]:
    """Ordered feature names for the given groups; ``None`` means every group."""
    groups = list(GROUP_FEATURES) if groups_enabled is None else groups_enabled
    unknown = [g for g in groups if g not in GROUP_FEATURES]
    if unknown:
        raise ValueError(f"unknown feature groups: {unknown}")
    return [name for g in groups for name in GROUP_FEATURES[g]]


def _wilder_rsi(close: pd.Series, period: int = RSI_PERIOD) -> pd.Series:
    delta = close.diff()
    gain = delta.clip(lower=0.0)
    loss = (-delta).clip(lower=0.0)
    avg_gain = gain.ewm(alpha=1.0 / period, adjust=False, min_periods=period).mean()
    avg_loss = loss.ewm(alpha=1.0 / period, adjust=False, min_periods=period).mean()
    rs = avg_gain / avg_loss.replace(0.0, np.nan)
    rsi = 100.0 - 100.0 / (1.0 + rs)
    rsi = rsi.fillna(50.0).where(~((avg_gain == 0) & (avg_loss == 0)), 50.0)
    rsi[(avg_loss == 0.0) & (avg_gain > 0)] = 100.0
    return rsi


def _atr_pct(high: pd.Series, low: pd.Series, close: pd.Series, period: int = ATR_PERIOD) -> pd.Series:
    prev_close = close.shift(1)
    tr = pd.concat(
        [
            high - low,
            (high - prev_close).abs(),
            (low - prev_close).abs(),
        ],
        axis=1,
    ).max(axis=1)
    atr = tr.ewm(alpha=1.0 / period, adjust=False, min_periods=period).mean()
    return atr / close


def _symbol_features(sub: pd.DataFrame) -> pd.DataFrame:
    close = sub["close"].astype("float64")
    open_ = sub["open"].astype("float64")
    high = sub["high"].astype("float64")
    low = sub["low"].astype("float64")
    volume = sub["volume"].astype("float64")
    ret1 = close / close.shift(1) - 1.0

    out: dict[str, pd.Series] = {}
    for k in MOMENTUM_LAGS:
        out[f"r{k}"] = close.shift(k) / close.shift(k + 1) - 1.0

    sma10 = close.rolling(10).mean()
    sma20 = close.rolling(20).mean()
    sma30 = close.rolling(30).mean()
    sma50 = close.rolling(50).mean()
    out["dist_sma20"] = (close / sma20 - 1.0).shift(1)
    out["dist_sma50"] = (close / sma50 - 1.0).shift(1)
    out["sma_spread_10_30"] = ((sma10 - sma30) / sma30).shift(1)

    out["rsi14"] = _wilder_rsi(close).shift(1)

    out["rv5"] = ret1.rolling(5).std().shift(1)
    out["rv20"] = ret1.rolling(20).std().shift(1)

    vol_ma20 = volume.rolling(20).mean()
    vol_sd20 = volume.rolling(20).std()
    out["vol_z20"] = ((volume - vol_ma20) / vol_sd20).shift(1)

    log_volume = np.log1p(volume)
    out["vol_trend5"] = (
        log_volume.rolling(5).mean() - log_volume.rolling(20).mean()
    ).shift(1)

    weekday = pd.to_datetime(sub["timestamp"]).dt.weekday.astype("float64")
    angle = 2.0 * np.pi * weekday / 5.0
    out["dow_sin"] = np.sin(angle)
    out["dow_cos"] = np.cos(angle)

    out["gap"] = open_ / close.shift(1) - 1.0
    atr_pct_prev = _atr_pct(high, low, close).shift(1)
    out["gap_atr"] = out["gap"] / atr_pct_prev.replace(0.0, np.nan)

    return pd.DataFrame(out, index=sub.index)


def build_features(df: pd.DataFrame, groups_enabled: list[str] | None = None) -> pd.DataFrame:
    """Build the feature matrix aligned to ``df``'s index.

    ``df`` must contain ``symbol, timestamp, open, high, low, close, volume``.
    Computation is grouped per symbol so no value crosses symbols. Warmup rows
    contain NaN; use :func:`complete_cases` before training.
    """
    needed = {"symbol", "timestamp", "open", "high", "low", "close", "volume"}
    missing = needed - set(df.columns)
    if missing:
        raise ValueError(f"build_features requires columns {sorted(missing)}")
    wanted = enabled_features(groups_enabled)
    parts = [_symbol_features(group) for _, group in df.groupby("symbol", sort=False)]
    matrix = pd.concat(parts, axis=0).reindex(df.index) if parts else pd.DataFrame(index=df.index)
    ordered = matrix[wanted].astype("float64")
    ordered.name = "features"
    return ordered


def complete_cases(features: pd.DataFrame, target: pd.Series | None = None) -> pd.Index:
    """Index of rows with no NaN across ``features`` (and a defined target)."""
    mask = features.notna().all(axis=1)
    if target is not None:
        mask &= target.notna()
    return features.index[mask]
