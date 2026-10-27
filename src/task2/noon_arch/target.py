"""Strict M1 morning outcomes; preserve the calendar before rejecting prices."""
from __future__ import annotations

import numpy as np
import pandas as pd


def minute(value: str) -> int:
    hour, part = map(int, value.split(":"))
    return hour * 60 + part


def daily_prices(source: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    rows = []
    session = cfg["session"]
    for date, day in source.groupby("trade_date", sort=True):
        times = day.timestamp.dt.hour * 60 + day.timestamp.dt.minute
        morning = day.loc[times.lt(minute(session["morning_end"]))]
        noon = day.loc[times.eq(minute(session["morning_end"]) - 1)]
        closing = day.loc[times.between(minute(session["closing_start"]),
                                        minute(session["closing_last_start"]))]
        opening = float(morning.open.iloc[0]) if len(morning) else np.nan
        opening_minute = int(times.loc[morning.index[0]]) if len(morning) else -1
        price = float(noon.close.iloc[0]) if len(noon) else np.nan
        opening_valid = 595 <= opening_minute <= 600 and np.isfinite(opening) and opening > 0
        noon_valid = np.isfinite(price) and price > 0
        valid = opening_valid and noon_valid
        rows.append({"trade_date": pd.Timestamp(date), "morning_open": opening,
                     "morning_close": price, "morning_valid": bool(valid),
                     "complete": bool(len(closing)), "day_open": float(day.open.iloc[0]),
                     "day_close": float(day.close.iloc[-1]),
                     "last_bar_end": day.bar_end.iloc[-1],
                     "opening_minute": opening_minute})
        rows[-1].update(opening_valid=bool(opening_valid), noon_valid=bool(noon_valid))
    return pd.DataFrame(rows)


def build_outcomes(daily: pd.DataFrame) -> pd.DataFrame:
    following = daily.shift(-1)
    valid = (following.morning_valid.eq(True) & np.isfinite(following.morning_open)
             & np.isfinite(following.morning_close) & following.morning_open.gt(0) & following.morning_close.gt(0))
    returns = following.morning_close / following.morning_open - 1
    return pd.DataFrame({
        "prediction_date": daily.trade_date,
        "outcome_date": following.trade_date,
        "target": following.morning_close.gt(following.morning_open).astype(float).where(valid),
        "target_return": returns.where(valid),
    })
