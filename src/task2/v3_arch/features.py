"""Feature construction for the v3 30-minute architecture.

Zone discipline (leakage-safe):
- The label is the canonical 16:00 bar (16:00-16:30) whose close equals the SET
  daily close. It is never a feature.
- The feature cutoff is 16:00; features may use only bars up to and including the
  15:30 canonical bar (price known by 16:00) plus the day's VWAP over those bars.
- Per trading day we synthesise a "cutoff OHLCV" frame using only cutoff-visible
  information and recompute the 13 grouped v2 features on that daily series, then
  append the two v3 Zone-B features ``r_open_to_cutoff`` and ``vwap_drift``.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from . import session

GROUP_FEATURES: dict[str, list[str]] = {
    "momentum": ["r1", "r2", "r5", "r20", "mom_diff_1_5"],
    "trend": ["dist_sma20"],
    "oscillator": ["rsi14"],
    "volatility": ["rv5"],
    "volume": ["vol_z20", "vol_trend5"],
    "gap": ["gap", "gap_atr", "gap_rv_ratio"],
}
V3_FEATURE_ORDER = (
    [name for group in GROUP_FEATURES.values() for name in group]
    + ["r_open_to_cutoff", "vwap_drift"]
)
FEAT_EPS = 1e-8
RSI_PERIOD = 14
ATR_PERIOD = 14
MOMENTUM_LAGS = [1, 2, 5, 20]

CUTOFF_INDEX = session.afternoon_index(session.CUTOFF_TIME) + len(session.MORNING_BAR_TIMES)
# Canonical bar times usable as features: every bar up to (not including) the label bar.
FEATURE_BAR_TIMES = session.BAR_TIMES[:CUTOFF_INDEX]  # bars 09:30..15:30
LABEL_BAR_TIME = session.CUTOFF_TIME


def enabled_features() -> list[str]:
    return list(V3_FEATURE_ORDER)


def _minute_of_day(ts: pd.Series) -> pd.Series:
    return ts.dt.hour * 60 + ts.dt.minute


def build_cutoff_daily(df: pd.DataFrame) -> pd.DataFrame:
    """Synthesise one row per (symbol, day) of cutoff-visible OHLCV + cumulative VWAP.

    Uses only FEATURE_BAR_TIMES (09:30..15:30). Aggregate open = first bar's open,
    close = last bar's (15:30) close, high = max high, low = min low, volume = sum
    volume, plus a cumulative VWAP over those bars. ``trade_date`` and ``symbol``
    are carried along. The 16:00 label bar and any later bar are excluded.
    """
    needed = {"symbol", "trade_date", "timestamp", "open", "high", "low", "close", "volume"}
    missing = needed - set(df.columns)
    if missing:
        raise ValueError(f"build_cutoff_daily requires columns {sorted(missing)}")

    feature_minutes = {session.bar_time_to_minutes(t) for t in FEATURE_BAR_TIMES}
    feats = df[_minute_of_day(df["timestamp"]).isin(feature_minutes)].copy()
    feats = feats.sort_values(["symbol", "trade_date", "timestamp"], kind="stable")
    feats["_price_bias"] = feats.apply(
        lambda r: 0.5 * (r["high"] + r["low"]), axis=1
    )
    g = feats.groupby(["symbol", "trade_date"], sort=True)
    daily = g.agg(
        open=("open", "first"),
        close=("close", "last"),
        high=("high", "max"),
        low=("low", "min"),
        volume=("volume", "sum"),
    )
    vwap = (feats["_price_bias"] * feats["volume"]).groupby(
        [feats["symbol"], feats["trade_date"]], sort=True
    ).sum() / feats["volume"].groupby([feats["symbol"], feats["trade_date"]], sort=True).sum()
    daily["vwap"] = vwap
    daily = daily.reset_index()
    return daily[["symbol", "trade_date", "open", "high", "low", "close", "volume", "vwap"]]


def build_cutoff_label(df: pd.DataFrame) -> pd.DataFrame:
    """Extract the daily SET close from the canonical 16:00 label bar."""
    label = df[_minute_of_day(df["timestamp"]) == session.bar_time_to_minutes(session.CUTOFF_TIME)]
    label = label[["symbol", "trade_date", "close"]].rename(columns={"close": "label_close"})
    label = label.groupby(["symbol", "trade_date"], sort=True).last().reset_index()
    return label


def _wilder_rsi(close: pd.Series, period: int = RSI_PERIOD) -> pd.Series:
    delta = close.diff()
    gain = delta.clip(lower=0.0)
    loss = (-delta).clip(lower=0.0)
    avg_gain = gain.ewm(alpha=1.0 / period, adjust=False, min_periods=period).mean()
    avg_loss = loss.ewm(alpha=1.0 / period, adjust=False, min_periods=period).mean()
    rs = avg_gain / avg_loss.replace(0.0, np.nan)
    rsi = 100.0 - 100.0 / (1.0 + rs)
    rsi = rsi.fillna(50.0)
    rsi[(avg_loss == 0.0) & (avg_gain > 0)] = 100.0
    return rsi


def _atr_pct(high: pd.Series, low: pd.Series, close: pd.Series, period: int = ATR_PERIOD) -> pd.Series:
    prev_close = close.shift(1)
    tr = pd.concat([high - low, (high - prev_close).abs(), (low - prev_close).abs()], axis=1).max(axis=1)
    atr = tr.ewm(alpha=1.0 / period, adjust=False, min_periods=period).mean()
    return atr / close


def _symbol_features(daily: pd.DataFrame) -> pd.DataFrame:
    close = daily["close"].astype("float64")
    open_ = daily["open"].astype("float64")
    high = daily["high"].astype("float64")
    low = daily["low"].astype("float64")
    volume = daily["volume"].astype("float64")
    vwap = daily["vwap"].astype("float64")

    out: dict[str, pd.Series] = {}
    close_shift1 = close.shift(1)
    for k in MOMENTUM_LAGS:
        out[f"r{k}"] = close.shift(k) / close.shift(k + 1) - 1.0

    sma20 = close.rolling(20).mean()
    out["dist_sma20"] = (close / sma20 - 1.0).shift(1)
    out["rsi14"] = _wilder_rsi(close).shift(1)
    out["rv5"] = (close / close_shift1 - 1.0).rolling(5).std().shift(1)
    out["mom_diff_1_5"] = out["r1"] - out["r5"]

    vol_ma20 = volume.rolling(20).mean()
    vol_sd20 = volume.rolling(20).std()
    out["vol_z20"] = ((volume - vol_ma20) / vol_sd20).shift(1)

    log_volume = np.log1p(volume)
    out["vol_trend5"] = (log_volume.rolling(5).mean() - log_volume.rolling(20).mean()).shift(1)

    out["gap"] = open_ / close_shift1 - 1.0
    out["r_open_to_cutoff"] = close / open_ - 1.0
    out["vwap_drift"] = close / vwap.replace(0.0, np.nan) - 1.0

    atr_pct_prev = _atr_pct(high, low, close).shift(1)
    out["gap_atr"] = out["gap"] / atr_pct_prev.replace(0.0, np.nan)
    rv5 = out["rv5"]
    out["gap_rv_ratio"] = out["gap"] / (rv5 + FEAT_EPS)

    return pd.DataFrame(out, index=daily.index)


def build_features(daily: pd.DataFrame) -> pd.DataFrame:
    """Build the v3 feature matrix aligned to ``daily``'s index."""
    if set(daily.columns) < {"symbol", "open", "high", "low", "close", "volume", "vwap"}:
        raise ValueError("build_features requires a cutoff daily frame")
    parts = [_symbol_features(group) for _, group in daily.groupby("symbol", sort=False)]
    matrix = pd.concat(parts, axis=0).reindex(daily.index) if parts else pd.DataFrame(index=daily.index)
    ordered = matrix[enabled_features()].astype("float64")
    ordered.name = "features"
    return ordered