"""Data loading and schema validation for Task 2.

Contract (build guide section 1): timezone-aware Asia/Bangkok timestamps,
strictly ascending per symbol, positive OHLC with high/low sanity, non-negative
volume, one row per trading day per symbol for daily files, and intraday bar
stamps restricted to valid SET50 session starts.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

REQUIRED_COLUMNS = ["timestamp", "symbol", "open", "high", "low", "close", "volume"]
NUMERIC_COLUMNS = ["open", "high", "low", "close", "volume"]
ALLOWED_SYMBOLS = {"KBANK", "ADVANC"}
TIMEZONE = "Asia/Bangkok"

MORNING_STAMPS = {10, 10.5, 11, 11.5, 12}
AFTERNOON_STAMPS = {14, 14.5, 15, 15.5}
FINAL_BAR_HOUR = 16

INTERVALS = ("1d", "30min")


class DataContractError(ValueError):
    """Raised when a data file violates the schema contract."""

    def __init__(self, violations: list[str]) -> None:
        self.violations = violations
        joined = "\n".join(f"- {v}" for v in violations)
        super().__init__(f"Data contract violations ({len(violations)}):\n{joined}")


def _validate_required_columns(df: pd.DataFrame, violations: list[str]) -> None:
    missing = [c for c in REQUIRED_COLUMNS if c not in df.columns]
    if missing:
        violations.append(f"missing columns: {missing}")


def _validate_timestamps(df: pd.DataFrame, violations: list[str]) -> pd.DataFrame:
    ts = df["timestamp"]
    if not isinstance(ts.dtype, pd.DatetimeTZDtype):
        violations.append("timestamp column is not timezone-aware")
        return df
    offsets = ts.dt.strftime("%z").unique()
    if any(off != "+0700" for off in offsets):
        violations.append(f"timestamp offsets are not UTC+07:00: {sorted(offsets)}")
    return df


def _validate_ohlc(df: pd.DataFrame, violations: list[str]) -> None:
    price_cols = ["open", "high", "low", "close"]
    for col in price_cols:
        if not pd.api.types.is_numeric_dtype(df[col]):
            violations.append(f"{col} is not numeric")
            return
    for col in price_cols + ["volume"]:
        non_finite = int(df[col].isna().sum() + np.isinf(df[col].to_numpy(dtype="float64")).sum())
        if non_finite:
            bad = df.index[~np.isfinite(df[col].to_numpy(dtype="float64"))].tolist()[:5]
            violations.append(f"{col} has {non_finite} non-finite values at rows {bad}")
    if (df[price_cols] <= 0).any().any():
        bad = df.index[(df[price_cols] <= 0).any(axis=1)].tolist()[:5]
        violations.append(f"non-positive prices at rows {bad}")
        return
    bad_high = df.index[df["high"] < df[["open", "close"]].max(axis=1)].tolist()[:5]
    if bad_high:
        violations.append(f"high < max(open, close) at rows {bad_high}")
    bad_low = df.index[df["low"] > df[["open", "close"]].min(axis=1)].tolist()[:5]
    if bad_low:
        violations.append(f"low > min(open, close) at rows {bad_low}")


def _validate_volume(df: pd.DataFrame, violations: list[str]) -> None:
    if not pd.api.types.is_numeric_dtype(df["volume"]):
        violations.append("volume is not numeric")
    elif (df["volume"] < 0).any():
        bad = df.index[df["volume"] < 0].tolist()[:5]
        violations.append(f"negative volume at rows {bad}")


def validate_schema(df: pd.DataFrame, interval: str = "1d") -> list[str]:
    """Return the list of contract violations; empty list means valid."""
    if interval not in INTERVALS:
        raise ValueError(f"unsupported interval '{interval}', expected one of {INTERVALS}")
    violations: list[str] = []
    _validate_required_columns(df, violations)
    if violations:
        return violations
    _validate_timestamps(df, violations)
    unknown = sorted(set(df["symbol"]) - ALLOWED_SYMBOLS)
    if unknown:
        violations.append(f"symbols outside allowed set: {unknown}")

    known_symbols = set(df["symbol"]) & ALLOWED_SYMBOLS
    work = df.assign(_ts=df["timestamp"])
    for symbol in sorted(known_symbols):
        sub = work[work["symbol"] == symbol].sort_values("_ts", kind="stable")
        if sub["_ts"].duplicated().any():
            dup = sub.loc[sub["_ts"].duplicated(), "_ts"].head(3).tolist()
            violations.append(f"{symbol}: duplicate timestamps at {dup}")
        if not sub["_ts"].is_monotonic_increasing and not sub["_ts"].duplicated().any():
            violations.append(f"{symbol}: timestamps not strictly ascending")
        if interval == "1d":
            dates = sub["_ts"].dt.normalize()
            if dates.duplicated().any():
                dup_dates = dates[dates.duplicated()].dt.strftime("%Y-%m-%d").head(3).tolist()
                violations.append(f"{symbol}: multiple rows on days {dup_dates}")
        else:
            minutes_of_day = sub["_ts"].dt.hour + sub["_ts"].dt.minute / 60.0
            break_mask = (minutes_of_day >= 12.5) & (minutes_of_day < 14.0)
            if break_mask.any():
                bad = sub.loc[break_mask, "_ts"].head(3).tolist()
                violations.append(
                    f"{symbol}: bars stamped inside lunch break 12:30-14:00 (session anomaly): {bad}"
                )
            invalid_stamps = ~(
                minutes_of_day.isin(MORNING_STAMPS | AFTERNOON_STAMPS)
                | ((minutes_of_day >= FINAL_BAR_HOUR) & (minutes_of_day < 16.5))
            )
            if invalid_stamps.any():
                bad = sub.loc[invalid_stamps, "_ts"].head(3).tolist()
                violations.append(f"{symbol}: bar stamps outside SET50 sessions: {bad}")
    _validate_ohlc(df, violations)
    _validate_volume(df, violations)
    return violations


def _normalize(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    out["timestamp"] = pd.to_datetime(out["timestamp"], utc=False)
    for col in NUMERIC_COLUMNS:
        if col in out.columns and not pd.api.types.is_numeric_dtype(out[col]):
            out[col] = pd.to_numeric(out[col], errors="coerce")
    keep = [c for c in REQUIRED_COLUMNS if c in out.columns]
    extras = [c for c in out.columns if c not in REQUIRED_COLUMNS]
    return out[keep + extras]


def load_csv(path: str | Path, interval: str = "1d") -> pd.DataFrame:
    """Load a contract-conformant CSV; raises DataContractError on violations."""
    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError(f"Data file not found: {path}")
    df = pd.read_csv(path)
    df = _normalize(df)
    violations = validate_schema(df, interval=interval)
    if violations:
        raise DataContractError(violations)
    return df.sort_values(["symbol", "timestamp"], kind="stable").reset_index(drop=True)


def load_parquet(path: str | Path, interval: str = "1d") -> pd.DataFrame:
    """Load a contract-conformant parquet split; raises DataContractError."""
    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError(f"Data file not found: {path}")
    df = pd.read_parquet(path)
    df = _normalize(df)
    violations = validate_schema(df, interval=interval)
    if violations:
        raise DataContractError(violations)
    return df.sort_values(["symbol", "timestamp"], kind="stable").reset_index(drop=True)


def load_split_frames(split_dir: str | Path, filenames: dict[str, str], interval: str = "1d") -> dict[str, pd.DataFrame]:
    """Load named splits, e.g. ``{"train": "train.parquet", ...}``."""
    split_dir = Path(split_dir)
    frames = {}
    for label, filename in filenames.items():
        frames[label] = load_parquet(split_dir / filename, interval=interval)
    return frames


def combine_splits(frames: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """Concatenate splits chronologically per symbol with a ``split`` label column."""
    parts = []
    for label, frame in frames.items():
        part = frame.copy()
        part["split"] = label
        parts.append(part)
    combined = pd.concat(parts, ignore_index=True)
    combined = combined.sort_values(["symbol", "timestamp"], kind="stable").reset_index(drop=True)
    for symbol, sub in combined.groupby("symbol"):
        if not sub["timestamp"].is_monotonic_increasing:
            raise ValueError(f"{symbol}: combined splits are not chronological")
    return combined


def load_combined_dataset(split_dir: str | Path, filenames: dict[str, str]) -> tuple[pd.DataFrame, dict[str, pd.DataFrame]]:
    """Load all splits plus their chronological combination.

    Returns ``(combined, frames_by_label)``. Features and targets are computed
    on the combined frame so boundary rows see prior-split history, then sliced
    by the ``split`` label — never by re-fitting on future data.
    """
    frames = load_split_frames(split_dir, filenames)
    return combine_splits(frames), frames
