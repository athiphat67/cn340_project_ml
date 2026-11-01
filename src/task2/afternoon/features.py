"""Causal, price-only development features; no afternoon price or label input."""

from __future__ import annotations

import numpy as np
import pandas as pd

from .contract import Contract, ContractError
from .data import KEY, morning_bars


def build_features(daily: pd.DataFrame, minute: pd.DataFrame, contract: Contract) -> pd.DataFrame:
    """Build one row per symbol/day from prior daily closes and this morning.

    These are provisional features until the source's time/price semantics are
    admitted. No imputation or filling of missing minutes is performed. The
    first observed morning quote is explicitly NOT called an official open.
    """
    needed = {*KEY, "close"}
    if not needed <= set(daily):
        raise ContractError(f"Daily inputs require {sorted(needed)}")
    hist = daily.copy()
    hist["trade_date"] = pd.to_datetime(hist.trade_date).dt.normalize().astype("datetime64[ns]")
    if hist[list(needed)].isna().any().any() or hist.duplicated(KEY).any():
        raise ContractError("Null or duplicate daily key/price")
    if not set(hist.symbol) <= set(contract.settings["symbols"]):
        raise ContractError("Unexpected daily symbol")
    hist["close"] = hist.close.astype(float)
    if not np.isfinite(hist.close).all() or (hist.close <= 0).any():
        raise ContractError("Daily close must be finite and positive")
    # Validate all historic bars but compute features only from eligible ones.
    morning = morning_bars(minute, contract)
    parts = []
    for _, group in hist.sort_values(KEY).groupby("symbol", sort=False):
        group = group.copy()
        # Describe each completed historical daily row. The strict as-of join
        # below chooses a row BEFORE the prediction day; today's EOD row must
        # not even need to exist during pre-13:00 inference.
        group["previous_daily_close"] = group.close
        for lag in contract.settings["daily_return_lags"]:
            group[f"daily_return_{lag}"] = group.close / group.close.shift(lag) - 1
        window = contract.settings["daily_rolling_window"]
        group["daily_trend"] = group.close / group.close.rolling(window).mean() - 1
        group["daily_volatility"] = group.close.pct_change(fill_method=None).rolling(window).std()
        parts.append(group.drop(columns=["close"]).rename(columns={"trade_date": "daily_history_date"}))
    if not parts:
        raise ContractError("No daily development history")
    history = pd.concat(parts, ignore_index=True)
    rows = []
    for (symbol, day), group in morning.groupby(KEY, sort=True):
        prices = group[["open", "high", "low", "close"]].astype(float)
        first, last = prices.open.iloc[0], prices.close.iloc[-1]
        highest, lowest = prices.high.max(), prices.low.min()
        early = prices.loc[group.bar_end.dt.tz_convert(contract.settings["timezone"]).dt.time <= contract.clock("early_end")]
        late = prices.loc[group.timestamp.dt.tz_convert(contract.settings["timezone"]).dt.time >= contract.clock("late_start")]
        returns = np.log(prices.close).diff().dropna()
        rows.append({
            "symbol": symbol, "trade_date": day,
            "first_observed_morning_open": first,
            "morning_return": last / first - 1,
            "morning_range": (highest - lowest) / first,
            "morning_close_position": (last - lowest) / (highest - lowest) if highest > lowest else 0.5,
            "morning_realized_volatility": float(np.sqrt(np.square(returns).sum())),
            "morning_return_to_1030": early.close.iloc[-1] / first - 1 if len(early) else np.nan,
            "morning_last_30m_return": late.close.iloc[-1] / late.open.iloc[0] - 1 if len(late) else np.nan,
            "morning_observed_bars": len(group),
            "morning_first_timestamp": group.timestamp.iloc[0],
            "feature_max_bar_end": group.bar_end.max(),
        })
    if not rows:
        return pd.DataFrame(columns=KEY)
    current = pd.DataFrame(rows)
    current["trade_date"] = current.trade_date.astype("datetime64[ns]")
    joined = []
    for symbol, group in current.groupby("symbol", sort=False):
        prior = history.loc[history.symbol == symbol].drop(columns="symbol")
        joined.append(pd.merge_asof(group.sort_values("trade_date"), prior.sort_values("daily_history_date"),
                                    left_on="trade_date", right_on="daily_history_date",
                                    direction="backward", allow_exact_matches=False))
    result = pd.concat(joined, ignore_index=True)
    result["daily_history_age_calendar_days"] = (result.trade_date - result.daily_history_date).dt.days
    result["morning_gap_from_previous_close"] = result.first_observed_morning_open / result.previous_daily_close - 1
    result["minimum_morning_bars_met"] = result.morning_observed_bars >= contract.settings["minimum_morning_bars"]
    result["source_semantics_verified"] = all(contract.settings["provenance"].get(name, False) for name in (
        "timezone_independently_verified", "bar_timestamps_independently_verified",
        "trade_price_semantics_independently_verified"))
    # No labels, current daily OHLC, volumes, or candidate afternoon opens.
    return result.sort_values(KEY).reset_index(drop=True)


def model_feature_columns(frame: pd.DataFrame) -> list[str]:
    """Explicit feature allowlist; diagnostic timestamps/flags cannot leak in."""
    fixed = {"daily_trend", "daily_volatility", "morning_return", "morning_range",
             "morning_close_position", "morning_realized_volatility", "morning_return_to_1030",
             "morning_last_30m_return", "morning_gap_from_previous_close"}
    return [name for name in frame if name in fixed or name.startswith("daily_return_")]
