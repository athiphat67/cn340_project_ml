"""F0C calendar, session and quality controls — protocol 03a section 5.7."""

from __future__ import annotations

import numpy as np

from .registry import FeatureContext, FeatureValue, feature_value, nan_value


def f0c_dow_sin(context: FeatureContext) -> FeatureValue:
    """Cyclic sine encoding of the trading weekday."""
    dow = context.trade_date.weekday()
    return feature_value(np.sin(2.0 * np.pi * dow / 5.0), context.day_edge_ts)


def f0c_dow_cos(context: FeatureContext) -> FeatureValue:
    """Cyclic cosine encoding paired with :func:`f0c_dow_sin`."""
    dow = context.trade_date.weekday()
    return feature_value(np.cos(2.0 * np.pi * dow / 5.0), context.day_edge_ts)


def f0c_n_bars(context: FeatureContext) -> FeatureValue:
    """Number of bars actually visible at the cutoff."""
    return feature_value(float(len(context.bars)), context.intraday_edge_ts)


def f0c_L_lag_bars(context: FeatureContext) -> FeatureValue:
    """Number of registered 10-minute slots by which ``L_t`` is stale."""
    if context.L_lag_bars is None:
        return nan_value(context.intraday_edge_ts)
    return feature_value(float(context.L_lag_bars), context.intraday_edge_ts)


def f0c_is_xd(context: FeatureContext) -> FeatureValue:
    """Whether the current trading date is an XD date."""
    return feature_value(float(context.current_is_xd), context.current_ca_edge_ts)


def f0c_ca_window_open(context: FeatureContext) -> FeatureValue:
    """Whether any XD amount is unknown in the trailing 61-day CA window."""
    historical = context.daily.iloc[-60:]["xd_unknown"]
    value = bool(context.current_xd_unknown) or bool(historical.any())
    return feature_value(
        float(value), context.daily_edge_ts, context.current_ca_edge_ts
    )
