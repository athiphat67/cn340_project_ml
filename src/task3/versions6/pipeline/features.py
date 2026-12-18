"""F0 numeric features for the hybrid's number branch (D11).

Copied from `src/task3/versions5/pipeline/features_v52.py` (`build_f0_v52_dataset`, formulas
unchanged) because v6 may not import v5 code (AGENTS.md §1). Every feature is dimensionless.
Day t uses the 1m bars complete by the cutoff and official closes up to day t-1 only.
"""

from __future__ import annotations

from datetime import time

import numpy as np
import pandas as pd

from src.task3.versions6.pipeline.images import eligible_bars

FEATURE_NAMES = [
    "overnight_gap",
    "previous_day_return",
    "return_5d",
    "volatility_20d",
    "open_to_cutoff_return",
    "intraday_range",
    "realized_volatility_per_bar",
]


def _window_volatility(close_window: pd.Series) -> float:
    returns = np.diff(np.log(close_window.to_numpy(dtype=np.float64)))
    return float(np.std(returns, ddof=1)) if len(returns) > 1 else np.nan


def build_f0(bars: pd.DataFrame, daily: pd.DataFrame, symbol: str, cutoff: time) -> pd.DataFrame:
    """One row per trade_date for `symbol`, indexed by trade_date, columns = FEATURE_NAMES."""
    minute = eligible_bars(bars.assign(timestamp=pd.to_datetime(bars["timestamp"]),
                                       bar_end=pd.to_datetime(bars["bar_end"])), cutoff)
    minute = minute.sort_values(["trade_date", "timestamp"])
    rows = []
    for trade_date, group in minute.groupby("trade_date", sort=True):
        closes = group["close"].astype(float).to_numpy()
        cutoff_price = float(closes[-1])
        log_returns = np.diff(np.log(closes))
        rows.append({
            "trade_date": trade_date,
            "cutoff_price": cutoff_price,
            "open_to_cutoff_return": cutoff_price / float(group.iloc[0]["open"]) - 1.0,
            "intraday_range": (float(group["high"].astype(float).max())
                               - float(group["low"].astype(float).min())) / cutoff_price,
            "realized_volatility_per_bar": (
                float(np.sqrt(np.square(log_returns).sum() / len(log_returns)))
                if len(log_returns) else np.nan),
        })
    intraday = pd.DataFrame(rows)

    official = daily.loc[daily["symbol"] == symbol, ["trade_date", "close"]].sort_values("trade_date")
    close = official["close"].astype(float).reset_index(drop=True)
    official = official.assign(
        previous_official_close=close.shift(1).to_numpy(),
        previous_day_return=(close.shift(1) / close.shift(2) - 1.0).to_numpy(),
        return_5d=(close.shift(1) / close.shift(6) - 1.0).to_numpy(),
        volatility_20d=close.shift(1).rolling(window=20, min_periods=20)
        .apply(_window_volatility, raw=False).to_numpy(),
    ).drop(columns="close")
    result = official.merge(intraday, on="trade_date", how="inner", validate="one_to_one")
    result["overnight_gap"] = result["cutoff_price"] / result["previous_official_close"].astype(float) - 1.0
    return result.set_index("trade_date")[FEATURE_NAMES]
