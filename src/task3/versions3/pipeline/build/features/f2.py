"""F2 causal BBL/KTB peer features (protocol 03a section 5.9)."""

from __future__ import annotations

import numpy as np
import pandas as pd

from .registry import FeatureContext, FeatureValue, feature_value, nan_value

PEERS: tuple[str, ...] = ("BBL", "KTB")


def _valid_log_ratio(numerator: float, denominator: float) -> float:
    values = np.asarray([numerator, denominator], dtype="float64")
    if not np.isfinite(values).all() or bool((values <= 0.0).any()):
        return float("nan")
    return float(np.log(values[0] / values[1]))


def _current(context: FeatureContext) -> tuple[np.ndarray, list[pd.Timestamp]]:
    returns: list[float] = []
    edges: list[pd.Timestamp] = []
    for peer in PEERS:
        bars = context.peer_bars.get(peer)
        if bars is None or bars.empty:
            continue
        value = _valid_log_ratio(float(bars.iloc[-1]["close"]), float(bars.iloc[0]["open"]))
        if np.isfinite(value):
            returns.append(value)
            edges.append(pd.Timestamp(bars.iloc[-1]["bar_end"]))
    return np.asarray(returns, dtype="float64"), edges


def _peer_dret(context: FeatureContext, days: int) -> FeatureValue:
    values: list[float] = []
    edges: list[pd.Timestamp] = [context.intraday_edge_ts]
    for peer in PEERS:
        bars = context.peer_bars.get(peer)
        daily = context.peer_daily.get(peer)
        if bars is None or bars.empty or daily is None or len(daily) < days:
            continue
        value = _valid_log_ratio(
            float(bars.iloc[-1]["close"]), float(daily.iloc[-days]["L"])
        )
        if np.isfinite(value):
            values.append(value)
            edges.extend(
                [
                    pd.Timestamp(bars.iloc[-1]["bar_end"]),
                    pd.Timestamp(daily.iloc[-days]["feature_edge_ts"]),
                ]
            )
    if not values:
        return nan_value(*edges)
    return feature_value(float(np.mean(values)), *edges)


def _beta_corr(context: FeatureContext) -> tuple[float, float, list[pd.Timestamp]]:
    if len(context.daily) < 61:
        return float("nan"), float("nan"), [context.daily_edge_ts]
    own_l = context.daily["L"].to_numpy(dtype="float64")[-61:]
    if not np.isfinite(own_l).all() or bool((own_l <= 0.0).any()):
        return float("nan"), float("nan"), [context.daily_edge_ts]
    own = np.diff(np.log(own_l))
    peer_returns: list[np.ndarray] = []
    edges: list[pd.Timestamp] = [context.daily_edge_ts]
    for peer in PEERS:
        daily = context.peer_daily.get(peer)
        if daily is None or len(daily) < 61:
            peer_returns.append(np.full(60, np.nan, dtype="float64"))
            continue
        local = daily.iloc[-61:]
        levels = local["L"].to_numpy(dtype="float64")
        valid = np.isfinite(levels[1:]) & np.isfinite(levels[:-1]) & (levels[1:] > 0.0) & (
            levels[:-1] > 0.0
        )
        returns = np.full(60, np.nan, dtype="float64")
        returns[valid] = np.log(levels[1:][valid] / levels[:-1][valid])
        peer_returns.append(returns)
        edges.append(pd.Timestamp(local.iloc[-1]["feature_edge_ts"]))
    stacked = np.vstack(peer_returns)
    available = np.isfinite(stacked)
    counts = available.sum(axis=0)
    peer = np.full(60, np.nan, dtype="float64")
    has_peer = counts > 0
    peer[has_peer] = np.nansum(stacked[:, has_peer], axis=0) / counts[has_peer]
    if (
        len(own) != 60
        or not np.isfinite(own).all()
        or not np.isfinite(peer).all()
        or float(np.var(peer, ddof=1)) == 0.0
        or float(np.std(own, ddof=1)) == 0.0
    ):
        return float("nan"), float("nan"), edges
    beta = float(np.cov(own, peer, ddof=1)[0, 1] / np.var(peer, ddof=1))
    corr = float(np.corrcoef(own, peer)[0, 1])
    return beta, corr, edges


def f2_peer_ret_intraday(context: FeatureContext) -> FeatureValue:
    values, edges = _current(context)
    if not len(values):
        return nan_value(context.intraday_edge_ts)
    return feature_value(float(values.mean()), *edges)


def f2_peer_dret_5d(context: FeatureContext) -> FeatureValue:
    return _peer_dret(context, 5)


def f2_peer_dret_22d(context: FeatureContext) -> FeatureValue:
    return _peer_dret(context, 22)


def f2_rel_ret_intraday(context: FeatureContext) -> FeatureValue:
    peer = f2_peer_ret_intraday(context)
    if not np.isfinite(peer.value) or context.bars.empty:
        return nan_value(context.intraday_edge_ts, peer.edge_ts)
    own = _valid_log_ratio(
        float(context.bars.iloc[-1]["close"]), float(context.bars.iloc[0]["open"])
    )
    return feature_value(own - peer.value, context.intraday_edge_ts, peer.edge_ts)


def f2_peer_disp(context: FeatureContext) -> FeatureValue:
    values, edges = _current(context)
    if len(values) < 2:
        return nan_value(context.intraday_edge_ts, *edges)
    return feature_value(float(values.std(ddof=1)), *edges)


def f2_beta_60d(context: FeatureContext) -> FeatureValue:
    beta, _, edges = _beta_corr(context)
    return feature_value(beta, *edges)


def f2_corr_60d(context: FeatureContext) -> FeatureValue:
    _, corr, edges = _beta_corr(context)
    return feature_value(corr, *edges)


def f2_resid_intraday(context: FeatureContext) -> FeatureValue:
    peer = f2_peer_ret_intraday(context)
    beta = f2_beta_60d(context)
    if not np.isfinite(peer.value) or not np.isfinite(beta.value) or context.bars.empty:
        return nan_value(context.intraday_edge_ts, peer.edge_ts, beta.edge_ts)
    own = _valid_log_ratio(
        float(context.bars.iloc[-1]["close"]), float(context.bars.iloc[0]["open"])
    )
    return feature_value(
        own - beta.value * peer.value,
        context.intraday_edge_ts,
        peer.edge_ts,
        beta.edge_ts,
    )
