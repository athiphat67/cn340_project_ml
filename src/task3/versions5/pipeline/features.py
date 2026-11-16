"""Point-in-time construction of the frozen F0_V5_MINIMAL feature set."""

from __future__ import annotations

from datetime import time

import numpy as np
import pandas as pd


FEATURE_NAMES = [
    "cutoff_price",
    "previous_official_close",
    "previous_day_return",
    "return_5d",
    "volatility_20d",
    "open_to_cutoff_return",
    "intraday_range",
    "realized_volatility",
]


def _clock_seconds(values: pd.Series) -> pd.Series:
    return values.dt.hour * 3600 + values.dt.minute * 60 + values.dt.second


def _window_volatility(close_window: pd.Series) -> float:
    returns = np.diff(np.log(close_window.to_numpy(dtype=np.float64)))
    return float(np.std(returns, ddof=1)) if len(returns) > 1 else np.nan


def build_f0_dataset(
    intraday: pd.DataFrame,
    daily: pd.DataFrame,
    *,
    symbol: str,
    cutoff: time,
) -> pd.DataFrame:
    """Return one row per symbol-day without consulting the same-day daily close for features."""
    minute = intraday.loc[intraday["symbol"] == symbol].copy()
    minute["timestamp"] = pd.to_datetime(minute["timestamp"])
    minute["bar_end"] = pd.to_datetime(minute["bar_end"])
    cutoff_seconds = cutoff.hour * 3600 + cutoff.minute * 60 + cutoff.second
    mask = minute["is_complete"].astype(bool) & (
        _clock_seconds(minute["bar_end"]) <= cutoff_seconds
    )
    if "is_set_trading_window" in minute.columns:
        mask &= minute["is_set_trading_window"].astype(bool)
    minute = minute.loc[mask].sort_values(["trade_date", "timestamp"])

    intraday_rows = []
    for trade_date, group in minute.groupby("trade_date", sort=True):
        closes = group["close"].astype(float).to_numpy()
        cutoff_price = float(closes[-1])
        log_returns = np.diff(np.log(closes))
        intraday_rows.append(
            {
                "trade_date": trade_date,
                "cutoff_price": cutoff_price,
                "open_to_cutoff_return": cutoff_price / float(group.iloc[0]["open"]) - 1.0,
                "intraday_range": (
                    float(group["high"].astype(float).max())
                    - float(group["low"].astype(float).min())
                )
                / cutoff_price,
                "realized_volatility": float(np.sqrt(np.square(log_returns).sum())),
            }
        )
    intraday_daily = pd.DataFrame(intraday_rows)

    official = daily.loc[daily["symbol"] == symbol, ["trade_date", "close"]].copy()
    official = official.sort_values("trade_date").rename(columns={"close": "official_close"})
    close = official["official_close"].astype(float)
    official["previous_official_close"] = close.shift(1)
    official["previous_day_return"] = close.shift(1) / close.shift(2) - 1.0
    official["return_5d"] = close.shift(1) / close.shift(6) - 1.0
    official["volatility_20d"] = (
        close.shift(1).rolling(window=20, min_periods=20).apply(_window_volatility, raw=False)
    )

    result = official.merge(intraday_daily, on="trade_date", how="inner", validate="one_to_one")
    result.insert(0, "symbol", symbol)
    return result[["symbol", "trade_date", *FEATURE_NAMES, "official_close"]]
