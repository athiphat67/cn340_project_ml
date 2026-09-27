"""Build one-session-ahead training rows from the frozen Task 1 dataset."""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pyarrow.dataset as ds

from ..minute_research.data import sha256
from ..pooled_flip_v3.features import SYMBOLS, profile_columns
from ..target import close_tick_parity

SELECTION = Path(__file__).resolve().parents[1] / "submission" / "selection.json"
CONFIG = Path(__file__).with_name("config.json")
FEATURES = profile_columns("pooled")
PRIMARY_SYMBOLS = ("ADVANC", "KBANK")


def load_config() -> dict:
    return json.loads(CONFIG.read_text(encoding="utf-8"))


def read_frozen_inputs(features_path: str | Path, daily_path: str | Path):
    """Read checksum-pinned Development rows, applying the sealed-date filter first."""
    features_path, daily_path = Path(features_path), Path(daily_path)
    selection = json.loads(SELECTION.read_text(encoding="utf-8"))
    config = load_config()
    if config["sealed_start"] != selection["sealed_start"]:
        raise ValueError("Pre-open sealed boundary must match the frozen Task 1 contract")
    for path, expected in (
        (features_path, selection["features_sha256"]),
        (daily_path, selection["daily_sha256"]),
    ):
        if sha256(path) != expected:
            raise ValueError(f"Frozen input checksum mismatch: {path}")

    predicate = ds.field("trade_date") < pd.Timestamp(config["sealed_start"])
    features = ds.dataset(features_path, format="parquet").to_table(
        filter=predicate
    ).to_pandas()
    daily = ds.dataset(daily_path, format="parquet").to_table(
        filter=predicate
    ).to_pandas()
    return features, daily, selection, config


def _check_date_column(frame: pd.DataFrame, name: str) -> pd.Series:
    if name not in frame:
        raise ValueError(f"Missing {name} column")
    dates = pd.to_datetime(frame[name])
    if dates.dt.tz is not None or not dates.eq(dates.dt.normalize()).all():
        raise ValueError(f"{name} must contain timezone-naive dates at midnight")
    return dates


def make_next_session_rows(
    features: pd.DataFrame,
    daily: pd.DataFrame,
    *,
    sealed_start: str | pd.Timestamp,
    feature_cutoff: str = "15:45",
    timezone: str = "Asia/Bangkok",
) -> pd.DataFrame:
    """Pair each completed feature snapshot with the following session's close label.

    The label is the next observed official daily session for that symbol. The
    feature row is strictly from the immediately preceding daily session.
    """
    required_features = {"symbol", "trade_date", "cutoff", "max_used_end", "cutoff_parity", *FEATURES}
    required_daily = {"symbol", "trade_date", "close"}
    if not required_features.issubset(features.columns):
        raise ValueError(f"Missing feature columns: {sorted(required_features - set(features.columns))}")
    if not required_daily.issubset(daily.columns):
        raise ValueError(f"Missing daily columns: {sorted(required_daily - set(daily.columns))}")
    features = features.copy()
    daily = daily.copy()
    sealed_start = pd.Timestamp(sealed_start)
    features["trade_date"] = _check_date_column(features, "trade_date")
    daily["trade_date"] = _check_date_column(daily, "trade_date")
    if features.duplicated(["symbol", "trade_date"]).any():
        raise ValueError("Duplicate feature rows")
    if daily.duplicated(["symbol", "trade_date"]).any():
        raise ValueError("Duplicate daily rows")
    if set(features.symbol) != set(SYMBOLS):
        raise ValueError("Training features must cover all seven configured symbols")
    if (features.trade_date >= sealed_start).any() or (daily.trade_date >= sealed_start).any():
        raise ValueError("Sealed dates are not allowed in training")
    if not features.cutoff_parity.isin([0, 1]).all():
        raise ValueError("Invalid feature-day cutoff parity")

    cutoff = pd.to_datetime(features.cutoff)
    max_used = pd.to_datetime(features.max_used_end)
    if cutoff.dt.tz is None or max_used.dt.tz is None:
        raise ValueError("Feature cutoff timestamps must include a timezone")
    cutoff = cutoff.dt.tz_convert(timezone)
    max_used = max_used.dt.tz_convert(timezone)
    expected_cutoff = features.trade_date.dt.tz_localize(timezone) + pd.Timedelta(f"{feature_cutoff}:00")
    if not cutoff.eq(expected_cutoff).all() or (max_used > cutoff).any():
        raise ValueError("Feature row violates the 15:45 availability contract")

    feature_columns = list(dict.fromkeys(
        ["symbol", "trade_date", "cutoff", "max_used_end", "cutoff_parity", *FEATURES]
    ))
    rows = []
    for symbol in PRIMARY_SYMBOLS:
        stock_daily = daily.loc[daily.symbol == symbol, ["symbol", "trade_date", "close"]].copy()
        stock_daily = stock_daily.sort_values("trade_date")
        stock_daily["feature_date"] = stock_daily.trade_date.shift(1)
        stock_daily["next_target"] = [
            close_tick_parity(price, trade_date=day)
            for price, day in zip(stock_daily.close, stock_daily.trade_date, strict=True)
        ]
        stock_daily["previous_target"] = stock_daily.next_target.shift(1)
        stock_features = features.loc[features.symbol == symbol, feature_columns].copy()
        paired = stock_daily.merge(
            stock_features,
            left_on=["symbol", "feature_date"],
            right_on=["symbol", "trade_date"],
            how="inner",
            validate="one_to_one",
            suffixes=("_target", "_feature"),
        )
        if paired.empty:
            raise ValueError(f"No adjacent feature/label rows for {symbol}")
        if (paired.trade_date_feature >= paired.trade_date_target).any():
            raise ValueError("Training feature is not strictly earlier than its target")
        if not paired.cutoff_parity.isin([0, 1]).all():
            raise ValueError(f"Invalid cutoff parity for {symbol}")
        paired["next_flip_target"] = paired.next_target.astype(int) ^ paired.cutoff_parity.astype(int)
        paired["target_date"] = paired.trade_date_target
        paired["feature_date"] = paired.trade_date_feature
        rows.append(paired[["symbol", "target_date", "feature_date", "next_target", "next_flip_target", "previous_target", *FEATURES]])

    result = pd.concat(rows, ignore_index=True).sort_values(["target_date", "symbol"]).reset_index(drop=True)
    if result.duplicated(["symbol", "target_date"]).any():
        raise ValueError("Duplicate next-session training rows")
    return result
