"""Point-in-time Task 3 v5.2 features from trusted one-minute OHLCV bars.

Quote observations are deliberately rejected: the frozen peer contract uses
completed one-minute OHLCV bars, not sampled prices relabeled as candles.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
import math
from statistics import stdev
from typing import Any
from zoneinfo import ZoneInfo

from .model_adapters import ModelAdapterError
from ..manual.mt5_import import MT5_SOURCE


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
_REQUIRED_BAR_FIELDS = {
    "timestamp", "bar_end", "trade_date", "symbol", "open", "high", "low",
    "close", "volume", "session", "is_set_trading_window",
    "is_complete",
}
_SESSIONS = ((time(10, 1), time(12, 30)), (time(14, 31), time(15, 59)))


def _price(value: Any, name: str = "price") -> float:
    try:
        result = float(value)
    except (TypeError, ValueError) as error:
        raise ModelAdapterError(f"{name} must be numeric") from error
    if not math.isfinite(result) or result <= 0:
        raise ModelAdapterError(f"{name} must be finite and positive")
    return result


def _log_returns(values: list[float]) -> list[float]:
    return [math.log(right / left) for left, right in zip(values, values[1:])]


def _largest_missing_run(ends: list[datetime]) -> int:
    worst = 0
    for start, finish in _SESSIONS:
        segment = sorted(item for item in ends if start <= item.time() <= finish)
        seconds = [item.hour * 3600 + item.minute * 60 + item.second for item in segment]
        low = start.hour * 3600 + start.minute * 60
        high = finish.hour * 3600 + finish.minute * 60
        edges = [low - 60, *seconds, high + 60]
        if len(edges) > 1:
            worst = max(worst, max((right - left) // 60 - 1 for left, right in zip(edges, edges[1:])))
    return worst


def _trusted_bars(rows: list[dict[str, Any]], symbol: str, origin: date, cutoff: time) -> list[dict[str, Any]]:
    if not rows:
        raise ModelAdapterError("trusted one-minute OHLCV history is unavailable")
    bars: list[dict[str, Any]] = []
    seen: set[datetime] = set()
    for row in rows:
        missing = _REQUIRED_BAR_FIELDS - set(row)
        if missing:
            raise ModelAdapterError(
                "Task 3 requires true one-minute OHLCV bars; quote observations lack "
                + ", ".join(sorted(missing))
            )
        if row["symbol"] != symbol or date.fromisoformat(str(row["trade_date"])) != origin:
            raise ModelAdapterError("one-minute bar symbol/trade_date mismatch")
        if row["is_complete"] is not True or row["is_set_trading_window"] is not True:
            raise ModelAdapterError("Task 3 only accepts complete bars inside a SET continuous session")
        if str(row["session"]).lower() not in {"morning", "afternoon"}:
            raise ModelAdapterError("one-minute bar has an unsupported session label")
        try:
            start = datetime.fromisoformat(str(row["timestamp"]).replace("Z", "+00:00"))
            end = datetime.fromisoformat(str(row["bar_end"]).replace("Z", "+00:00"))
        except ValueError as error:
            raise ModelAdapterError("one-minute bar timestamps are invalid") from error
        if start.tzinfo is None or end.tzinfo is None:
            raise ModelAdapterError("one-minute bar timestamps require an explicit timezone")
        start, end = start.astimezone(THAI), end.astimezone(THAI)
        if end - start != timedelta(minutes=1) or end.date() != origin:
            raise ModelAdapterError("bar_end must be exactly one minute after timestamp on the trade date")
        if end.second or end.microsecond or end.time() > cutoff:
            raise ModelAdapterError("bar is off-grid or after the feature cutoff")
        if not any(session_start <= end.time() <= session_end for session_start, session_end in _SESSIONS):
            raise ModelAdapterError("bar_end is outside the SET continuous trading windows")
        if end in seen:
            raise ModelAdapterError("duplicate one-minute bar_end")
        seen.add(end)
        prices = {name: _price(row[name], name) for name in ("open", "high", "low", "close")}
        if prices["high"] < max(prices.values()) or prices["low"] > min(prices.values()):
            raise ModelAdapterError("invalid OHLC ordering")
        for name in ("volume", "tick_volume"):
            if name == "tick_volume" and row.get(name) in (None, ""):
                continue
            try:
                amount = float(row[name])
            except (TypeError, ValueError) as error:
                raise ModelAdapterError(f"{name} must be numeric") from error
            if not math.isfinite(amount) or amount < 0:
                raise ModelAdapterError(f"{name} must be finite and nonnegative")
        bars.append({**row, **prices, "timestamp": start, "bar_end": end})

    bars.sort(key=lambda row: row["timestamp"])
    ends = [row["bar_end"] for row in bars]
    if len(bars) < 30:
        raise ModelAdapterError(f"Task 3 needs at least 30 completed one-minute bars; found {len(bars)}")
    if (datetime.combine(origin, cutoff, tzinfo=THAI) - ends[-1]).total_seconds() > 15 * 60:
        raise ModelAdapterError("last complete one-minute bar is stale at the 15:59 cutoff")
    first_lateness = (ends[0].hour * 60 + ends[0].minute) - (10 * 60 + 1)
    if first_lateness > 30:
        raise ModelAdapterError("first one-minute bar starts more than 30 minutes late")
    gap = _largest_missing_run(ends)
    if gap > 30:
        raise ModelAdapterError(f"one-minute session has an internal gap of {gap} minutes (maximum 30)")
    return bars


def build_task3_features(
    storage: Any, symbol: str, origin: date, *, cutoff: time = time(15, 59),
    received_before: str | None = None, source: str = "oanor_set",
) -> dict[str, float]:
    """Build the frozen v5.2 F0 + accepted F1 features at the 15:59 cutoff."""
    outcomes = [
        row for row in storage.outcome_rows(
            symbol, limit=120, before_date=origin.isoformat(), retrieved_before=received_before,
        )
        if date.fromisoformat(str(row["trade_date"])) < origin
    ]
    outcomes.sort(key=lambda row: str(row["trade_date"]))
    if len(outcomes) < 20:
        raise ModelAdapterError(f"Task 3 needs 20 prior official closes for {symbol}; found {len(outcomes)}")
    if len({str(row["trade_date"]) for row in outcomes}) != len(outcomes):
        raise ModelAdapterError("duplicate prior official-close dates")
    closes = [_price(row["close"], "official close") for row in outcomes]
    if source == MT5_SOURCE:
        if not hasattr(storage, "manual_mt5_bars"):
            raise ModelAdapterError("manual MT5 candle storage is unavailable")
        rows = storage.manual_mt5_bars(
            symbol, "1m", trade_date=origin.isoformat(), before=received_before, limit=500,
        )
    else:
        rows = storage.candle_rows(
            symbol, "1m", limit=500, trade_date=origin.isoformat(), received_before=received_before,
        )
    bars = _trusted_bars(rows, symbol, origin, cutoff)
    close = [row["close"] for row in bars]
    cutoff_price = close[-1]
    prior_returns = _log_returns(closes[-20:])
    intraday_returns = _log_returns(close)
    low20, high20 = min(closes[-20:]), max(closes[-20:])
    session_low = min(row["low"] for row in bars)
    session_high = max(row["high"] for row in bars)

    opening_end = bars[0]["timestamp"] + timedelta(minutes=30)
    opening = [row for row in bars if row["bar_end"] <= opening_end]
    last30_anchor = [row for row in bars if row["bar_end"].time() <= time(15, 29)]
    if not opening or not last30_anchor:
        raise ModelAdapterError("Task 3 opening-30 or last-30-minute window is incomplete")

    return {
        # F0_V52_SCALE_FREE — formulas copied from the frozen v5.2 builder.
        "overnight_gap": cutoff_price / closes[-1] - 1.0,
        "previous_day_return": closes[-1] / closes[-2] - 1.0,
        "return_5d": closes[-1] / closes[-6] - 1.0,
        "volatility_20d": stdev(prior_returns),
        "open_to_cutoff_return": cutoff_price / bars[0]["open"] - 1.0,
        "intraday_range": (session_high - session_low) / cutoff_price,
        "realized_volatility_per_bar": math.sqrt(
            sum(value * value for value in intraday_returns) / len(intraday_returns)
        ),
        # Accepted F1_MOMENTUM_REVERSAL family (M3), not rejected feature pools.
        "opening30_return": opening[-1]["close"] / bars[0]["open"] - 1.0,
        "last30m_return": cutoff_price / last30_anchor[-1]["close"] - 1.0,
        "close_position_20d": 0.5 if high20 == low20 else (closes[-1] - low20) / (high20 - low20),
        "cutoff_position_in_session_range": (
            0.5 if session_high == session_low
            else (cutoff_price - session_low) / (session_high - session_low)
        ),
    }
