"""`F0_V52_SCALE_FREE` — the revision 5.2 feature set and the population it implies.

Revision 5.1 put two raw price levels into the model: `cutoff_price` and
`previous_official_close`. A price level is not comparable across a walk-forward
split. Measured on the frozen development population, 35.7% of ADVANC's fold-3
validation rows carry a `cutoff_price` above anything in that fold's training range,
and a tree cannot predict outside the range it was grown on. Every feature here is
dimensionless, so a fold trained on 2021 prices means the same thing in 2025.

`features.py` is left byte-identical on purpose: `code_digests()` records one digest
per module, so a run of revision 5.1 keeps its provenance only while that file does
not move.
"""

from __future__ import annotations

from datetime import date, time
from typing import Any

import numpy as np
import pandas as pd
import pyarrow as pa

from .dayfacts import build_day_facts

FEATURE_NAMES_V52 = [
    "overnight_gap",
    "previous_day_return",
    "return_5d",
    "volatility_20d",
    "open_to_cutoff_return",
    "intraday_range",
    "realized_volatility_per_bar",
]

# What changed from F0_V5_MINIMAL, and why, stated once so the registry can quote it.
FEATURE_REVISION_NOTES = {
    "overnight_gap": (
        "replaces the two raw levels `cutoff_price` and `previous_official_close`. "
        "L_t / C_(t-1) - 1 keeps what those levels jointly encoded, where today's price "
        "sits against yesterday's close, without carrying the level itself."
    ),
    "realized_volatility_per_bar": (
        "replaces the unnormalised sum of squared 1-minute log returns. The old form "
        "grew with the number of eligible bars, which ranges from 120 to 279 across "
        "sessions, so it mixed session length into a volatility feature "
        "(03_PROTOCOL.md §9 limitation 1). Dividing by the count fixes the units."
    ),
}


def _window_volatility(close_window: pd.Series) -> float:
    returns = np.diff(np.log(close_window.to_numpy(dtype=np.float64)))
    return float(np.std(returns, ddof=1)) if len(returns) > 1 else np.nan


def _clock_seconds(values: pd.Series) -> pd.Series:
    return values.dt.hour * 3600 + values.dt.minute * 60 + values.dt.second


def build_f0_v52_dataset(
    intraday: pd.DataFrame, daily: pd.DataFrame, *, symbol: str, cutoff: time
) -> pd.DataFrame:
    """One row per symbol-day. The same-day official close is never read as a feature."""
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
                if len(log_returns) else np.nan
            ),
        })
    intraday_daily = pd.DataFrame(rows)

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
    result["overnight_gap"] = (
        result["cutoff_price"].astype(float) / result["previous_official_close"].astype(float) - 1.0
    )
    result.insert(0, "symbol", symbol)
    # cutoff_price stays in the frame because the inverse transform and B0 need it as a
    # price anchor. It is not in FEATURE_NAMES_V52 and never reaches a model.
    return result[["symbol", "trade_date", *FEATURE_NAMES_V52, "cutoff_price", "official_close"]]


def derive_population_v52(
    config: dict[str, Any],
    intraday: dict[str, pa.Table],
    daily_frame: pd.DataFrame,
    *,
    cutoff: time,
    window: tuple[date, date],
) -> tuple[pd.DataFrame, list[date], dict[str, pd.DataFrame], list[date]]:
    """Revision 5.1's population rules with revision 5.2's completeness requirement.

    Rules 1-5 of `03_PROTOCOL.md` §3 are untouched; only rule 6, "every feature present
    without imputation", now refers to the new set. Whether that changes the population
    is a fact to be measured by the runner, not an assumption made here.
    """
    rules = config["data_quality"]
    required_prior = config["eligibility"]["required_prior_official_closes"]
    facts = pd.concat([
        build_day_facts(table.to_pandas(), daily_frame, symbol=symbol, cutoff=cutoff, rules=rules)
        for symbol, table in intraday.items()
    ], ignore_index=True)
    facts = facts[(facts["trade_date"] >= window[0])
                  & (facts["trade_date"] <= window[1])].reset_index(drop=True)

    qualified = facts[(facts["pit_class"] == "OK")
                      & (facts["prior_official_closes"] >= required_prior)]
    per_symbol = {symbol: set(group["trade_date"]) for symbol, group in qualified.groupby("symbol")}
    if set(per_symbol) != set(intraday):
        raise ValueError("a symbol has no qualifying session in the development window")
    eligible = sorted(set.intersection(*per_symbol.values()))

    datasets = {}
    for symbol, table in intraday.items():
        frame = build_f0_v52_dataset(table.to_pandas(), daily_frame, symbol=symbol, cutoff=cutoff)
        frame = frame[frame["trade_date"].isin(eligible)].dropna(
            subset=[*FEATURE_NAMES_V52, "cutoff_price", "official_close"])
        datasets[symbol] = frame.sort_values("trade_date").reset_index(drop=True)
    complete = sorted(set.intersection(*(set(frame["trade_date"]) for frame in datasets.values())))
    dropped = sorted(set(eligible) - set(complete))
    datasets = {symbol: frame[frame["trade_date"].isin(complete)].reset_index(drop=True)
                for symbol, frame in datasets.items()}
    return facts, complete, datasets, dropped
