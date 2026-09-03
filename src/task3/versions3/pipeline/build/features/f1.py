"""F1 own-price multi-horizon state — protocol 03a section 5.8."""

from __future__ import annotations

import numpy as np

from . import f0
from .registry import FeatureContext, FeatureValue, feature_value, nan_value


def _close(context: FeatureContext) -> np.ndarray:
    return context.bars["close"].to_numpy(dtype="float64")


def _daily_rho(context: FeatureContext) -> np.ndarray:
    """Adjusted returns for rows in D_t; no value is constructed for day t."""
    if len(context.daily) < 2:
        return np.empty(0, dtype="float64")
    prices = context.daily["P"].to_numpy(dtype="float64")
    dividends = context.daily["dividend"].to_numpy(dtype="float64")
    unknown = context.daily["xd_unknown"].to_numpy(dtype="bool")
    rho = np.full(len(prices) - 1, np.nan, dtype="float64")
    valid = (
        ~unknown[1:]
        & np.isfinite(prices[1:])
        & np.isfinite(prices[:-1])
        & np.isfinite(dividends[1:])
        & (prices[1:] + dividends[1:] > 0.0)
        & (prices[:-1] > 0.0)
    )
    rho[valid] = np.log(
        (prices[1:][valid] + dividends[1:][valid]) / prices[:-1][valid]
    )
    return rho


def _current_rho(context: FeatureContext) -> float:
    if context.bars.empty or context.daily.empty or context.current_xd_unknown:
        return np.nan
    numerator = float(context.bars.iloc[-1]["close"]) + context.current_dividend
    denominator = float(context.daily.iloc[-1]["P"])
    if not np.isfinite(numerator) or not np.isfinite(denominator):
        return np.nan
    if numerator <= 0.0 or denominator <= 0.0:
        return np.nan
    return float(np.log(numerator / denominator))


def _momentum(context: FeatureContext, days: int) -> FeatureValue:
    rho = _daily_rho(context)
    edge = (
        context.intraday_edge_ts,
        context.daily_edge_ts,
        context.current_ca_edge_ts,
    )
    needed_past = days - 1
    if len(rho) < needed_past:
        return nan_value(*edge)
    values = np.concatenate((rho[-needed_past:], [_current_rho(context)]))
    if bool(np.isnan(values).any()):
        return nan_value(*edge)
    return feature_value(values.sum(), *edge)


def _daily_volatility(context: FeatureContext, days: int) -> FeatureValue:
    rho = _daily_rho(context)
    if len(rho) < days:
        return nan_value(context.daily_edge_ts)
    values = rho[-days:]
    if bool(np.isnan(values).any()):
        return nan_value(context.daily_edge_ts)
    return feature_value(values.std(ddof=1), context.daily_edge_ts)


def _gap_values(context: FeatureContext, days: int) -> np.ndarray | None:
    if len(context.daily) < days:
        return None
    trailing = context.daily.iloc[-days:]
    if bool(trailing["xd_unknown"].any()):
        return None
    prices = trailing["P"].to_numpy(dtype="float64")
    origins = trailing["L"].to_numpy(dtype="float64")
    valid = (
        np.isfinite(prices)
        & np.isfinite(origins)
        & (prices > 0.0)
        & (origins > 0.0)
    )
    if not bool(valid.all()):
        return None
    return np.log(prices / origins)


def f1_ret_1b(context: FeatureContext) -> FeatureValue:
    """One-bar log return ending at the forecast origin."""
    close = _close(context)
    if len(close) < 2 or bool((close[-2:] <= 0.0).any()):
        return nan_value(context.intraday_edge_ts)
    return feature_value(np.log(close[-1] / close[-2]), context.intraday_edge_ts)


def f1_ret_6b(context: FeatureContext) -> FeatureValue:
    """Six-bar log return ending at the forecast origin."""
    close = _close(context)
    if len(close) < 7 or close[-1] <= 0.0 or close[-7] <= 0.0:
        return nan_value(context.intraday_edge_ts)
    return feature_value(np.log(close[-1] / close[-7]), context.intraday_edge_ts)


def f1_ret_12b(context: FeatureContext) -> FeatureValue:
    """Twelve-bar log return ending at the forecast origin."""
    close = _close(context)
    if len(close) < 13 or close[-1] <= 0.0 or close[-13] <= 0.0:
        return nan_value(context.intraday_edge_ts)
    return feature_value(np.log(close[-1] / close[-13]), context.intraday_edge_ts)


def f1_slope_12b(context: FeatureContext) -> FeatureValue:
    """OLS slope of the final 12 log closes against bar index."""
    close = _close(context)
    window = close[-12:]
    if (
        len(close) < 12
        or not bool(np.isfinite(window).all())
        or bool((window <= 0.0).any())
    ):
        return nan_value(context.intraday_edge_ts)
    slope = np.polyfit(np.arange(12, dtype="float64"), np.log(window), 1)[0]
    return feature_value(slope, context.intraday_edge_ts)


def f1_trend_r2_12b(context: FeatureContext) -> FeatureValue:
    """R-squared of the final 12 log closes around their OLS trend."""
    close = _close(context)
    window = close[-12:]
    if (
        len(close) < 12
        or not bool(np.isfinite(window).all())
        or bool((window <= 0.0).any())
    ):
        return nan_value(context.intraday_edge_ts)
    x = np.arange(12, dtype="float64")
    y = np.log(window)
    slope, intercept = np.polyfit(x, y, 1)
    residual = np.square(y - (intercept + slope * x)).sum()
    total = np.square(y - y.mean()).sum()
    value = np.nan if total == 0.0 else 1.0 - residual / total
    return feature_value(value, context.intraday_edge_ts)


def f1_loc_day(context: FeatureContext) -> FeatureValue:
    """Location of ``L_t`` within the visible intraday high-low range."""
    if context.bars.empty:
        return nan_value(context.intraday_edge_ts)
    high = context.bars["high"].to_numpy(dtype="float64")
    low = context.bars["low"].to_numpy(dtype="float64")
    span = high.max() - low.min()
    value = np.nan if span == 0.0 else (float(context.bars.iloc[-1]["close"]) - low.min()) / span
    return feature_value(value, context.intraday_edge_ts)


def f1_z_12b(context: FeatureContext) -> FeatureValue:
    """Z-score of ``L_t`` against the final 12 closes."""
    close = _close(context)
    if len(close) < 12:
        return nan_value(context.intraday_edge_ts)
    window = close[-12:]
    scale = window.std(ddof=1)
    value = np.nan if scale == 0.0 else (close[-1] - window.mean()) / scale
    return feature_value(value, context.intraday_edge_ts)


def f1_rv_6b(context: FeatureContext) -> FeatureValue:
    """Root-mean-square return over the final six bars."""
    close = _close(context)
    if len(close) < 7 or bool((close[-7:] <= 0.0).any()):
        return nan_value(context.intraday_edge_ts)
    returns = np.diff(np.log(close[-7:]))
    return feature_value(
        np.sqrt(np.square(returns).sum() / 6.0), context.intraday_edge_ts
    )


def f1_rv_ratio(context: FeatureContext) -> FeatureValue:
    """Final-six-bar volatility divided by visible-day volatility."""
    short = f1_rv_6b(context)
    full = f0.f0_rv_intraday(context)
    if np.isnan(short.value) or np.isnan(full.value) or full.value == 0.0:
        return nan_value(short.edge_ts, full.edge_ts)
    return feature_value(short.value / full.value, short.edge_ts, full.edge_ts)


def f1_dret_5d(context: FeatureContext) -> FeatureValue:
    """Five-day adjusted momentum ending at partial-day ``L_t``."""
    return _momentum(context, 5)


def f1_dret_22d(context: FeatureContext) -> FeatureValue:
    """Twenty-two-day adjusted momentum ending at partial-day ``L_t``."""
    return _momentum(context, 22)


def f1_dret_60d(context: FeatureContext) -> FeatureValue:
    """Sixty-day adjusted momentum ending at partial-day ``L_t``."""
    return _momentum(context, 60)


def f1_dvol_5d(context: FeatureContext) -> FeatureValue:
    """Sample standard deviation of the final five completed daily returns."""
    return _daily_volatility(context, 5)


def f1_dvol_22d(context: FeatureContext) -> FeatureValue:
    """Sample standard deviation of the final 22 completed daily returns."""
    return _daily_volatility(context, 22)


def f1_dvol_ratio(context: FeatureContext) -> FeatureValue:
    """Five-day completed volatility divided by 22-day volatility."""
    short = f1_dvol_5d(context)
    long = f1_dvol_22d(context)
    if np.isnan(short.value) or np.isnan(long.value) or long.value == 0.0:
        return nan_value(short.edge_ts, long.edge_ts)
    return feature_value(short.value / long.value, short.edge_ts, long.edge_ts)


def f1_dloc_22d(context: FeatureContext) -> FeatureValue:
    """Location of adjusted partial-day log price within its 22-day path."""
    rho = _daily_rho(context)
    edge = (
        context.intraday_edge_ts,
        context.daily_edge_ts,
        context.current_ca_edge_ts,
    )
    if len(context.daily) < 21 or len(rho) < 20:
        return nan_value(*edge)
    if context.current_xd_unknown or bool(
        context.daily.iloc[-21:]["xd_unknown"].any()
    ):
        return nan_value(*edge)
    values = np.concatenate((rho[-20:], [_current_rho(context)]))
    if bool(np.isnan(values).any()):
        return nan_value(*edge)
    levels = np.concatenate(([0.0], np.cumsum(values)))
    span = levels.max() - levels.min()
    value = np.nan if span == 0.0 else (levels[-1] - levels.min()) / span
    return feature_value(value, *edge)


def f1_parkinson_5d(context: FeatureContext) -> FeatureValue:
    """Five-day Parkinson range-volatility estimator on completed days."""
    if len(context.daily) < 5:
        return nan_value(context.daily_edge_ts)
    trailing = context.daily.iloc[-5:]
    if bool(trailing["xd_unknown"].any()):
        return nan_value(context.daily_edge_ts)
    high = trailing["H"].to_numpy(dtype="float64")
    low = trailing["Lo"].to_numpy(dtype="float64")
    if bool((high <= 0.0).any()) or bool((low <= 0.0).any()):
        return nan_value(context.daily_edge_ts)
    value = np.sqrt(
        np.square(np.log(high / low)).sum() / (4.0 * np.log(2.0) * 5.0)
    )
    return feature_value(value, context.daily_edge_ts)


def f1_dhl_1d(context: FeatureContext) -> FeatureValue:
    """Previous day's cutoff-consistent range scaled by official close."""
    if context.daily.empty or bool(context.daily.iloc[-1]["xd_unknown"]):
        return nan_value(context.daily_edge_ts)
    previous = context.daily.iloc[-1]
    close = float(previous["P"])
    value = np.nan if close <= 0.0 else (float(previous["H"]) - float(previous["Lo"])) / close
    return feature_value(value, context.daily_edge_ts)


def f1_gap_lag1(context: FeatureContext) -> FeatureValue:
    """Previous completed closing gap ``log(P[t-1]/L[t-1])``."""
    gaps = _gap_values(context, 1)
    value = np.nan if gaps is None else gaps[-1]
    return feature_value(value, context.daily_edge_ts)


def f1_gap_ma5(context: FeatureContext) -> FeatureValue:
    """Mean closing gap over the final five completed days."""
    gaps = _gap_values(context, 5)
    value = np.nan if gaps is None else gaps.mean()
    return feature_value(value, context.daily_edge_ts)


def f1_gap_sd22(context: FeatureContext) -> FeatureValue:
    """Sample standard deviation of the final 22 completed closing gaps."""
    gaps = _gap_values(context, 22)
    value = np.nan if gaps is None else gaps.std(ddof=1)
    return feature_value(value, context.daily_edge_ts)
