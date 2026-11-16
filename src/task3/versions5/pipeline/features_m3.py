"""Point-in-time builders for the approved Task 3 v5.2 M3 feature families."""

from __future__ import annotations

from datetime import date, time

import numpy as np
import pandas as pd


FAMILY_FEATURES = {
    "F1_MOMENTUM_REVERSAL": (
        "opening30_return",
        "last30m_return",
        "close_position_20d",
        "cutoff_position_in_session_range",
    ),
    "F2_VOLATILITY_STRUCTURE": (
        "rv_ratio_20d",
        "late_vol_share",
        "session_move_z",
    ),
    "F3_ACTIVITY_MICROSTRUCTURE": (
        "price_signed_tick_volume_imbalance",
        "zero_tick_share",
        "origin_staleness_minutes",
    ),
}

ALL_M3_FEATURES = tuple(
    feature for family in FAMILY_FEATURES.values() for feature in family
)


def _clock_seconds(values: pd.Series) -> pd.Series:
    return values.dt.hour * 3600 + values.dt.minute * 60 + values.dt.second


def _window_volatility(close_window: pd.Series) -> float:
    returns = np.diff(np.log(close_window.to_numpy(dtype=np.float64)))
    return float(np.std(returns, ddof=1)) if len(returns) > 1 else np.nan


def _position(value: float, low: float, high: float) -> float:
    return 0.5 if high == low else (value - low) / (high - low)


def _eligible_bars(
    intraday: pd.DataFrame, *, symbol: str, cutoff: time
) -> pd.DataFrame:
    bars = intraday.loc[intraday["symbol"] == symbol].copy()
    bars["timestamp"] = pd.to_datetime(bars["timestamp"])
    bars["bar_end"] = pd.to_datetime(bars["bar_end"])
    bars["_seconds"] = _clock_seconds(bars["bar_end"])
    cutoff_seconds = cutoff.hour * 3600 + cutoff.minute * 60 + cutoff.second
    mask = bars["is_complete"].astype(bool) & (bars["_seconds"] <= cutoff_seconds)
    if "is_set_trading_window" in bars.columns:
        mask &= bars["is_set_trading_window"].astype(bool)
    bars = bars.loc[mask].sort_values(["trade_date", "timestamp"]).reset_index(drop=True)
    if "session" in bars.columns:
        session = bars["session"].astype(str)
        bars["_continuous_session"] = session.where(
            session.isin(["morning", "afternoon"]),
            np.where(bars["_seconds"] <= 12 * 3600 + 30 * 60, "morning", "afternoon"),
        )
    else:
        bars["_continuous_session"] = np.where(
            bars["_seconds"] <= 12 * 3600 + 30 * 60, "morning", "afternoon"
        )
    return bars


def _intraday_features(bars: pd.DataFrame, *, cutoff: time) -> pd.DataFrame:
    cutoff_seconds = cutoff.hour * 3600 + cutoff.minute * 60 + cutoff.second
    late_start_seconds = 15 * 3600 + 30 * 60
    last30_anchor_seconds = 15 * 3600 + 29 * 60
    rows: list[dict[str, float | date]] = []

    for trade_date, group in bars.groupby("trade_date", sort=True):
        group = group.copy()
        closes = group["close"].astype(float)
        lows = group["low"].astype(float)
        highs = group["high"].astype(float)
        cutoff_price = float(closes.iloc[-1])
        opening_price = float(group.iloc[0]["open"])

        opening_end = group["timestamp"].iloc[0] + pd.Timedelta(minutes=30)
        opening_window = group.loc[group["bar_end"] <= opening_end]
        last30_anchor = group.loc[group["_seconds"] <= last30_anchor_seconds]

        log_price = np.log(closes)
        within_session_return = log_price.groupby(group["_continuous_session"]).diff()
        squared_return = np.square(within_session_return)
        realized_variation = float(squared_return.sum(skipna=True))
        realized_scale = float(np.sqrt(realized_variation))
        late_variation = float(
            squared_return.loc[
                (group["_seconds"] >= late_start_seconds)
                & (group["_seconds"] <= cutoff_seconds)
            ].sum(skipna=True)
        )

        price_sign = np.sign(within_session_return).fillna(0.0)
        tick_volume = group["tick_volume"].astype(float)
        total_tick_volume = float(tick_volume.sum())
        valid_moves = within_session_return.notna()
        zero_tick_share = (
            float((within_session_return.loc[valid_moves] == 0.0).mean())
            if valid_moves.any()
            else np.nan
        )

        rows.append(
            {
                "trade_date": trade_date,
                "opening30_return": (
                    float(opening_window["close"].iloc[-1]) / opening_price - 1.0
                    if len(opening_window)
                    else np.nan
                ),
                "last30m_return": (
                    cutoff_price / float(last30_anchor["close"].iloc[-1]) - 1.0
                    if len(last30_anchor)
                    else np.nan
                ),
                "cutoff_position_in_session_range": _position(
                    cutoff_price, float(lows.min()), float(highs.max())
                ),
                "session_realized_variation": realized_variation,
                "late_vol_share": (
                    late_variation / realized_variation if realized_variation > 0 else np.nan
                ),
                "session_move_z": (
                    (cutoff_price / opening_price - 1.0) / realized_scale
                    if realized_scale > 0
                    else np.nan
                ),
                "price_signed_tick_volume_imbalance": (
                    float((tick_volume * price_sign).sum()) / total_tick_volume
                    if total_tick_volume > 0
                    else np.nan
                ),
                "zero_tick_share": zero_tick_share,
                "origin_staleness_minutes": float(
                    (cutoff_seconds - int(group["_seconds"].iloc[-1])) / 60.0
                ),
            }
        )
    return pd.DataFrame(rows)


def build_m3_feature_families(
    intraday: pd.DataFrame,
    daily: pd.DataFrame,
    *,
    symbol: str,
    cutoff: time,
    dates: list[date],
) -> dict[str, pd.DataFrame]:
    """Build the three approved families aligned to the frozen population dates.

    Same-day official daily values are never used. Daily features shift the official
    close before rolling; every intraday transform filters on ``bar_end <= cutoff``.
    """
    bars = _eligible_bars(intraday, symbol=symbol, cutoff=cutoff)
    intraday_features = _intraday_features(bars, cutoff=cutoff).set_index("trade_date")

    official = daily.loc[daily["symbol"] == symbol, ["trade_date", "close"]].copy()
    official = official.sort_values("trade_date").set_index("trade_date")
    close = official["close"].astype(float)
    prior_close = close.shift(1)
    prior_low = prior_close.rolling(window=20, min_periods=20).min()
    prior_high = prior_close.rolling(window=20, min_periods=20).max()
    close_position = pd.Series(
        np.where(prior_high == prior_low, 0.5, (prior_close - prior_low) / (prior_high - prior_low)),
        index=official.index,
        name="close_position_20d",
    )
    volatility_20d = prior_close.rolling(window=20, min_periods=20).apply(
        _window_volatility, raw=False
    )

    combined = intraday_features.join(close_position, how="left").join(
        volatility_20d.rename("volatility_20d"), how="left"
    )
    combined["rv_ratio_20d"] = (
        np.sqrt(combined["session_realized_variation"]) / combined["volatility_20d"]
    )
    combined = combined.reindex(dates)

    return {
        family: combined.loc[:, list(features)].reset_index(drop=True)
        for family, features in FAMILY_FEATURES.items()
    }
