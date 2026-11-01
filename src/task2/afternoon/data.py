"""Read development data without admitting protected dates or proxy labels."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

import pandas as pd
import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

from .contract import Contract, ContractError

KEY = ["symbol", "trade_date"]


def read_development(path: str | Path, contract: Contract, columns: list[str]) -> pd.DataFrame:
    """Push the protected-date filter into the Parquet reader before analysis."""
    schema = pq.read_schema(path)
    if "trade_date" not in schema.names:
        raise ContractError("Parquet must contain trade_date")
    missing = set(columns) - set(schema.names)
    if missing:
        raise ContractError(f"Missing columns: {sorted(missing)}")
    date_type = schema.field("trade_date").type
    start = contract.date("audit_start")
    end = contract.date("protected_start")
    if pa.types.is_date(date_type):
        lo, hi = start.date(), end.date()
    elif pa.types.is_timestamp(date_type):
        if date_type.tz:
            start, end = start.tz_localize(date_type.tz), end.tz_localize(date_type.tz)
        lo, hi = start.to_pydatetime(), end.to_pydatetime()
    else:
        raise ContractError("trade_date must be a Parquet date or timestamp")
    frame = pq.read_table(path, columns=columns, filters=[
        ("trade_date", ">=", lo), ("trade_date", "<", hi),
        ("symbol", "in", contract.settings["symbols"]),
    ]).to_pandas()
    frame["trade_date"] = pd.to_datetime(frame["trade_date"]).dt.tz_localize(None).dt.normalize().astype("datetime64[ns]")
    if not frame.empty and frame["trade_date"].max() >= contract.date("protected_start"):
        raise ContractError("Protected rows reached the development reader")
    return frame


def validate_bars(frame: pd.DataFrame, contract: Contract, allowed_symbols: list[str] | None = None) -> None:
    needed = {*KEY, "timestamp", "bar_end", "open", "high", "low", "close", "is_complete"}
    if not needed <= set(frame):
        raise ContractError(f"Missing bar fields: {sorted(needed - set(frame))}")
    for column in ("timestamp", "bar_end"):
        values = frame[column]
        if not isinstance(values.dtype, pd.DatetimeTZDtype) or values.isna().any():
            raise ContractError(f"{column} must be non-null and timezone-aware")
    if not pd.api.types.is_bool_dtype(frame["is_complete"]) or frame["is_complete"].isna().any():
        raise ContractError("is_complete must contain explicit booleans")
    if frame[[*KEY, "timestamp"]].isna().any().any():
        raise ContractError("Null bar key")
    if not set(frame["symbol"]) <= set(contract.settings["symbols"] if allowed_symbols is None else allowed_symbols):
        raise ContractError("Unexpected symbol")
    if frame.duplicated(["symbol", "timestamp"]).any():
        raise ContractError("Duplicate intraday key; no silent deduplication")
    if (frame["bar_end"] <= frame["timestamp"]).any():
        raise ContractError("bar_end must follow timestamp")
    local_day = frame["timestamp"].dt.tz_convert(contract.settings["timezone"]).dt.tz_localize(None).dt.normalize()
    if not local_day.eq(pd.to_datetime(frame["trade_date"]).dt.normalize()).all():
        raise ContractError("trade_date disagrees with the Bangkok timestamp date")
    prices = frame[["open", "high", "low", "close"]].astype(float)
    if not np.isfinite(prices.to_numpy()).all() or (prices <= 0).any().any():
        raise ContractError("Non-finite or non-positive OHLC")
    if ((prices.high < prices[["open", "close", "low"]].max(axis=1)) |
            (prices.low > prices[["open", "close", "high"]].min(axis=1))).any():
        raise ContractError("OHLC range invariant failed")


def morning_bars(frame: pd.DataFrame, contract: Contract) -> pd.DataFrame:
    """Only completed morning bars may enter pre-13:00 features."""
    validate_bars(frame, contract)
    start = frame.timestamp.dt.tz_convert(contract.settings["timezone"]).dt.time
    end = frame.bar_end.dt.tz_convert(contract.settings["timezone"]).dt.time
    keep = (frame.is_complete.eq(True) & (start >= contract.clock("morning_start")) &
            (end <= contract.clock("morning_end")) &
            (end < contract.clock("prediction_deadline_exclusive")))
    return frame.loc[keep].sort_values(["symbol", "timestamp"]).copy()


def afternoon_candidates(frame: pd.DataFrame, contract: Contract) -> pd.DataFrame:
    """Opening-window OHLC observations for audit ONLY, never official labels.

    An overlapping 10-minute bucket may start before the random-open window.
    Neither its open nor the first 1-minute quote proves the auction open.
    """
    validate_bars(frame, contract)
    rows = []
    for (symbol, day), group in frame.groupby(KEY, sort=True):
        lo_clock, nominal_clock = contract.opening_window(day)
        lo = pd.Timestamp(datetime.combine(day.date(), lo_clock), tz=contract.settings["timezone"])
        nominal = pd.Timestamp(datetime.combine(day.date(), nominal_clock), tz=contract.settings["timezone"])
        stop = nominal + pd.Timedelta(minutes=contract.settings["candidate_search_minutes"])
        candidates = group.loc[(group.bar_end > lo) & (group.timestamp <= stop) & group.is_complete.eq(True)]
        if candidates.empty:
            continue
        first = candidates.sort_values("timestamp").iloc[0]
        rows.append({"symbol": symbol, "trade_date": day,
                     "candidate_timestamp": first.timestamp, "candidate_bar_end": first.bar_end,
                     "candidate_open": float(first.open), "nominal_open": nominal,
                     "candidate_starts_within_random_window": bool(lo <= first.timestamp <= nominal),
                     "official_open_pm_verified": False})
    return pd.DataFrame(rows, columns=[*KEY, "candidate_timestamp", "candidate_bar_end", "candidate_open",
                                      "nominal_open", "candidate_starts_within_random_window",
                                      "official_open_pm_verified"])
