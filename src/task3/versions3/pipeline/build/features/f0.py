"""F0 core controls — protocol 03a section 5.6."""

from __future__ import annotations

import numpy as np

from .registry import FeatureContext, FeatureValue, feature_value, nan_value


def _opening_row(context: FeatureContext):
    core = context.bars.loc[
        context.bars["session"].isin(("morning", "afternoon"))
    ]
    return None if core.empty else core.iloc[0]


def _log_ratio(numerator: float, denominator: float) -> float:
    if not np.isfinite(numerator) or not np.isfinite(denominator):
        return np.nan
    if numerator <= 0.0 or denominator <= 0.0:
        return np.nan
    return float(np.log(numerator / denominator))


def f0_ret_prev_open(context: FeatureContext) -> FeatureValue:
    """Total-return-adjusted overnight move, ``log((O+div_t)/P[t-1])``."""
    opening = _opening_row(context)
    edges = (context.daily_edge_ts, context.current_ca_edge_ts)
    if opening is None or context.daily.empty:
        return nan_value(context.intraday_edge_ts, *edges)
    edge = opening["timestamp"]
    if context.current_xd_unknown:
        return nan_value(edge, *edges)
    value = _log_ratio(
        float(opening["open"]) + context.current_dividend,
        float(context.daily.iloc[-1]["P"]),
    )
    return feature_value(value, edge, *edges)


def f0_ret_open_L(context: FeatureContext) -> FeatureValue:
    """Intraday return from the first regular-session open to ``L_t``."""
    opening = _opening_row(context)
    if opening is None or context.bars.empty:
        return nan_value(context.intraday_edge_ts)
    value = _log_ratio(
        float(context.bars.iloc[-1]["close"]), float(opening["open"])
    )
    return feature_value(value, context.intraday_edge_ts)


def f0_ret_30m(context: FeatureContext) -> FeatureValue:
    """Three-bar return ending at the forecast origin."""
    if len(context.bars) < 4:
        return nan_value(context.intraday_edge_ts)
    close = context.bars["close"].to_numpy(dtype="float64")
    return feature_value(
        _log_ratio(close[-1], close[-4]), context.intraday_edge_ts
    )


def f0_range_intraday(context: FeatureContext) -> FeatureValue:
    """Visible intraday high-low range scaled by ``L_t``."""
    if context.bars.empty:
        return nan_value(context.intraday_edge_ts)
    high = context.bars["high"].to_numpy(dtype="float64")
    low = context.bars["low"].to_numpy(dtype="float64")
    close = float(context.bars.iloc[-1]["close"])
    value = np.nan if close <= 0.0 else (high.max() - low.min()) / close
    return feature_value(value, context.intraday_edge_ts)


def f0_rv_intraday(context: FeatureContext) -> FeatureValue:
    """Visible-day realized volatility normalized by ``sqrt(n_t)``."""
    if len(context.bars) < 2:
        return nan_value(context.intraday_edge_ts)
    close = context.bars["close"].to_numpy(dtype="float64")
    if bool((close <= 0.0).any()):
        return nan_value(context.intraday_edge_ts)
    returns = np.diff(np.log(close))
    value = np.sqrt(np.square(returns).sum()) / np.sqrt(len(close))
    return feature_value(value, context.intraday_edge_ts)
