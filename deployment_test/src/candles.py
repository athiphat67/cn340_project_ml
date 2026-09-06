"""Build only closed 10-minute candles from normalized 1-minute rows."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any


def build_closed_candles(
    rows: list[dict[str, Any]],
    *,
    candle_minutes: int,
    retrieved_at: datetime,
) -> list[dict[str, Any]]:
    """Aggregate complete source-minute rows; partial current bars are excluded."""
    buckets: dict[datetime, list[dict[str, Any]]] = {}
    for row in rows:
        timestamp = row["timestamp"]
        start = timestamp.replace(minute=timestamp.minute - (timestamp.minute % candle_minutes), second=0, microsecond=0)
        buckets.setdefault(start, []).append(row)

    candles: list[dict[str, Any]] = []
    for start, bucket in sorted(buckets.items()):
        end = start + timedelta(minutes=candle_minutes)
        ordered = sorted(bucket, key=lambda row: row["timestamp"])
        expected_times = {start + timedelta(minutes=offset) for offset in range(candle_minutes)}
        actual_times = {row["timestamp"] for row in ordered}
        if end > retrieved_at or actual_times != expected_times:
            continue
        candles.append(
            {
                "timestamp": start.isoformat(),
                "bar_end": end.isoformat(),
                "open": ordered[0]["open"],
                "high": max(row["high"] for row in ordered),
                "low": min(row["low"] for row in ordered),
                "close": ordered[-1]["close"],
                "volume": sum(row["volume"] for row in ordered),
                "is_complete": True,
            }
        )
    return candles
