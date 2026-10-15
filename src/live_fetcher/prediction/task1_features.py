"""Strict adapter from verified snapshot inputs to the frozen Task 1 schema."""

from __future__ import annotations

from datetime import date, datetime, time
import json
import math
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pandas as pd


THAI = ZoneInfo("Asia/Bangkok")
SYMBOLS = ("ADVANC", "KBANK", "BBL", "KTB", "SCB", "TRUE", "TTB")


class Task1FeatureError(ValueError):
    """The supplied snapshot cannot safely satisfy the frozen Task 1 input."""


def _schema_features() -> tuple[str, ...]:
    schema_path = (Path(__file__).resolve().parents[1] / "model_bundles" / "task1"
                   / "coursework-v1" / "feature_schema.json")
    payload = json.loads(schema_path.read_text(encoding="utf-8"))
    features = tuple(payload.get("features", ()))
    if len(features) != 47 or len(set(features)) != 47:
        raise Task1FeatureError("frozen Task 1 feature schema is invalid")
    return features


def _provenance(frame: Any, *, source: str, quality: str, kind: str | None = None) -> None:
    if not source or not quality:
        raise Task1FeatureError("selected source and quality are required")
    required = {"source", "data_quality"}
    if kind is not None:
        required.add("data_kind")
    missing = required - set(frame.columns)
    if missing:
        raise Task1FeatureError(f"provenance columns missing: {sorted(missing)}")
    if frame[list(required)].isna().any().any():
        raise Task1FeatureError("source provenance or quality is missing")
    if set(frame.source.dropna().astype(str)) != {source}:
        raise Task1FeatureError("mixed or unexpected source provenance")
    if set(frame.data_quality.dropna().astype(str)) != {quality} or quality != "healthy":
        raise Task1FeatureError("source quality is not healthy")
    if kind is not None and set(frame.data_kind.dropna().astype(str)) != {kind}:
        raise Task1FeatureError("data kind does not match the Task 1 contract")


def _require_latest_session(frame: Any, name: str, expected: date) -> None:
    if not {"symbol", "trade_date"}.issubset(frame.columns):
        raise Task1FeatureError(f"{name} requires symbol and trade_date")
    if set(frame.symbol.astype(str)) != set(SYMBOLS):
        raise Task1FeatureError(f"{name} must cover all seven symbols")
    dates = pd.to_datetime(frame.trade_date, errors="coerce")
    if dates.isna().any() or dates.dt.tz is not None or not dates.eq(dates.dt.normalize()).all():
        raise Task1FeatureError(f"{name} has invalid trade dates")
    latest = frame.assign(_session_date=dates).groupby("symbol")._session_date.max()
    if set(latest.index.astype(str)) != set(SYMBOLS) or not latest.eq(pd.Timestamp(expected)).all():
        raise Task1FeatureError(f"{name} must include the immediately preceding SET session ({expected})")


def build_task1_features(
    bars: Any,
    history: Any,
    daily_history: Any,
    *,
    symbol: str,
    trade_date: date,
    cutoff_at: datetime,
    bar_source: str,
    history_source: str,
    outcome_source: str,
) -> dict[str, float]:
    """Build one symbol's 47 values from complete, source-consistent inputs.

    ``bars`` must contain verified True1mBar rows for all seven symbols.
    Historical feature and close sources are explicit so callers cannot mix
    outcome providers. This function does not load or infer any source data.
    """
    if symbol not in SYMBOLS:
        raise Task1FeatureError("symbol is outside the frozen pooled universe")
    if not isinstance(trade_date, date) or isinstance(trade_date, datetime):
        raise Task1FeatureError("trade_date must be a calendar date")
    if cutoff_at.tzinfo is None:
        raise Task1FeatureError("cutoff must be timezone-aware")
    expected_cutoff = datetime.combine(trade_date, time(15, 45), tzinfo=THAI)
    if cutoff_at.astimezone(THAI) != expected_cutoff:
        raise Task1FeatureError("Task 1 cutoff must be exactly 15:45 Asia/Bangkok")
    _provenance(bars, source=bar_source, quality="healthy", kind="true_1m_bar")
    _provenance(history, source=history_source, quality="healthy")
    _provenance(daily_history, source=outcome_source, quality="healthy")
    try:
        from .prediction_schedule import previous_trading_day
        from .trading_calendar import load_calendar

        previous_session = previous_trading_day(trade_date, load_calendar())
    except Exception as error:
        raise Task1FeatureError(f"SET calendar unavailable: {type(error).__name__}") from error
    _require_latest_session(daily_history, "daily close history", previous_session)
    _require_latest_session(history, "feature parity history", previous_session)
    required_bar_fields = {
        "symbol", "bar_end", "timestamp", "bar_minutes", "is_complete",
        "timezone_verified", "last_source_end", "open", "high", "low", "close",
    }
    missing = required_bar_fields - set(bars.columns)
    if missing:
        raise Task1FeatureError(f"verified bar fields missing: {sorted(missing)}")
    if set(bars.symbol.astype(str)) != set(SYMBOLS):
        raise Task1FeatureError("complete seven-symbol bar coverage is required")
    if not bars.bar_minutes.eq(1).all() or not bars.is_complete.eq(True).all():
        raise Task1FeatureError("only complete True1mBar rows are accepted")
    if not bars.timezone_verified.eq(True).all():
        raise Task1FeatureError("bar timezone is not verified")
    ends = pd.to_datetime(bars.bar_end, errors="coerce")
    if ends.isna().any() or ends.dt.tz is None:
        raise Task1FeatureError("bar end must have a verified timezone")
    local_ends = ends.dt.tz_convert(THAI)
    if (local_ends.dt.date != trade_date).any() or (local_ends > expected_cutoff).any():
        raise Task1FeatureError("bar is outside the prediction day or cutoff")
    if (local_ends.dt.second != 0).any() or (local_ends.dt.microsecond != 0).any():
        raise Task1FeatureError("off-grid minute end")
    if bars.duplicated(["symbol", "bar_end"]).any():
        raise Task1FeatureError("duplicate symbol/minute bars")

    try:
        from src.task1.submission.snapshot import build_snapshot

        snapshot = build_snapshot(bars, history, daily_history, trade_date.isoformat())
    except Exception as error:
        raise Task1FeatureError(f"snapshot rejected: {type(error).__name__}: {error}") from error
    features = _schema_features()
    missing_features = set(features) - set(snapshot.columns)
    if missing_features:
        raise Task1FeatureError(f"frozen snapshot is missing features: {sorted(missing_features)}")
    if symbol not in set(snapshot.symbol.astype(str)):
        raise Task1FeatureError("requested symbol is missing from pooled snapshot")
    selected = snapshot.loc[snapshot.symbol.astype(str) == symbol]
    if len(selected) != 1:
        raise Task1FeatureError("snapshot must contain exactly one requested symbol")
    row = selected.iloc[0]
    if row.max_used_end > expected_cutoff:
        raise Task1FeatureError("snapshot used data after the feature cutoff")
    values = {name: float(row[name]) for name in features}
    if not all(math.isfinite(value) for value in values.values()):
        raise Task1FeatureError("snapshot contains missing or non-finite feature values")
    return values
