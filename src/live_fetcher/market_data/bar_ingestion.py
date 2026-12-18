"""Aggregate provider bars without crossing sources or using cumulative quote volume."""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo


def aggregate_bars(rows: list[dict], minutes: int, *, now: datetime) -> list[dict]:
    """Legacy aggregation contract for callers that consume partial buckets."""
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


THAI = ZoneInfo("Asia/Bangkok")
SESSIONS = ((time(10, 0), time(12, 30)), (time(14, 0), time(16, 30)))


def aggregate_complete_provider_bars(rows: list[dict], minutes: int, *, now: datetime) -> list[dict]:
    """Aggregate canonical Yahoo 1m bars into closed, gap-free SET buckets only."""
    if minutes not in {5, 10, 15, 30}:
        raise ValueError("unsupported bar interval")
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("aggregation clock must include a timezone")
    buckets = defaultdict(list)
    seen = set()
    identities = set()
    for row in rows:
        try:
            stamp = datetime.fromisoformat(row["timestamp"].replace("Z", "+00:00"))
        except (AttributeError, TypeError, ValueError) as error:
            raise ValueError("provider bar timestamp is invalid") from error
        if stamp.tzinfo is None or stamp.utcoffset() is None:
            raise ValueError("provider bar timestamp must include a timezone")
        local = stamp.astimezone(THAI)
        source, symbol = row.get("source"), row.get("symbol")
        if source != "yahoo_chart_1m" or not symbol:
            raise ValueError("aggregation accepts Yahoo provider bars only")
        identities.add((source, symbol))
        key = (source, symbol, local)
        if local.second or local.microsecond or key in seen:
            raise ValueError("bar revisions must be canonicalized before aggregation")
        seen.add(key)
        session = next((window for window in SESSIONS if window[0] <= local.time().replace(tzinfo=None) < window[1]), None)
        if session is None:
            continue
        session_start = datetime.combine(local.date(), session[0], THAI)
        session_end = datetime.combine(local.date(), session[1], THAI)
        offset_minutes = int((local - session_start).total_seconds() // 60)
        start = session_start + timedelta(minutes=(offset_minutes // minutes) * minutes)
        end = start + timedelta(minutes=minutes)
        if end > session_end:
            continue
        bar_end = row.get("bar_end")
        if bar_end:
            parsed_end = datetime.fromisoformat(bar_end.replace("Z", "+00:00"))
            if parsed_end.tzinfo is None or parsed_end.astimezone(THAI) != local + timedelta(minutes=1):
                raise ValueError("provider bar end does not match its one-minute interval")
        buckets[(source, symbol, start)].append(row)
    if len(identities) > 1:
        raise ValueError("aggregate one provider and symbol at a time")
    output = []
    for (source, symbol, start), values in sorted(buckets.items()):
        end = start + timedelta(minutes=minutes)
        if end > now:
            continue
        values.sort(key=lambda r: datetime.fromisoformat(r["timestamp"].replace("Z", "+00:00")))
        present = {
            datetime.fromisoformat(r["timestamp"].replace("Z", "+00:00")).astimezone(THAI)
            for r in values
        }
        expected = {start + timedelta(minutes=i) for i in range(minutes)}
        if present != expected:
            continue
        output.append({
            "source": source, "symbol": symbol, "interval": f"{minutes}m",
            "timestamp": start.isoformat(), "bar_end": end.isoformat(),
            "open": values[0]["open"], "high": max(r["high"] for r in values),
            "low": min(r["low"] for r in values), "close": values[-1]["close"],
            "volume": sum(r["volume"] for r in values), "health": "degraded", "quality": "degraded",
            "received_at": max((r.get("received_at", "") for r in values), default=None) or None,
            "data_kind": "provider_aggregate", "quality_flags": ["YAHOO_UNVERIFIED"],
            "expected_observations": minutes, "actual_observations": len(values),
            "missing_observations": 0, "coverage_ratio": 1.0,
            "gap_timestamps": [], "is_imputed": False, "is_complete": True,
        })
    return output
