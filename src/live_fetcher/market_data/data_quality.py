"""Quality rules for minute observations and candle coverage."""

from __future__ import annotations

from datetime import datetime, time, timedelta
import json
from typing import Any
from zoneinfo import ZoneInfo

from .. import SESSIONS, TIMEZONE


THAI_TIMEZONE = ZoneInfo(TIMEZONE)


def parse_timestamp(value: str | datetime) -> datetime:
    """Parse an aware ISO timestamp; never assume a timezone."""
    parsed = value if isinstance(value, datetime) else datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError("stored timestamp has no timezone")
    return parsed


def session_for_bar(start: datetime, end: datetime) -> str | None:
    local_start = start.astimezone(THAI_TIMEZONE)
    local_end = end.astimezone(THAI_TIMEZONE)
    if local_start.date() != local_end.date():
        return None
    for name, start_text, end_text in SESSIONS:
        if time.fromisoformat(start_text) <= local_start.time() and local_end.time() <= time.fromisoformat(end_text):
            return name
    return None


def deduplicate_minute_observations(
    rows: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], set[datetime], set[datetime]]:
    """Keep one exact minute row: newest received time, then stable content order."""
    grouped: dict[datetime, list[dict[str, Any]]] = {}
    off_grid: set[datetime] = set()
    for row in rows:
        stamp = parse_timestamp(row["observation_time"])
        minute = stamp.replace(second=0, microsecond=0)
        if stamp != minute:
            off_grid.add(minute)
            continue
        grouped.setdefault(stamp, []).append(row)

    duplicates = {stamp for stamp, values in grouped.items() if len(values) > 1}

    def rank(row: dict[str, Any]) -> tuple[datetime, str, str]:
        received = row.get("received_time")
        received_at = parse_timestamp(received) if received else datetime.min.replace(tzinfo=THAI_TIMEZONE)
        return (
            received_at.astimezone(THAI_TIMEZONE),
            str(row.get("response_hash") or ""),
            json.dumps(row, sort_keys=True, separators=(",", ":"), default=str),
        )

    return [max(values, key=rank) for _, values in sorted(grouped.items())], duplicates, off_grid


def assess_coverage(
    start: datetime,
    interval_minutes: int,
    observed: set[datetime],
    *,
    max_missing_observations: int,
    minimum_coverage_ratio: float,
    has_duplicate: bool = False,
    has_off_grid: bool = False,
) -> tuple[int, int, int, float, list[datetime], str, list[str]]:
    """Measure an exact minute grid without filling its missing positions."""
    expected = {start + timedelta(minutes=offset) for offset in range(interval_minutes)}
    present = expected.intersection(observed)
    missing = sorted(expected - present)
    coverage = len(present) / len(expected)
    if missing:
        health = (
            "degraded"
            if len(missing) <= max_missing_observations and coverage >= minimum_coverage_ratio
            else "invalid"
        )
    else:
        health = "healthy"
    flags = ["POLLING_SNAPSHOT_APPROXIMATION"]
    if missing:
        flags.extend(("MISSING_OBSERVATION", "PARTIAL_CANDLE"))
    if health == "invalid":
        flags.append("QUALITY_THRESHOLD_EXCEEDED")
    if has_duplicate:
        flags.append("DUPLICATE_OBSERVATION_RESOLVED")
    if has_off_grid:
        flags.append("OFF_GRID_OBSERVATION")
    if health == "healthy" and (has_duplicate or has_off_grid):
        health = "degraded"
    return len(expected), len(present), len(missing), coverage, missing, health, flags
