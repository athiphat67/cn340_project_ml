"""Aggregate provider bars without crossing sources or using cumulative quote volume."""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta


def aggregate_bars(rows: list[dict], minutes: int, *, now: datetime) -> list[dict]:
    if minutes not in {5, 10, 30}:
        raise ValueError("unsupported bar interval")
    buckets = defaultdict(list)
    seen = set()
    for row in rows:
        stamp = datetime.fromisoformat(row["timestamp"])
        key = (row["source"], row["symbol"], stamp)
        if key in seen:
            raise ValueError("bar revisions must be canonicalized before aggregation")
        seen.add(key)
        start = stamp.replace(minute=stamp.minute // minutes * minutes, second=0, microsecond=0)
        buckets[(row["source"], row["symbol"], start)].append(row)
    output = []
    for (source, symbol, start), values in sorted(buckets.items()):
        end = start + timedelta(minutes=minutes)
        if end > now:
            continue
        values.sort(key=lambda r: r["timestamp"])
        present = {datetime.fromisoformat(r["timestamp"]) for r in values}
        missing = [start + timedelta(minutes=i) for i in range(minutes) if start + timedelta(minutes=i) not in present]
        output.append({
            "source": source, "symbol": symbol, "interval": f"{minutes}m",
            "timestamp": start.isoformat(), "bar_end": end.isoformat(),
            "open": values[0]["open"], "high": max(r["high"] for r in values),
            "low": min(r["low"] for r in values), "close": values[-1]["close"],
            "volume": sum(r["volume"] for r in values), "health": "degraded",
            "data_kind": "provider_aggregate", "quality_flags": ["YAHOO_UNVERIFIED"] + (["MISSING_MINUTES"] if missing else []),
            "expected_observations": minutes, "actual_observations": len(values),
            "missing_observations": len(missing), "coverage_ratio": len(values) / minutes,
            "gap_timestamps": [stamp.isoformat() for stamp in missing], "is_imputed": False,
            "is_complete": not missing,
        })
    return output
