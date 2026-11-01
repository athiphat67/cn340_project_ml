"""Strictly prior afternoon history plus completed morning price shape."""

from decimal import Decimal

import numpy as np
import pandas as pd

from src.task2.afternoon.contract import ContractError
from src.task2.afternoon.data import KEY, morning_bars


def add_pm_history(dataset, candidates, daily, windows):
    """The strict as-of join prevents today's label/open/close from entering X.

    Rolling windows count valid observed reference/close pairs. Late opening
    candidates are not silently treated as actual opens, even in lag history.
    """
    dataset = dataset.copy()
    dataset["trade_date"] = pd.to_datetime(dataset.trade_date).astype("datetime64[ns]")
    history = candidates.loc[candidates.candidate_starts_within_random_window.eq(True)].merge(
        daily[[*KEY, "close"]], on=KEY, how="inner", validate="one_to_one")
    if history.duplicated(KEY).any():
        raise ContractError("Duplicate afternoon history keys")
    parts, columns = [], ["pm_previous_return"]
    for window in windows:
        columns.extend([f"pm_return_mean_{window}", f"pm_return_std_{window}",
                        f"pm_up_share_{window}", f"pm_flat_share_{window}"])
    for symbol, group in history.sort_values(KEY).groupby("symbol", sort=False):
        group = group.copy()
        group["pm_previous_return"] = np.log(group.close.astype(float)/group.candidate_open.astype(float))
        direction = [int(Decimal(str(c)) > Decimal(str(o))) - int(Decimal(str(c)) < Decimal(str(o)))
                     for c, o in zip(group.close, group.candidate_open)]
        up, flat = pd.Series(np.array(direction) > 0, index=group.index), pd.Series(np.array(direction) == 0, index=group.index)
        for window in windows:
            group[f"pm_return_mean_{window}"] = group.pm_previous_return.rolling(window).mean()
            group[f"pm_return_std_{window}"] = group.pm_previous_return.rolling(window).std()
            group[f"pm_up_share_{window}"] = up.rolling(window).mean()
            group[f"pm_flat_share_{window}"] = flat.rolling(window).mean()
        prior = group[["trade_date", *columns]].rename(columns={"trade_date": "pm_history_date"})
        prior["pm_history_date"] = pd.to_datetime(prior.pm_history_date).astype("datetime64[ns]")
        wanted = dataset.loc[dataset.symbol == symbol].sort_values("trade_date")
        parts.append(pd.merge_asof(wanted, prior.sort_values("pm_history_date"),
                                   left_on="trade_date", right_on="pm_history_date",
                                   direction="backward", allow_exact_matches=False))
    if not parts:
        raise ContractError("No usable prior afternoon history")
    result = pd.concat(parts, ignore_index=True).sort_values(KEY).reset_index(drop=True)
    if len(result) != len(dataset):
        raise ContractError("History join changed the eligible population")
    known = result.pm_history_date.notna()
    if not (result.loc[known, "pm_history_date"] < result.loc[known, "trade_date"]).all():
        raise ContractError("Afternoon history is not strictly earlier")
    result["pm_history_age_days"] = (result.trade_date-result.pm_history_date).dt.days
    return result, columns


def add_morning_shape(dataset, minute, contract, cutoffs):
    morning = morning_bars(minute, contract)
    rows, columns = [], []
    for (symbol, day), group in morning.groupby(KEY, sort=True):
        first, last = float(group.open.iloc[0]), float(group.close.iloc[-1])
        high, low = float(group.high.max()), float(group.low.min())
        span = high-low
        record = {"symbol": symbol, "trade_date": day}
        local_end = group.bar_end.dt.tz_convert(contract.settings["timezone"]).dt.time
        for cutoff in cutoffs:
            clock = pd.Timestamp(cutoff).time()
            if not contract.clock("morning_start") < clock < contract.clock("morning_end"):
                raise ContractError("Shape cutoffs must be inside the morning")
            earlier = group.loc[local_end <= clock]
            record["shape_return_after_"+cutoff[:5].replace(":", "")] = (
                np.log(last/float(earlier.close.iloc[-1])) if len(earlier) else np.nan)
        closes = group.close.to_numpy(dtype=float)
        path = np.abs(np.diff(closes)).sum()
        record.update({"shape_drawdown_from_high": last/high-1,
                       "shape_recovery_from_low": last/low-1,
                       "shape_directional_efficiency": (last-first)/path if path > 0 else 0.,
                       "shape_return_over_range": (last-first)/span if span > 0 else 0.,
                       "shape_minutes_since_high": float((group.bar_end.iloc[-1]-group.loc[group.high.idxmax(), "bar_end"]).total_seconds()/60),
                       "shape_minutes_since_low": float((group.bar_end.iloc[-1]-group.loc[group.low.idxmin(), "bar_end"]).total_seconds()/60)})
        rows.append(record)
    shape = pd.DataFrame(rows)
    columns = [c for c in shape if c.startswith("shape_")]
    result = dataset.merge(shape, on=KEY, how="left", validate="one_to_one")
    return result, columns


def feature_groups(base, history, shape):
    # Deliberately compact context instead of the original 24-feature block.
    context = ["ctx_set_relative_stock_return", "ctx_set_volatility", "ctx_set_late_return",
               "ctx_bank_relative_stock_return", "ctx_ict_relative_stock_return"]
    return {"F0": list(base), "F1": [*base, *history], "F2": [*base, *shape],
            "F3": [*base, *history, *shape, *context]}
