"""Small point-in-time feature builders for the committed Task 3 bundle.

The builder consumes only completed Oanor observations and prior rows from
``daily_outcomes``.  Missing warm-up history is a deliberate soft failure so
the prediction runner can record a degraded fallback instead of leaking data.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
import math
from statistics import stdev
from typing import Any
from zoneinfo import ZoneInfo

from .model_adapters import ModelAdapterError


THAI = ZoneInfo("Asia/Bangkok")
TASK3_FEATURES = (
    "overnight_gap",
    "previous_day_return",
    "return_5d",
    "volatility_20d",
    "open_to_cutoff_return",
    "intraday_range",
    "realized_volatility_per_bar",
    "opening30_return",
    "last30m_return",
    "close_position_20d",
    "cutoff_position_in_session_range",
)


def _price(value: Any) -> float:
    try:
        result = float(value)
    except (TypeError, ValueError) as error:
        raise ModelAdapterError("non-numeric market price") from error
    if not math.isfinite(result) or result <= 0:
        raise ModelAdapterError("invalid market price")
    return result


def _log_returns(values: list[float]) -> list[float]:
    return [math.log(right / left) for left, right in zip(values, values[1:], strict=False)]


def build_task3_features(
    storage: Any, symbol: str, origin: date, *, cutoff: time = time(15, 59),
    received_before: str | None = None,
) -> dict[str, float]:
    """Build the eleven frozen v5.2 features for one live session."""
    outcomes = [
        row for row in storage.outcome_rows(
            symbol, limit=120, before_date=origin.isoformat(), retrieved_before=received_before,
        )
        if date.fromisoformat(str(row["trade_date"])) < origin
    ]
    outcomes.sort(key=lambda row: str(row["trade_date"]))
    closes = [_price(row["close"]) for row in outcomes]
    if len(closes) < 20:
        raise ModelAdapterError(f"Task 3 needs 20 prior outcomes for {symbol}; found {len(closes)}")

    observations = storage.candle_rows(
        symbol, "1m", limit=500, trade_date=origin.isoformat(), received_before=received_before,
    )
    bars: list[tuple[datetime, float]] = []
    for row in observations:
        raw = row.get("observation_time") or row.get("source_data_time")
        if not raw:
            continue
        observed = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
        if observed.tzinfo is None:
            raise ModelAdapterError("observation timestamp has no timezone")
        observed = observed.astimezone(THAI)
        bar_end = observed + timedelta(minutes=1)
        if observed.date() == origin and bar_end.time() <= cutoff:
            if row.get("source_data_time"):
                source_time = datetime.fromisoformat(str(row["source_data_time"]).replace("Z", "+00:00"))
                if source_time.tzinfo is None or not observed <= source_time < bar_end:
                    raise ModelAdapterError("source time is inconsistent with observation minute")
            bars.append((bar_end, _price(row.get("price"))))
    bars.sort()
    if len(bars) < 30:
        raise ModelAdapterError(f"Task 3 needs 30 completed one-minute observations for {symbol}")
    timestamps = [stamp for stamp, _ in bars]
    if any(right - left != timedelta(minutes=1) for left, right in zip(timestamps, timestamps[1:])):
        raise ModelAdapterError("Task 3 one-minute context has a gap")
    prices = [value for _, value in bars]
    cutoff_price = prices[-1]
    previous_close = closes[-1]
    prior_returns = _log_returns(closes[-20:])
    realized = _log_returns(prices)
    low20, high20 = min(closes[-20:]), max(closes[-20:])
    current_low, current_high = min(prices), max(prices)
    position20 = 0.5 if high20 == low20 else (previous_close - low20) / (high20 - low20)
    current_position = 0.5 if current_high == current_low else (cutoff_price - current_low) / (current_high - current_low)
    return {
        "overnight_gap": cutoff_price / previous_close - 1.0,
        "previous_day_return": closes[-1] / closes[-2] - 1.0,
        "return_5d": closes[-1] / closes[-6] - 1.0,
        "volatility_20d": stdev(prior_returns) if len(prior_returns) > 1 else 0.0,
        "open_to_cutoff_return": cutoff_price / prices[0] - 1.0,
        "intraday_range": (current_high - current_low) / cutoff_price,
        "realized_volatility_per_bar": math.sqrt(sum(value * value for value in realized) / len(realized)),
        "opening30_return": prices[29] / prices[0] - 1.0,
        "last30m_return": prices[-1] / prices[-30] - 1.0,
        "close_position_20d": position20,
        "cutoff_position_in_session_range": current_position,
    }
