"""Read Development with Arrow predicates; retain a cleaning and provenance ledger."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.dataset as ds

from ..target import tick_index

PRICE_COLUMNS = ["open", "high", "low", "close"]
DAILY_COLUMNS = ["symbol", "trade_date", "source", "interval", *PRICE_COLUMNS,
                 "volume", "is_complete"]


def sha256(path: str | Path) -> str:
    with Path(path).open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def write_json(path: str | Path, value) -> None:
    with Path(path).open("x", encoding="utf-8") as handle:
        json.dump(value, handle, indent=2, ensure_ascii=False, allow_nan=False)


def date_value(value) -> pd.Timestamp:
    value = pd.Timestamp(value)
    if pd.isna(value) or value.tzinfo is not None or value != value.normalize():
        raise ValueError("Session dates must be timezone-naive dates at midnight")
    return value


def clean_daily(frame: pd.DataFrame, config: dict, *, historical: bool) -> tuple[pd.DataFrame, dict]:
    """Quarantine bad rows without overwriting prices or silently bridging missing sessions.

    Historical availability is an explicit EOD assumption, NOT retrieved_at.
    Live inputs must carry a genuine timezone-aware available_at timestamp.
    """
    missing = set(DAILY_COLUMNS) - set(frame)
    if missing:
        raise ValueError(f"Missing daily columns: {sorted(missing)}")
    frame = frame.copy()
    frame["trade_date"] = pd.to_datetime(frame.trade_date)
    if frame.trade_date.isna().any() or frame.trade_date.dt.tz is not None or not frame.trade_date.eq(frame.trade_date.dt.normalize()).all():
        raise ValueError("Invalid daily session dates")
    if frame.duplicated(["symbol", "trade_date"]).any():
        raise ValueError("Duplicate symbol/session: resolve source conflict before training")
    if not frame.symbol.isin(config["symbols"]).all() or not frame.source.eq(config["daily_source"]).all() or not frame.interval.eq("1d").all():
        raise ValueError("Daily input must contain configured symbols and official unadjusted 1d source")
    sessions = sorted(frame.trade_date.unique())
    if historical:
        frame["available_at"] = frame.trade_date.dt.tz_localize(config["timezone"]) + pd.Timedelta(config["daily_available_time_assumption"])
    else:
        if "available_at" not in frame:
            raise ValueError("Live daily inputs require real available_at; retrieved_at is not a substitute")
        available = pd.to_datetime(frame.available_at)
        if available.dt.tz is None or available.isna().any():
            raise ValueError("available_at must be non-null and timezone-aware")
        frame["available_at"] = available.dt.tz_convert(config["timezone"])
        earliest = frame.trade_date.dt.tz_localize(config["timezone"]) + pd.Timedelta(config["earliest_official_close_time"])
        if (frame.available_at < earliest).any():
            raise ValueError("A complete daily close cannot be available before the closing auction period")
    numeric = frame[PRICE_COLUMNS + ["volume"]].apply(pd.to_numeric, errors="coerce")
    reasons: list[list[str]] = [[] for _ in range(len(frame))]

    def mark(mask, reason):
        for position in np.flatnonzero(np.asarray(mask)):
            reasons[position].append(reason)

    mark(~np.isfinite(numeric).all(axis=1), "nonfinite_numeric")
    mark((numeric[PRICE_COLUMNS] <= 0).any(axis=1), "nonpositive_price")
    mark(numeric.volume < 0, "negative_volume")
    mark(~frame.is_complete.eq(True), "incomplete_daily")
    mark((numeric.high < numeric[PRICE_COLUMNS].max(axis=1)) | (numeric.low > numeric[PRICE_COLUMNS].min(axis=1)), "invalid_ohlc")
    # Tick alignment validates raw prices, but tick parity is never the label.
    for position, row in enumerate(frame.itertuples()):
        if reasons[position]:
            continue
        try:
            for column in PRICE_COLUMNS:
                tick_index(getattr(row, column), trade_date=row.trade_date)
        except ValueError:
            reasons[position].append("off_tick_grid")
    ledger = [dict(symbol=row.symbol, trade_date=str(row.trade_date.date()), reasons=reason)
              for row, reason in zip(frame.itertuples(), reasons, strict=True) if reason]
    good = np.array([not reason for reason in reasons])
    result = frame.loc[good].copy()
    result[PRICE_COLUMNS + ["volume"]] = numeric.loc[good]
    result = result.sort_values(["symbol", "trade_date"]).reset_index(drop=True)
    return result, {
        "input_rows": len(frame), "accepted_rows": len(result), "quarantined_rows": len(ledger),
        "quarantine": ledger, "zero_volume_rows_retained": int(result.volume.eq(0).sum()),
        "session_dates": [str(pd.Timestamp(x).date()) for x in sessions],
        "availability": "assumed_previous_EOD_18:00_not_historical_publication_proof" if historical else "explicit_available_at",
        "policy": "No price imputation, rounding, winsorisation or interpolation; zero volume retained and flagged",
    }


def read_daily(path: str | Path, config: dict, *, historical: bool,
               end_exclusive=None, as_of=None) -> tuple[pd.DataFrame, dict]:
    dataset = ds.dataset(path, format="parquet")
    missing = set(DAILY_COLUMNS) - set(dataset.schema.names)
    if missing:
        raise ValueError(f"Missing source columns: {sorted(missing)}")
    end = date_value(end_exclusive or config["sealed_start"])
    predicate = ((ds.field("trade_date") >= date_value(config["development_start"]))
                 & (ds.field("trade_date") < end)
                 & ds.field("symbol").isin(config["symbols"])
                 & (ds.field("source") == config["daily_source"])
                 & (ds.field("interval") == "1d"))
    columns = DAILY_COLUMNS + (["available_at"] if "available_at" in dataset.schema.names else [])
    frame = dataset.to_table(columns=columns, filter=predicate).to_pandas()
    session_dates = sorted(pd.to_datetime(frame.trade_date).unique())
    if not historical and "available_at" in frame and as_of is not None:
        available = pd.to_datetime(frame.available_at)
        if available.dt.tz is None:
            raise ValueError("available_at must have a timezone")
        frame = frame.loc[available < pd.Timestamp(as_of)].copy()
    if frame.empty:
        raise ValueError("No eligible official daily data")
    result, audit = clean_daily(frame, config, historical=historical)
    audit["session_dates"] = [str(pd.Timestamp(day).date()) for day in session_dates]
    return result, audit


def read_development(config: dict) -> tuple[pd.DataFrame, dict]:
    path = Path(config["daily_path"])
    if sha256(path) != config["daily_sha256"]:
        raise ValueError("Daily checksum differs from the registered input")
    frame, audit = read_daily(path, config, historical=True)
    audit["input_sha256"] = config["daily_sha256"]
    audit["sealed_start_exclusive"] = config["sealed_start"]
    return frame, audit


def read_minutes(config: dict, *, end_exclusive=None, historical: bool = True, as_of=None) -> pd.DataFrame:
    path = Path(config["minute_path"])
    if historical and sha256(path) != config["minute_sha256"]:
        raise ValueError("Minute checksum differs from the registered input")
    dataset = ds.dataset(path, format="parquet")
    columns = ["symbol", "trade_date", "bar_end", *PRICE_COLUMNS, "fully_observed"]
    if not historical:
        columns += ["available_at"]
    if not set(columns).issubset(dataset.schema.names):
        raise ValueError("Minute schema missing completion, price or live availability fields")
    predicate = ((ds.field("trade_date") >= date_value(config["development_start"]))
                 & (ds.field("trade_date") < date_value(end_exclusive or config["sealed_start"]))
                 & ds.field("symbol").isin(config["symbols"]))
    frame = dataset.to_table(columns=columns, filter=predicate).to_pandas()
    if not historical and as_of is not None:
        availability = pd.to_datetime(frame.available_at)
        if availability.dt.tz is None:
            raise ValueError("Minute available_at must be timezone-aware")
        frame = frame.loc[availability < pd.Timestamp(as_of)].copy()
    return frame
