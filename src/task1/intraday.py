"""Validation and cutoff-safe features for an optional canonical 30m release."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import time
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pyarrow.parquet as parquet
import yaml

from .contracts import IntradaySettings
from .data import (
    ALLOWED_SYMBOLS,
    FORBIDDEN_COLUMNS,
    REQUIRED_COLUMNS,
    assert_parquet_signature,
    sha256_file,
)
from .features import FeatureSet
from .target import close_tick_parity


@dataclass(frozen=True)
class PredictionCutoff:
    """Approved point-in-time boundary loaded from the shared team config."""

    timezone: str
    scheduled_time: time

    def for_trade_date(self, trade_date: Any) -> pd.Timestamp:
        date_value = pd.Timestamp(trade_date).normalize()
        localized = date_value.tz_localize(self.timezone)
        return localized + pd.Timedelta(
            hours=self.scheduled_time.hour,
            minutes=self.scheduled_time.minute,
            seconds=self.scheduled_time.second,
        )


@dataclass(frozen=True)
class IntradayDataSummary:
    """Auditable identity and coverage information for one 30m input file."""

    rows: int
    symbols: dict[str, int]
    start_date: str
    end_date: str
    first_timestamp: str
    last_timestamp: str
    interval: str
    timezone: str
    sha256: str

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


@dataclass(frozen=True)
class IntradayFeatureSet:
    """One cutoff-safe feature row per symbol and target trade date."""

    frame: pd.DataFrame
    feature_columns: tuple[str, ...]
    audit: pd.DataFrame


def load_prediction_cutoff(config_path: Path) -> PredictionCutoff:
    """Load the shared timezone and scheduled prediction time without duplicating them."""

    raw = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
    timezone = raw.get("data", {}).get("timezone")
    scheduled = raw.get("prediction", {}).get("scheduled_time")
    if not isinstance(timezone, str) or not timezone:
        raise ValueError("Shared config must define data.timezone")
    if not isinstance(scheduled, str):
        raise ValueError("Shared config must define prediction.scheduled_time")
    try:
        scheduled_time = time.fromisoformat(scheduled)
    except ValueError as error:
        raise ValueError(
            "prediction.scheduled_time must be an ISO time such as 15:45:00"
        ) from error
    return PredictionCutoff(timezone=timezone, scheduled_time=scheduled_time)


def _timezone_aware_series(
    values: pd.Series, *, field: str, target_timezone: str
) -> pd.Series:
    timestamps: list[pd.Timestamp] = []
    for value in values:
        try:
            timestamp = pd.Timestamp(value)
        except (TypeError, ValueError) as error:
            raise ValueError(f"{field} contains an invalid timestamp: {value!r}") from error
        if timestamp.tzinfo is None or timestamp.utcoffset() is None:
            raise ValueError(f"{field} must be timezone-aware")
        timestamps.append(timestamp.tz_convert(target_timezone))
    return pd.Series(pd.DatetimeIndex(timestamps), index=values.index, name=field)


def validate_intraday_frame(
    frame: pd.DataFrame, *, timezone: str
) -> pd.DataFrame:
    """Validate canonical model-ready 30m bars and return a sorted copy."""

    missing = [column for column in REQUIRED_COLUMNS if column not in frame.columns]
    if missing:
        raise ValueError(f"Intraday dataset is missing required columns: {missing}")

    forbidden = sorted(FORBIDDEN_COLUMNS & set(frame.columns))
    if forbidden:
        raise ValueError(f"Intraday dataset contains downstream columns: {forbidden}")

    required_nulls = {
        column: int(frame[column].isna().sum())
        for column in REQUIRED_COLUMNS
        if frame[column].isna().any()
    }
    if required_nulls:
        raise ValueError(f"Intraday required columns contain nulls: {required_nulls}")

    symbols = set(frame["symbol"].astype(str).unique())
    if symbols != ALLOWED_SYMBOLS:
        raise ValueError(
            f"Expected exactly {sorted(ALLOWED_SYMBOLS)}, found {sorted(symbols)}"
        )
    if set(frame["interval"].astype(str).unique()) != {"30m"}:
        raise ValueError("Task 1 intraday input must contain interval=30m only")
    if set(frame["market"].astype(str).unique()) != {"SET"}:
        raise ValueError("Task 1 intraday input expects market=SET")
    if set(frame["currency"].astype(str).unique()) != {"THB"}:
        raise ValueError("Task 1 intraday input expects currency=THB")

    completion_values = set(frame["is_complete"].unique())
    if not completion_values <= {True, False}:
        raise ValueError("Intraday is_complete must contain boolean values only")
    if not frame["is_complete"].all():
        raise ValueError("Incomplete intraday bars are not allowed in model-ready input")

    normalized = frame.copy()
    normalized["timestamp"] = _timezone_aware_series(
        normalized["timestamp"], field="timestamp", target_timezone=timezone
    )
    normalized["retrieved_at"] = _timezone_aware_series(
        normalized["retrieved_at"], field="retrieved_at", target_timezone="UTC"
    )
    normalized["trade_date"] = pd.to_datetime(
        normalized["trade_date"], errors="raise"
    ).dt.normalize()

    local_dates = normalized["timestamp"].dt.tz_localize(None).dt.normalize()
    if not (local_dates == normalized["trade_date"]).all():
        raise ValueError(
            "Intraday timestamp local date must equal trade_date for every row"
        )

    key = ["symbol", "interval", "timestamp"]
    duplicate_count = int(normalized.duplicated(key).sum())
    if duplicate_count:
        raise ValueError(
            f"Intraday dataset contains {duplicate_count} duplicate primary keys"
        )

    numeric = {
        column: pd.to_numeric(normalized[column], errors="raise")
        for column in ("open", "high", "low", "close", "volume")
    }
    if any(
        not np.isfinite(values.to_numpy(dtype=float)).all()
        for values in numeric.values()
    ):
        raise ValueError("Intraday OHLCV values must be finite")
    if any((numeric[column] <= 0).any() for column in ("open", "high", "low", "close")):
        raise ValueError("Intraday prices must be positive")
    if (numeric["volume"] < 0).any():
        raise ValueError("Intraday volume cannot be negative")
    if not (
        (numeric["low"] <= numeric["open"])
        & (numeric["open"] <= numeric["high"])
        & (numeric["low"] <= numeric["close"])
        & (numeric["close"] <= numeric["high"])
    ).all():
        raise ValueError("Intraday dataset contains invalid OHLC ranges")
    for column, values in numeric.items():
        normalized[column] = values

    normalized = normalized.sort_values(key, kind="stable").reset_index(drop=True)
    for symbol, group in normalized.groupby("symbol", sort=False):
        if not group["timestamp"].is_monotonic_increasing:
            raise ValueError(f"Intraday rows are not chronological for {symbol}")
    return normalized


def load_intraday_dataset(
    path: Path,
    *,
    timezone: str,
    expected_sha256: str | None = None,
) -> tuple[pd.DataFrame, IntradayDataSummary]:
    """Read, checksum, and validate canonical 30m Parquet data."""

    path = path.resolve()
    if not path.is_file():
        raise FileNotFoundError(path)
    assert_parquet_signature(path)
    checksum = sha256_file(path)
    if expected_sha256 and checksum.lower() != expected_sha256.lower():
        raise ValueError(
            "Intraday dataset checksum mismatch: "
            f"expected {expected_sha256}, got {checksum}"
        )
    frame = validate_intraday_frame(parquet.read_table(path).to_pandas(), timezone=timezone)
    summary = IntradayDataSummary(
        rows=len(frame),
        symbols={
            str(symbol): int(count)
            for symbol, count in frame["symbol"].value_counts().sort_index().items()
        },
        start_date=frame["trade_date"].min().date().isoformat(),
        end_date=frame["trade_date"].max().date().isoformat(),
        first_timestamp=frame["timestamp"].min().isoformat(),
        last_timestamp=frame["timestamp"].max().isoformat(),
        interval="30m",
        timezone=timezone,
        sha256=checksum,
    )
    return frame, summary


def _feature_row(
    group: pd.DataFrame,
    cutoff_at: pd.Timestamp,
    *,
    include_sequence_features: bool,
) -> dict[str, float]:
    first = group.iloc[0]
    last = group.iloc[-1]
    first_open = float(first["open"])
    latest_close = float(last["close"])
    intraday_high = float(group["high"].max())
    intraday_low = float(group["low"].min())
    closes = group["close"].astype(float)
    returns = closes.pct_change(fill_method=None).dropna()
    volume = group["volume"].astype(float)
    typical_price = (
        group["high"].astype(float)
        + group["low"].astype(float)
        + group["close"].astype(float)
    ) / 3.0
    volume_sum = float(volume.sum())
    vwap_proxy = (
        float(np.average(typical_price, weights=volume))
        if volume_sum > 0
        else float(typical_price.mean())
    )
    range_width = intraday_high - intraday_low
    latest_end = last["bar_end"]
    latest_parity = close_tick_parity(
        latest_close, trade_date=last["trade_date"]
    )
    first_parity = close_tick_parity(
        first_open, trade_date=first["trade_date"]
    )
    row = {
        "intraday_bar_count": float(len(group)),
        "intraday_first_open": first_open,
        "intraday_latest_close": latest_close,
        "intraday_return_from_open": latest_close / first_open - 1.0,
        "intraday_range_pct": range_width / first_open,
        "intraday_latest_close_location": (
            (latest_close - intraday_low) / range_width if range_width else 0.5
        ),
        "intraday_realized_volatility": float(
            np.sqrt(np.square(returns.to_numpy(dtype=float)).sum())
        ),
        "intraday_last_bar_return": float(last["close"] / last["open"] - 1.0),
        "intraday_log_cumulative_volume": float(np.log1p(volume_sum)),
        "intraday_vwap_proxy": vwap_proxy,
        "intraday_latest_tick_parity": float(latest_parity),
        "intraday_tick_change_parity": float(first_parity ^ latest_parity),
        "intraday_minutes_to_cutoff": float(
            (cutoff_at - latest_end).total_seconds() / 60.0
        ),
    }
    if include_sequence_features:
        tick_parities = np.asarray(
            [
                close_tick_parity(price, trade_date=trade_date)
                for price, trade_date in zip(
                    group["close"], group["trade_date"], strict=True
                )
            ],
            dtype=float,
        )
        tick_switches = np.not_equal(
            tick_parities[1:], tick_parities[:-1]
        ).astype(float)
        latest_parity_streak = 1
        for parity in tick_parities[-2::-1]:
            if parity != tick_parities[-1]:
                break
            latest_parity_streak += 1
        row.update(
            {
                "intraday_penultimate_tick_parity": float(
                    tick_parities[-2] if len(tick_parities) > 1 else tick_parities[-1]
                ),
                "intraday_odd_tick_ratio": float(tick_parities.mean()),
                "intraday_tick_switch_ratio": float(
                    tick_switches.mean() if len(tick_switches) else 0.0
                ),
                "intraday_last_three_odd_ratio": float(
                    tick_parities[-3:].mean()
                ),
                "intraday_latest_parity_streak": float(latest_parity_streak),
                "intraday_latest_vs_vwap_pct": latest_close / vwap_proxy - 1.0,
            }
        )
    return row


def build_intraday_features(
    frame: pd.DataFrame,
    *,
    settings: IntradaySettings,
    cutoff: PredictionCutoff,
) -> IntradayFeatureSet:
    """Aggregate complete bars whose computed end time is at or before cutoff."""

    if not settings.enabled:
        raise ValueError("Intraday feature construction requires task1.intraday.enabled=true")
    if not settings.availability_approved:
        raise ValueError(
            "Intraday availability is not approved; set availability_approved=true "
            "only after source, bar semantics, and cutoff readiness pass team review"
        )
    if settings.bar_minutes != 30:
        raise ValueError("Task 1 intraday features require 30-minute bars")
    if settings.timestamp_semantics != "start":
        raise ValueError(
            "Task 1 intraday timestamp must represent the start of each bar"
        )

    working = frame.copy()
    working["bar_end"] = working["timestamp"] + pd.Timedelta(
        minutes=settings.bar_minutes
    )
    feature_rows: list[dict[str, Any]] = []
    audit_rows: list[dict[str, Any]] = []
    for (symbol, trade_date), group in working.groupby(
        ["symbol", "trade_date"], sort=True
    ):
        group = group.sort_values("timestamp", kind="stable")
        cutoff_at = cutoff.for_trade_date(trade_date)
        usable = group[group["bar_end"] <= cutoff_at].copy()
        audit_rows.append(
            {
                "symbol": str(symbol),
                "trade_date": pd.Timestamp(trade_date),
                "source_rows": int(len(group)),
                "usable_rows": int(len(usable)),
                "excluded_after_cutoff": int(len(group) - len(usable)),
                "cutoff_at": cutoff_at,
                "first_bar_start": (
                    pd.NaT if usable.empty else usable["timestamp"].min()
                ),
                "last_bar_end": pd.NaT if usable.empty else usable["bar_end"].max(),
            }
        )
        if len(usable) < settings.minimum_bars_per_day:
            continue
        row = {"symbol": str(symbol), "trade_date": pd.Timestamp(trade_date)}
        row.update(
            _feature_row(
                usable,
                cutoff_at,
                include_sequence_features=settings.include_sequence_features,
            )
        )
        feature_rows.append(row)

    if not feature_rows:
        raise ValueError("No intraday trade date has enough complete bars before cutoff")
    feature_frame = pd.DataFrame(feature_rows).sort_values(
        ["symbol", "trade_date"], kind="stable"
    ).reset_index(drop=True)
    feature_columns = tuple(
        column
        for column in feature_frame.columns
        if column not in {"symbol", "trade_date"}
    )
    matrix = feature_frame.loc[:, feature_columns].to_numpy(dtype=float)
    if not np.isfinite(matrix).all():
        raise ValueError("Intraday feature matrix contains non-finite values")
    audit = pd.DataFrame(audit_rows).sort_values(
        ["symbol", "trade_date"], kind="stable"
    ).reset_index(drop=True)
    return IntradayFeatureSet(
        frame=feature_frame,
        feature_columns=feature_columns,
        audit=audit,
    )


def combine_daily_and_intraday_features(
    daily: FeatureSet,
    intraday: IntradayFeatureSet,
    *,
    include_overnight_gap_feature: bool = False,
) -> tuple[FeatureSet, int]:
    """Inner-join same-date cutoff features to prior-day daily features."""

    before = len(daily.frame)
    combined = daily.frame.merge(
        intraday.frame,
        on=["symbol", "trade_date"],
        how="inner",
        validate="one_to_one",
    )
    if combined.empty:
        raise ValueError("Daily and intraday feature dates do not overlap")
    combined["intraday_latest_vs_previous_close"] = (
        combined["intraday_latest_close"] / combined["previous_close"] - 1.0
    )
    overnight_columns: tuple[str, ...] = ()
    if include_overnight_gap_feature:
        # Previous close is shifted by one completed daily row. The first
        # intraday open is known on the target date before the 15:45 cutoff.
        combined["overnight_gap_pct"] = (
            combined["intraday_first_open"] / combined["previous_close"] - 1.0
        )
        overnight_columns = ("overnight_gap_pct",)
    feature_columns = (
        *daily.feature_columns,
        *intraday.feature_columns,
        "intraday_latest_vs_previous_close",
        *overnight_columns,
    )
    matrix = combined.loc[:, feature_columns].to_numpy(dtype=float)
    if not np.isfinite(matrix).all():
        raise ValueError("Combined daily/intraday feature matrix contains non-finite values")
    combined = combined.sort_values(
        ["symbol", "trade_date"], kind="stable"
    ).reset_index(drop=True)
    return (
        FeatureSet(
            frame=combined,
            feature_columns=feature_columns,
            dropped_warmup_rows=daily.dropped_warmup_rows,
        ),
        before - len(combined),
    )
