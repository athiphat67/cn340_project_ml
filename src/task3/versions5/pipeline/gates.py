"""Phase 0 correctness gates for price basis, timestamps and eligibility."""

from __future__ import annotations

from datetime import date, time, timedelta
from typing import Any

import pyarrow as pa


def verify_price_basis(manifest: dict[str, Any]) -> dict[str, Any]:
    actual = manifest.get("canonical_price_basis")
    return {
        "passed": actual == "raw_unadjusted",
        "expected": "raw_unadjusted",
        "actual": actual,
    }


def verify_timestamp_semantics(table: pa.Table) -> dict[str, Any]:
    required = {"timestamp", "bar_end", "trade_date", "is_complete"}
    missing = sorted(required - set(table.column_names))
    if missing:
        return {"passed": False, "missing_columns": missing}
    timestamp_type = table.schema.field("timestamp").type
    bar_end_type = table.schema.field("bar_end").type
    timezone_ok = (
        pa.types.is_timestamp(timestamp_type)
        and pa.types.is_timestamp(bar_end_type)
        and timestamp_type.tz == "Asia/Bangkok"
        and bar_end_type.tz == "Asia/Bangkok"
    )
    durations = pa.compute.subtract(table["bar_end"], table["timestamp"])
    one_minute = bool(
        pa.compute.all(
            pa.compute.equal(durations, pa.scalar(timedelta(minutes=1)))
        ).as_py()
    )
    dates_match = bool(
        pa.compute.all(
            pa.compute.equal(
                pa.compute.cast(table["timestamp"], pa.date32()), table["trade_date"]
            )
        ).as_py()
    )
    return {
        "passed": timezone_ok and one_minute and dates_match,
        "timezone_asia_bangkok": timezone_ok,
        "bar_end_equals_timestamp_plus_one_minute": one_minute,
        "timestamp_trade_date_match": dates_match,
        "rows_checked": table.num_rows,
    }


def filter_cutoff_eligible(table: pa.Table, *, cutoff: time) -> pa.Table:
    """Keep complete bars whose end timestamp is available by the inclusive cutoff."""
    seconds = pa.compute.add(
        pa.compute.add(
            pa.compute.multiply(pa.compute.hour(table["bar_end"]), 3600),
            pa.compute.multiply(pa.compute.minute(table["bar_end"]), 60),
        ),
        pa.compute.second(table["bar_end"]),
    )
    cutoff_seconds = cutoff.hour * 3600 + cutoff.minute * 60 + cutoff.second
    by_cutoff = pa.compute.less_equal(seconds, pa.scalar(cutoff_seconds))
    mask = pa.compute.and_(table["is_complete"], by_cutoff)
    if "is_set_trading_window" in table.column_names:
        mask = pa.compute.and_(mask, table["is_set_trading_window"])
    return table.filter(mask)


def derive_common_scorable_dates(
    intraday_by_symbol: dict[str, pa.Table],
    daily: pa.Table,
    *,
    start: date,
    end: date,
    required_prior_closes: int,
    cutoff: time,
) -> dict[str, Any]:
    """Derive dates with a cutoff anchor and enough strictly-prior official closes."""
    daily_rows = daily.select(["symbol", "trade_date", "close"]).to_pylist()
    per_symbol: dict[str, list[date]] = {}
    for symbol, intraday in intraday_by_symbol.items():
        official_dates = sorted(
            row["trade_date"]
            for row in daily_rows
            if row["symbol"] == symbol and row["close"] is not None
        )
        eligible_intraday_dates = set(
            filter_cutoff_eligible(intraday, cutoff=cutoff)["trade_date"].to_pylist()
        )
        dates = []
        for index, trade_date in enumerate(official_dates):
            if (
                index >= required_prior_closes
                and start <= trade_date <= end
                and trade_date in eligible_intraday_dates
            ):
                dates.append(trade_date)
        per_symbol[symbol] = dates
    common = sorted(set.intersection(*(set(days) for days in per_symbol.values())))
    return {
        "required_prior_closes": required_prior_closes,
        "per_symbol_start": {
            symbol: dates[0] if dates else None for symbol, dates in per_symbol.items()
        },
        "per_symbol_dates": per_symbol,
        "common_dates": common,
    }
