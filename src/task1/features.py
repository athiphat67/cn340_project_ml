"""Leakage-safe features for the approved daily Task 1 release."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from .contracts import FeatureSettings


@dataclass(frozen=True)
class FeatureSet:
    """A modeling frame plus its explicit feature-column contract."""

    frame: pd.DataFrame
    feature_columns: tuple[str, ...]
    dropped_warmup_rows: int


def _safe_divide(numerator: pd.Series, denominator: pd.Series) -> pd.Series:
    result = numerator / denominator.replace(0, np.nan)
    return result.replace([np.inf, -np.inf], np.nan)


def _symbol_features(
    group: pd.DataFrame, settings: FeatureSettings
) -> pd.DataFrame:
    """Build date-t features using only completed rows dated before date t."""

    group = group.sort_values("trade_date", kind="stable")
    numeric = {
        column: pd.to_numeric(group[column], errors="raise").astype(float)
        for column in ("open", "high", "low", "close", "volume")
    }
    open_price = numeric["open"]
    high = numeric["high"]
    low = numeric["low"]
    close = numeric["close"]
    volume = numeric["volume"]

    prior_open = open_price.shift(1)
    prior_high = high.shift(1)
    prior_low = low.shift(1)
    prior_close = close.shift(1)
    prior_volume = volume.shift(1)
    prior_return = close.pct_change(fill_method=None).shift(1)

    features = pd.DataFrame(index=group.index)
    features["previous_close"] = prior_close
    features["previous_range_pct"] = _safe_divide(
        prior_high - prior_low, prior_close
    )
    features["previous_body_pct"] = _safe_divide(
        prior_close - prior_open, prior_open
    )
    features["previous_close_location"] = _safe_divide(
        prior_close - prior_low, prior_high - prior_low
    ).fillna(0.5)
    features["previous_log_volume"] = np.log1p(prior_volume)

    for lag in settings.return_lags:
        features[f"return_{lag}d"] = _safe_divide(
            close.shift(1), close.shift(lag + 1)
        ) - 1.0

    for window in settings.rolling_windows:
        prior_close_window = close.shift(1).rolling(window, min_periods=window)
        prior_return_window = prior_return.rolling(window, min_periods=window)
        prior_volume_window = volume.shift(1).rolling(window, min_periods=window)
        features[f"close_vs_sma_{window}"] = _safe_divide(
            prior_close, prior_close_window.mean()
        ) - 1.0
        features[f"return_mean_{window}"] = prior_return_window.mean()
        features[f"volatility_{window}"] = prior_return_window.std(ddof=1)
        features[f"volume_ratio_{window}"] = _safe_divide(
            prior_volume, prior_volume_window.mean()
        )

    return features


def build_daily_features(
    frame: pd.DataFrame, settings: FeatureSettings
) -> FeatureSet:
    """Build daily features while enforcing a one-complete-row minimum lag."""

    required = {"symbol", "trade_date", "open", "high", "low", "close", "volume", "target"}
    missing = sorted(required - set(frame.columns))
    if missing:
        raise ValueError(f"Cannot build Task 1 features; missing columns: {missing}")

    feature_parts = [
        _symbol_features(group, settings)
        for _, group in frame.groupby("symbol", sort=False)
    ]
    feature_frame = pd.concat(feature_parts).sort_index()
    feature_columns = tuple(feature_frame.columns)

    metadata = frame[["symbol", "trade_date", "target"]].copy()
    combined = pd.concat([metadata, feature_frame], axis=1)
    before = len(combined)
    combined = combined.dropna(subset=[*feature_columns, "target"]).copy()
    combined = combined.sort_values(["symbol", "trade_date"], kind="stable").reset_index(
        drop=True
    )

    matrix = combined.loc[:, feature_columns].to_numpy(dtype=float)
    if not np.isfinite(matrix).all():
        raise ValueError("Feature matrix contains non-finite values")
    if set(combined["target"].unique()) - {0, 1}:
        raise ValueError("Task 1 target must contain only classes 0 and 1")

    return FeatureSet(
        frame=combined,
        feature_columns=feature_columns,
        dropped_warmup_rows=before - len(combined),
    )
