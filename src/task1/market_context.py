"""Cutoff-safe SET, SET50, and sector context features for Task 1."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pyarrow.parquet as parquet

from .contracts import MarketContextSettings
from .data import assert_parquet_signature, sha256_file
from .features import FeatureSet
from .intraday import PredictionCutoff


CONTEXT_SYMBOLS = frozenset({"SET", "SET50", "BANK", "ICT"})
SECTOR_BY_SYMBOL = {"KBANK": "BANK", "ADVANC": "ICT"}
REQUIRED_COLUMNS = (
    "timestamp",
    "trade_date",
    "context_symbol",
    "source",
    "source_symbol",
    "market",
    "currency",
    "interval",
    "open",
    "high",
    "low",
    "close",
    "is_complete",
    "retrieved_at",
    "raw_record_id",
)
BASE_FEATURES = (
    "return_from_open",
    "range_pct",
    "latest_close_location",
    "realized_volatility",
    "last_bar_return",
    "overnight_gap_pct",
)


@dataclass(frozen=True)
class MarketContextSummary:
    rows: int
    context_symbols: dict[str, int]
    start_date: str
    end_date: str
    interval: str
    timezone: str
    sha256: str

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


@dataclass(frozen=True)
class MarketContextFeatureSet:
    frame: pd.DataFrame
    feature_columns: tuple[str, ...]
    audit: pd.DataFrame


def _aware_series(
    values: pd.Series, *, field: str, timezone: str
) -> pd.Series:
    parsed: list[pd.Timestamp] = []
    for value in values:
        timestamp = pd.Timestamp(value)
        if timestamp.tzinfo is None or timestamp.utcoffset() is None:
            raise ValueError(f"Market context {field} must be timezone-aware")
        parsed.append(timestamp.tz_convert(timezone))
    return pd.Series(pd.DatetimeIndex(parsed), index=values.index, name=field)


def validate_market_context_frame(
    frame: pd.DataFrame, *, timezone: str
) -> pd.DataFrame:
    missing = [column for column in REQUIRED_COLUMNS if column not in frame.columns]
    if missing:
        raise ValueError(f"Market context is missing required columns: {missing}")
    required_nulls = {
        column: int(frame[column].isna().sum())
        for column in REQUIRED_COLUMNS
        if frame[column].isna().any()
    }
    if required_nulls:
        raise ValueError(f"Market context required columns contain nulls: {required_nulls}")

    normalized = frame.copy()
    normalized["timestamp"] = _aware_series(
        normalized["timestamp"], field="timestamp", timezone=timezone
    )
    normalized["retrieved_at"] = _aware_series(
        normalized["retrieved_at"], field="retrieved_at", timezone="UTC"
    )
    normalized["trade_date"] = pd.to_datetime(
        normalized["trade_date"], errors="raise"
    ).dt.normalize()
    if set(normalized["context_symbol"].astype(str)) != CONTEXT_SYMBOLS:
        raise ValueError(
            "Market context expects exactly "
            f"{sorted(CONTEXT_SYMBOLS)}"
        )
    if set(normalized["interval"].astype(str)) != {"30m"}:
        raise ValueError("Market context interval must be 30m")
    if set(normalized["market"].astype(str)) != {"SET"}:
        raise ValueError("Market context market must be SET")
    if set(normalized["currency"].astype(str)) != {"THB"}:
        raise ValueError("Market context currency must be THB")
    if not normalized["is_complete"].all():
        raise ValueError("Incomplete market-context bars are not allowed")

    local_dates = normalized["timestamp"].dt.tz_localize(None).dt.normalize()
    if not (local_dates == normalized["trade_date"]).all():
        raise ValueError("Market context timestamp date must equal trade_date")
    if not (
        normalized["timestamp"].dt.minute.isin([0, 30])
        & normalized["timestamp"].dt.second.eq(0)
    ).all():
        raise ValueError("Market context timestamps must align to 30-minute boundaries")
    key = ["context_symbol", "interval", "timestamp"]
    duplicates = int(normalized.duplicated(key).sum())
    if duplicates:
        raise ValueError(f"Market context contains {duplicates} duplicate keys")

    numeric = {
        column: pd.to_numeric(normalized[column], errors="raise")
        for column in ("open", "high", "low", "close")
    }
    if any(
        not np.isfinite(values.to_numpy(dtype=float)).all()
        for values in numeric.values()
    ):
        raise ValueError("Market context OHLC values must be finite")
    if any((values <= 0).any() for values in numeric.values()):
        raise ValueError("Market context OHLC values must be positive")
    if not (
        (numeric["low"] <= numeric["open"])
        & (numeric["open"] <= numeric["high"])
        & (numeric["low"] <= numeric["close"])
        & (numeric["close"] <= numeric["high"])
    ).all():
        raise ValueError("Market context contains invalid OHLC ranges")
    for column, values in numeric.items():
        normalized[column] = values.astype(float)
    if normalized["raw_record_id"].duplicated().any():
        raise ValueError("Market context raw_record_id must be unique")
    return normalized.sort_values(key, kind="stable").reset_index(drop=True)


def load_market_context_dataset(
    path: Path,
    *,
    timezone: str,
    expected_sha256: str | None = None,
) -> tuple[pd.DataFrame, MarketContextSummary]:
    path = path.resolve()
    if not path.is_file():
        raise FileNotFoundError(path)
    assert_parquet_signature(path)
    checksum = sha256_file(path)
    if expected_sha256 and checksum.lower() != expected_sha256.lower():
        raise ValueError(
            "Market context checksum mismatch: "
            f"expected {expected_sha256}, got {checksum}"
        )
    frame = validate_market_context_frame(
        parquet.read_table(path).to_pandas(), timezone=timezone
    )
    return frame, MarketContextSummary(
        rows=len(frame),
        context_symbols={
            str(symbol): int(count)
            for symbol, count in frame["context_symbol"]
            .value_counts()
            .sort_index()
            .items()
        },
        start_date=frame["trade_date"].min().date().isoformat(),
        end_date=frame["trade_date"].max().date().isoformat(),
        interval="30m",
        timezone=timezone,
        sha256=checksum,
    )


def _context_row(
    usable: pd.DataFrame,
    *,
    previous_close: float,
) -> dict[str, float]:
    first = usable.iloc[0]
    last = usable.iloc[-1]
    first_open = float(first["open"])
    latest_close = float(last["close"])
    high = float(usable["high"].max())
    low = float(usable["low"].min())
    width = high - low
    closes = usable["close"].astype(float)
    returns = closes.pct_change(fill_method=None).dropna().to_numpy(dtype=float)
    return {
        "return_from_open": latest_close / first_open - 1.0,
        "range_pct": width / first_open,
        "latest_close_location": (
            (latest_close - low) / width if width else 0.5
        ),
        "realized_volatility": float(np.sqrt(np.square(returns).sum())),
        "last_bar_return": float(last["close"] / last["open"] - 1.0),
        "overnight_gap_pct": first_open / previous_close - 1.0,
    }


def build_market_context_features(
    frame: pd.DataFrame,
    *,
    settings: MarketContextSettings,
    cutoff: PredictionCutoff,
) -> MarketContextFeatureSet:
    if not settings.enabled:
        raise ValueError("Market context feature construction requires enabled=true")
    if not settings.availability_approved:
        raise ValueError("Market context availability is not approved")

    working = frame.copy()
    working["bar_end"] = working["timestamp"] + pd.Timedelta(
        minutes=settings.bar_minutes
    )
    full_day_close = (
        working.sort_values("timestamp", kind="stable")
        .groupby(["context_symbol", "trade_date"], as_index=False)
        .tail(1)[["context_symbol", "trade_date", "close"]]
        .sort_values(["context_symbol", "trade_date"], kind="stable")
    )
    full_day_close["previous_close"] = full_day_close.groupby(
        "context_symbol", sort=False
    )["close"].shift(1)
    previous_lookup = {
        (str(row.context_symbol), pd.Timestamp(row.trade_date)): float(row.previous_close)
        for row in full_day_close.dropna(subset=["previous_close"]).itertuples()
    }

    feature_rows: list[dict[str, Any]] = []
    audit_rows: list[dict[str, Any]] = []
    for (context_symbol, trade_date), group in working.groupby(
        ["context_symbol", "trade_date"], sort=True
    ):
        group = group.sort_values("timestamp", kind="stable")
        cutoff_at = cutoff.for_trade_date(trade_date)
        usable = group[group["bar_end"] <= cutoff_at]
        previous_close = previous_lookup.get(
            (str(context_symbol), pd.Timestamp(trade_date))
        )
        audit_rows.append(
            {
                "context_symbol": str(context_symbol),
                "trade_date": pd.Timestamp(trade_date),
                "source_rows": len(group),
                "usable_rows": len(usable),
                "excluded_after_cutoff": len(group) - len(usable),
                "last_usable_bar_end": (
                    pd.NaT if usable.empty else usable["bar_end"].max()
                ),
                "has_previous_close": previous_close is not None,
            }
        )
        if usable.empty or previous_close is None:
            continue
        row: dict[str, Any] = {
            "context_symbol": str(context_symbol),
            "trade_date": pd.Timestamp(trade_date),
        }
        row.update(_context_row(usable, previous_close=previous_close))
        feature_rows.append(row)

    base = pd.DataFrame(feature_rows)
    if base.empty:
        raise ValueError("No market-context dates are usable before cutoff")
    indexed = {
        str(context_symbol): group.set_index("trade_date")
        for context_symbol, group in base.groupby("context_symbol", sort=False)
    }
    stock_rows: list[pd.DataFrame] = []
    for symbol, sector in SECTOR_BY_SYMBOL.items():
        required = ("SET", "SET50", sector)
        shared_dates = set(indexed[required[0]].index)
        for context_symbol in required[1:]:
            shared_dates &= set(indexed[context_symbol].index)
        dates = sorted(shared_dates)
        stock = pd.DataFrame({"trade_date": dates})
        stock["symbol"] = symbol
        for alias, context_symbol in (
            ("set", "SET"),
            ("set50", "SET50"),
            ("sector", sector),
        ):
            values = indexed[context_symbol].loc[dates, list(BASE_FEATURES)]
            for feature in BASE_FEATURES:
                stock[f"context_{alias}_{feature}"] = values[feature].to_numpy()
        stock_rows.append(stock)

    result = pd.concat(stock_rows, ignore_index=True).sort_values(
        ["symbol", "trade_date"], kind="stable"
    ).reset_index(drop=True)
    feature_columns = tuple(
        column for column in result.columns if column not in {"symbol", "trade_date"}
    )
    if not np.isfinite(result.loc[:, feature_columns].to_numpy(dtype=float)).all():
        raise ValueError("Market-context feature matrix contains non-finite values")
    audit = pd.DataFrame(audit_rows).sort_values(
        ["context_symbol", "trade_date"], kind="stable"
    ).reset_index(drop=True)
    return MarketContextFeatureSet(result, feature_columns, audit)


def combine_with_market_context(
    feature_set: FeatureSet,
    context: MarketContextFeatureSet,
) -> tuple[FeatureSet, int]:
    before = len(feature_set.frame)
    combined = feature_set.frame.merge(
        context.frame,
        on=["symbol", "trade_date"],
        how="inner",
        validate="one_to_one",
    )
    if combined.empty:
        raise ValueError("Task 1 rows and market-context dates do not overlap")
    relative_columns: tuple[str, ...] = ()
    if "intraday_return_from_open" in combined.columns:
        combined["relative_strength_vs_set"] = (
            combined["intraday_return_from_open"]
            - combined["context_set_return_from_open"]
        )
        combined["relative_strength_vs_set50"] = (
            combined["intraday_return_from_open"]
            - combined["context_set50_return_from_open"]
        )
        combined["relative_strength_vs_sector"] = (
            combined["intraday_return_from_open"]
            - combined["context_sector_return_from_open"]
        )
        relative_columns = (
            "relative_strength_vs_set",
            "relative_strength_vs_set50",
            "relative_strength_vs_sector",
        )
    feature_columns = (
        *feature_set.feature_columns,
        *context.feature_columns,
        *relative_columns,
    )
    if not np.isfinite(combined.loc[:, feature_columns].to_numpy(dtype=float)).all():
        raise ValueError("Combined Task 1/context feature matrix contains non-finite values")
    return (
        FeatureSet(
            frame=combined.sort_values(
                ["symbol", "trade_date"], kind="stable"
            ).reset_index(drop=True),
            feature_columns=feature_columns,
            dropped_warmup_rows=feature_set.dropped_warmup_rows,
        ),
        before - len(combined),
    )
