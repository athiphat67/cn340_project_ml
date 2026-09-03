"""Feature construction for Task 2 (build guide phase P2).

Zone discipline:
- Zone A columns use only information strictly before day ``t``; every rolling
  quantity is evaluated on data up to ``t-1`` via ``.shift(1)``.
- Zone B columns may additionally use day ``t``'s ``open`` (known at or before
  the 16:00 cutoff). Day ``t``'s close/high/low/volume are never read.

Pipeline variants (bake-off restart 2026-08-27):
- v1 (18 features): every column in :data:`V1_FEATURE_ORDER`, selected via
  ``config features.feature_names``. No winsorize / rolling z-score, fixed
  threshold 0.5, unweighted loss.
- v2 (13 features): the grouped columns in :data:`GROUP_FEATURES`, selected via
  ``features.groups_enabled``. Winsorize + rolling z-score transforms apply.
  This superset module computes every column once; each variant selects only
  the columns it needs, so v2 column values are byte-identical to the
  pre-restart v2 pipeline.

Owner decisions (history):
- 2026-08-25: stoch_k14, vol_ratio_5_20 and atr14_pct excluded. Wilder
  ATR(14) is still computed internally as the normalizer for ``gap_atr`` but
  never exposed as a column.
- 2026-08-26 (v2): removed dist_sma50, sma_spread_10_30, rv20, r3, r10,
  dow_sin/dow_cos; added mom_diff_1_5 and gap_rv_ratio. Those v1 columns
  remain computable and selectable below for the v1 variant.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

GROUP_FEATURES: dict[str, list[str]] = {
    "momentum": ["r1", "r2", "r5", "r20", "mom_diff_1_5"],
    "trend": ["dist_sma20"],
    "oscillator": ["rsi14"],
    "volatility": ["rv5"],
    "volume": ["vol_z20", "vol_trend5"],
    "gap": ["gap", "gap_atr", "gap_rv_ratio"],
}

V1_FEATURE_ORDER = [
    "r1",
    "r2",
    "r3",
    "r5",
    "r10",
    "r20",
    "dist_sma20",
    "dist_sma50",
    "sma_spread_10_30",
    "rsi14",
    "rv5",
    "rv20",
    "vol_z20",
    "vol_trend5",
    "dow_sin",
    "dow_cos",
    "gap",
    "gap_atr",
]

ZONE_A_GROUPS = [g for g in GROUP_FEATURES if g != "gap"]
ZONE_B_GROUP = "gap"
MOMENTUM_LAGS = [1, 2, 3, 5, 10, 20]
RSI_PERIOD = 14
ATR_PERIOD = 14
FEAT_EPS = 1e-8


def all_feature_names() -> list[str]:
    """Every feature column the superset module can compute, ordered."""
    grouped = [name for group in GROUP_FEATURES.values() for name in group]
    seen = set(grouped)
    return grouped + [name for name in V1_FEATURE_ORDER if name not in seen]


def enabled_features(groups_enabled: list[str] | None = None) -> list[str]:
    """Ordered feature names for the given groups; ``None`` means every group."""
    groups = list(GROUP_FEATURES) if groups_enabled is None else groups_enabled
    unknown = [g for g in groups if g not in GROUP_FEATURES]
    if unknown:
        raise ValueError(f"unknown feature groups: {unknown}")
    return [name for g in groups for name in GROUP_FEATURES[g]]


def resolve_features(
    groups_enabled: list[str] | None = None,
    feature_names: list[str] | None = None,
) -> list[str]:
    """Resolve a config to an ordered feature list.

    ``feature_names`` (explicit names, used by pipeline variant v1) wins over
    ``groups_enabled`` (group names, used by variant v2 and tests) when given.
    """
    if feature_names is not None:
        known = set(all_feature_names())
        unknown = [f for f in feature_names if f not in known]
        if unknown:
            raise ValueError(f"unknown feature names: {unknown}")
        return list(feature_names)
    return enabled_features(groups_enabled)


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

    out["mom_diff_1_5"] = out["r1"] - out["r5"]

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
    out["gap_rv_ratio"] = out["gap"] / (out["rv5"] + FEAT_EPS)

    return pd.DataFrame(out, index=sub.index)


def build_features(
    df: pd.DataFrame,
    groups_enabled: list[str] | None = None,
    feature_names: list[str] | None = None,
) -> pd.DataFrame:
    """Build the feature matrix aligned to ``df``'s index.

    ``df`` must contain ``symbol, timestamp, open, high, low, close, volume``.
    Computation is grouped per symbol so no value crosses symbols.  The
    returned columns are ``feature_names`` when given, else the resolved
    ``groups_enabled`` groups.  Warmup rows contain NaN; use
    :func:`complete_cases` before training.
    """
    needed = {"symbol", "timestamp", "open", "high", "low", "close", "volume"}
    missing = needed - set(df.columns)
    if missing:
        raise ValueError(f"build_features requires columns {sorted(missing)}")
    wanted = resolve_features(groups_enabled, feature_names)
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


class Winsorizer:
    """Clip columns to quantile bounds fitted on the training fold only.

    Quantiles are computed with ``np.nanquantile`` so NaN rows (warmup) are
    ignored during fitting.  Only columns present in both the config and the
    fitted DataFrame are clipped.
    """

    def __init__(self, lower_q: float = 0.01, upper_q: float = 0.99, columns: list[str] | None = None) -> None:
        self.lower_q = lower_q
        self.upper_q = upper_q
        self.columns = list(columns or [])
        self.lower_: np.ndarray | None = None
        self.upper_: np.ndarray | None = None

    def fit(self, X: pd.DataFrame) -> "Winsorizer":
        cols = [c for c in self.columns if c in X.columns]
        if not cols:
            raise ValueError("no winsorize columns found in data")
        vals = X[cols].to_numpy(dtype="float64")
        self.columns = cols
        self.lower_ = np.nanquantile(vals, self.lower_q, axis=0)
        self.upper_ = np.nanquantile(vals, self.upper_q, axis=0)
        return self

    def transform(self, X: pd.DataFrame) -> pd.DataFrame:
        if self.lower_ is None or self.upper_ is None:
            raise RuntimeError("Winsorizer must be fitted before transform")
        out = X.copy()
        for i, col in enumerate(self.columns):
            if col in out.columns:
                out[col] = out[col].clip(lower=self.lower_[i], upper=self.upper_[i])
        return out

    def state(self) -> dict:
        return {
            "lower_q": self.lower_q,
            "upper_q": self.upper_q,
            "columns": self.columns,
            "lower": self.lower_.tolist() if self.lower_ is not None else None,
            "upper": self.upper_.tolist() if self.upper_ is not None else None,
        }

    @classmethod
    def from_state(cls, state: dict) -> "Winsorizer":
        instance = cls(
            lower_q=state["lower_q"],
            upper_q=state["upper_q"],
            columns=state["columns"],
        )
        instance.lower_ = np.asarray(state["lower"], dtype="float64") if state["lower"] is not None else None
        instance.upper_ = np.asarray(state["upper"], dtype="float64") if state["upper"] is not None else None
        return instance


def rolling_zscore(frame: pd.DataFrame, columns: list[str], window: int = 60) -> pd.DataFrame:
    """Trailing-window z-normalisation; each row uses only rows <= t (causal).

    Applied after feature construction and before ``complete_cases``.  The
    rolling window is evaluated on the feature column itself, which already
    contains only past-derived information; including the current row in the
    normaliser does not leak the target.
    """
    out = frame.copy()
    for col in columns:
        if col not in out.columns:
            continue
        roll = out[col].rolling(window, min_periods=window)
        mean = roll.mean()
        std = roll.std()
        out[col] = (out[col] - mean) / std.replace(0.0, np.nan)
    return out