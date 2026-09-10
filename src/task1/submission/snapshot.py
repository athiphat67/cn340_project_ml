"""Build the existing 47 features without the prediction day's closing label."""
from __future__ import annotations

import numpy as np
import pandas as pd

from ..minute_research.features import intraday_row
from ..pooled_flip_v3.features import SECTOR, SYMBOLS, profile_columns
from ..target import close_tick_parity, tick_index
from ..v2.features import global_tick_coordinate


def _require(frame, columns, name):
    missing = set(columns) - set(frame.columns)
    if missing:
        raise ValueError(f"Missing {name} columns: {sorted(missing)}")


def _past(frame, date, name):
    _require(frame, ["symbol", "trade_date"], name)
    dates = pd.to_datetime(frame.trade_date)
    if dates.dt.tz is not None or not dates.eq(dates.dt.normalize()).all():
        raise ValueError(f"Invalid {name} trade_date")
    if not (dates < date).all():
        raise ValueError(f"{name} must contain completed dates strictly before prediction day")
    if frame.duplicated(["symbol", "trade_date"]).any():
        raise ValueError(f"Duplicate {name} rows")
    result = frame.copy()
    result["trade_date"] = dates
    return result.sort_values(["symbol", "trade_date"])


def build_snapshot(bars, history, daily_history, trade_date):
    """Return all seven symbols' snapshots; select the two primary stocks for inference.

    bars: today's canonical 1m rows (raw prices), timezone-aware bar_end;
      optional timestamp must mean start. Bars after 15:45 are ignored.
    history: prior feature-day observations: symbol, trade_date, cutoff_parity,
      target. May use the frozen features.parquet, then append completed days.
    daily_history: prior completed daily closes: symbol, trade_date, close.
      Must include the latest completed session for all seven symbols.
    No current-day close label is accepted in either history input.
    """
    date = pd.Timestamp(trade_date)
    if date.tzinfo is not None or date != date.normalize():
        raise ValueError("trade_date must be a timezone-naive calendar date")
    cutoff = date.tz_localize("Asia/Bangkok") + pd.Timedelta(hours=15, minutes=45)
    _require(bars, ["symbol", "bar_end", "open", "high", "low", "close"], "bars")
    _require(history, ["cutoff_parity", "target"], "history")
    _require(daily_history, ["close"], "daily_history")
    history = _past(history, date, "history")
    daily_history = _past(daily_history, date, "daily_history")
    if not history[["target", "cutoff_parity"]].isin([0, 1]).all().all():
        raise ValueError("Invalid historical parity")
    history["flip_target"] = history.target.astype(int) ^ history.cutoff_parity.astype(int)
    bars = bars.copy()
    ends = pd.to_datetime(bars.bar_end)
    if ends.dt.tz is None:
        raise ValueError("bar_end must have an explicitly verified timezone")
    bars["bar_end"] = ends.dt.tz_convert("Asia/Bangkok")
    # Filter before accessing prices, so unavailable future values cannot affect features.
    bars = bars.loc[(bars.bar_end.dt.date == date.date()) & (bars.bar_end <= cutoff)].copy()
    if set(bars.symbol) != set(SYMBOLS):
        raise ValueError(f"Current-day bars must cover exactly {SYMBOLS}")
    if bars.duplicated(["symbol", "bar_end"]).any():
        raise ValueError("Duplicate minute bars")
    if (bars.bar_end.dt.second != 0).any() or (bars.bar_end.dt.microsecond != 0).any():
        raise ValueError("Off-grid minute end")
    if "timestamp" in bars:
        starts = pd.to_datetime(bars.timestamp)
        if starts.dt.tz is None or not (bars.bar_end - starts).eq(pd.Timedelta(minutes=1)).all():
            raise ValueError("timestamp must be the start of a completed one-minute bar")
    if "trade_date" in bars and not pd.to_datetime(bars.trade_date).eq(date).all():
        raise ValueError("Bar trade_date does not match local time")
    if "bar_minutes" in bars and not bars.bar_minutes.eq(1).all():
        raise ValueError("Only true one-minute bars are supported")
    if "is_complete" in bars and not bars.is_complete.eq(True).all():
        raise ValueError("Incomplete bars")
    if "last_source_end" in bars:
        source_ends = pd.to_datetime(bars.last_source_end)
        if source_ends.dt.tz is None or not source_ends.eq(bars.bar_end).all():
            raise ValueError("One-minute source end must match bar_end")
    bars["bar_minutes"] = 1
    bars["last_source_end"] = bars.bar_end
    prices = bars[["open", "high", "low", "close"]].astype(float)
    if not np.isfinite(prices).all().all() or (prices <= 0).any().any():
        raise ValueError("Invalid OHLC prices")
    if (prices.high < prices.max(axis=1)).any() or (prices.low > prices.min(axis=1)).any():
        raise ValueError("Invalid OHLC ordering")
    for price in pd.unique(prices.to_numpy().ravel()):
        tick_index(price)
    rows = []
    for symbol in SYMBOLS:
        past = history.loc[history.symbol == symbol].sort_values("trade_date")
        daily = daily_history.loc[daily_history.symbol == symbol].sort_values("trade_date")
        if past.empty or daily.empty:
            raise ValueError(f"Missing completed history for {symbol}")
        previous = float(daily.close.iloc[-1])
        row = intraday_row(bars.loc[bars.symbol == symbol], cutoff, True)
        row.update(symbol=symbol, trade_date=date, cutoff=cutoff,
                   previous_parity=close_tick_parity(previous),
                   since_previous_ticks=global_tick_coordinate(row["cutoff_price"]) - global_tick_coordinate(previous),
                   cutoff_log_return=np.log(row["cutoff_price"] / previous))
        for window in (20, 60, 250):
            values = past.flip_target.tail(window)
            row[f"prior_flip_{window}"] = float(values.mean()) if len(values) >= 5 else np.nan
        recent = past.tail(60)
        conditional = recent.loc[recent.cutoff_parity == row["cutoff_parity"], "flip_target"]
        row["prior_conditional_flip_60"] = (1 + conditional.sum()) / (2 + len(conditional))
        rows.append(row)
    frame = pd.DataFrame(rows)
    frame["market_return_mean"] = frame.cutoff_log_return.mean()
    frame["market_return_dispersion"] = frame.cutoff_log_return.std()
    frame["market_odd_share"] = frame.cutoff_parity.mean()
    frame["return_rank"] = frame.cutoff_log_return.rank(pct=True)
    sector = frame.symbol.map(SECTOR)
    for output, source in [("peer_return_mean", "cutoff_log_return"), ("peer_odd_share", "cutoff_parity"),
                           ("peer_variation_mean", "variation_30"), ("peer_flip_mean", "flip_rate_30")]:
        frame[output] = frame.groupby(sector)[source].transform("mean")
    frame["dow_sin"], frame["dow_cos"] = np.sin(2*np.pi*date.dayofweek/5), np.cos(2*np.pi*date.dayofweek/5)
    frame["month_sin"], frame["month_cos"] = np.sin(2*np.pi*(date.month-1)/12), np.cos(2*np.pi*(date.month-1)/12)
    for symbol in SYMBOLS:
        frame[f"symbol_{symbol}"] = frame.symbol.eq(symbol).astype(float)
    columns = ["symbol", "trade_date", "cutoff", "max_used_end", "cutoff_price", *profile_columns("pooled")]
    # All seven are returned so their completed observations can become tomorrow's history.
    return frame[columns].sort_values("symbol").reset_index(drop=True)
