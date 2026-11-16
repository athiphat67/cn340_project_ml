"""Phase 0 correctness gates for price basis, timestamps and eligibility."""

from __future__ import annotations

from datetime import timedelta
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
