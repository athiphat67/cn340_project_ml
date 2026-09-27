"""Loading and schema validation for the v3 30-minute split parquets.

Validated 30m frames carry one row per (symbol, day, canonical bar start), in
chronological order per symbol, timezone-aware Asia/Bangkok, positive OHLC,
non-negative volume, exactly the 11 canonical session bars per day with no lunch
bars, and the canonical 16:00 label bar present once per day.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from . import session

REQUIRED_COLUMNS = ["timestamp", "symbol", "trade_date", "open", "high", "low", "close", "volume"]
NUMERIC_COLUMNS = ["open", "high", "low", "close", "volume"]
ALLOWED_SYMBOLS = {"KBANK", "ADVANC"}
TIMEZONE = "Asia/Bangkok"


class DataContractError(ValueError):
    """Raised when a data file violates the 30m schema contract."""

    def __init__(self, violations: list[str]) -> None:
        self.violations = violations
        joined = "\n".join(f"- {v}" for v in violations)
        super().__init__(f"Data contract violations ({len(violations)}):\n{joined}")


def _validate_timestamps(df: pd.DataFrame, violations: list[str]) -> None:
    ts = df["timestamp"]
    if not isinstance(ts.dtype, pd.DatetimeTZDtype):
        violations.append("timestamp column is not timezone-aware")
        return
    offsets = ts.dt.strftime("%z").unique()
    if any(off != "+0700" for off in offsets):
        violations.append(f"timestamp offsets are not UTC+07:00: {sorted(offsets)}")


def _validate_ohlc(df: pd.DataFrame, violations: list[str]) -> None:
    price_cols = ["open", "high", "low", "close"]
    for col in price_cols + ["volume"]:
        if col in df.columns and not pd.api.types.is_numeric_dtype(df[col]):
            violations.append(f"{col} is not numeric")
            return
    for col in price_cols + ["volume"]:
        non_finite = int(df[col].isna().sum() + np.isinf(df[col].to_numpy(dtype="float64")).sum())
        if non_finite:
            violations.append(f"{col} has {non_finite} non-finite values")
    if (df[price_cols] <= 0).any().any():
        violations.append("non-positive prices present")
    if (df["high"] < df[["open", "close"]].max(axis=1)).any():
        violations.append("high < max(open, close)")
    if (df["low"] > df[["open", "close"]].min(axis=1)).any():
        violations.append("low > min(open, close)")


def _validate_volume(df: pd.DataFrame, violations: list[str]) -> None:
    if (df["volume"] < 0).any():
        violations.append("negative volume present")


def _anomalies(df: pd.DataFrame, violations: list[str]) -> None:
    known = set(df["symbol"]) & ALLOWED_SYMBOLS
    unknown = sorted(set(df["symbol"]) - ALLOWED_SYMBOLS)
    if unknown:
        violations.append(f"symbols outside allowed set: {unknown}")
    for symbol in sorted(known):
        sub = df[df["symbol"] == symbol].sort_values("timestamp", kind="stable")
        if sub["timestamp"].duplicated().any():
            violations.append(f"{symbol}: duplicate timestamps")
        minute = sub["timestamp"].dt.hour * 60 + sub["timestamp"].dt.minute
        valid_mins = set(session.bar_time_to_minutes(t) for t in session.BAR_TIMES)
        outside = sub[~minute.isin(valid_mins)]
        if len(outside):
            violations.append(f"{symbol}: bars outside canonical 30m session grid")
        expected = {session.bar_time_to_minutes(t) for t in session.BAR_TIMES}
        for trade_date, day in sub.assign(_minute=minute).groupby("trade_date", sort=True):
            observed = set(day["_minute"].astype(int))
            if observed != expected or len(day) != len(expected):
                missing = sorted(expected - observed)
                formatted = [f"{value // 60:02d}:{value % 60:02d}" for value in missing]
                violations.append(
                    f"{symbol} {trade_date}: incomplete canonical session; "
                    f"rows={len(day)}, missing={formatted}"
                )


def validate_schema(df: pd.DataFrame) -> list[str]:
    """Return the list of contract violations; empty list means valid."""
    violations: list[str] = []
    missing = [c for c in REQUIRED_COLUMNS if c not in df.columns]
    if missing:
        violations.append(f"missing columns: {missing}")
        return violations
    _validate_timestamps(df, violations)
    _validate_ohlc(df, violations)
    _validate_volume(df, violations)
    _anomalies(df, violations)
    return violations


def _normalize(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    out["timestamp"] = pd.to_datetime(out["timestamp"], utc=False)
    for col in NUMERIC_COLUMNS:
        if col in out.columns and not pd.api.types.is_numeric_dtype(out[col]):
            out[col] = pd.to_numeric(out[col], errors="coerce")
    return out


def load_split_frames(split_dir: str | Path, filenames: dict[str, str]) -> dict[str, pd.DataFrame]:
    """Load validated 30m split parquets keyed by label."""
    split_dir = Path(split_dir)
    frames = {}
    for label, filename in filenames.items():
        path = split_dir / filename
        if not path.is_file():
            raise FileNotFoundError(f"Split file not found: {path}")
        df = _normalize(pd.read_parquet(path))
        violations = validate_schema(df)
        if violations:
            raise DataContractError(violations)
        frames[label] = df.sort_values(["symbol", "timestamp"], kind="stable").reset_index(drop=True)
    return frames


def combine_splits(frames: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """Concatenate splits chronologically per symbol with a ``split`` label column."""
    parts = []
    for label, frame in frames.items():
        part = frame.copy()
        part["split"] = label
        parts.append(part)
    combined = pd.concat(parts, ignore_index=True)
    combined = combined.sort_values(["symbol", "trade_date", "timestamp"], kind="stable").reset_index(drop=True)
    return combined
