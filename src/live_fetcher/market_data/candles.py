"""Volume deltas and polling-derived closed candle aggregation."""

from __future__ import annotations

from datetime import datetime, timedelta
import hashlib
import json
from typing import Any

from .. import CURRENCY, MARKET, SOURCE
from .data_quality import (
    THAI_TIMEZONE,
    assess_coverage,
    deduplicate_minute_observations,
    parse_timestamp,
    session_for_bar,
)


def floor_minute(moment: datetime) -> datetime:
    return moment.replace(second=0, microsecond=0)


def floor_candle(moment: datetime, candle_minutes: int = 10) -> datetime:
    if candle_minutes <= 0:
        raise ValueError("candle_minutes must be positive")
    local = moment.astimezone(THAI_TIMEZONE)
    return local.replace(minute=local.minute - local.minute % candle_minutes, second=0, microsecond=0)


def recalculate_volume_deltas(
    rows: list[dict[str, Any]],
    previous_volume: float | None,
    previous_observation_time: str | None = None,
) -> None:
    sources = {row.get("source", SOURCE) for row in rows}
    if len(sources) > 1:
        raise ValueError("volume deltas cannot mix data sources")
    unique_rows, _, _ = deduplicate_minute_observations(rows)
    previous = previous_volume
    previous_time = parse_timestamp(previous_observation_time) if previous_observation_time else None
    for row in unique_rows:
        current = float(row["source_volume"])
        current_time = parse_timestamp(row["observation_time"])
        previous_session = (
            session_for_bar(previous_time, previous_time + timedelta(minutes=1))
            if previous_time else None
        )
        current_session = session_for_bar(current_time, current_time + timedelta(minutes=1))
        contiguous = bool(
            previous_time
            and previous_session is not None
            and previous_session == current_session
            and current_time - previous_time == timedelta(minutes=1)
        )
        row["volume_delta"] = (
            current - previous
            if previous is not None and current >= previous and contiguous
            else None
        )
        previous = current
        previous_time = current_time


def build_closed_candles(
    rows: list[dict[str, Any]],
    *,
    symbol: str,
    now: datetime,
    candle_minutes: int = 10,
    max_missing_observations: int = 1,
    minimum_coverage_ratio: float = 0.8,
) -> list[dict[str, Any]]:
    """Build closed approximate bars; missing and unusable samples stay missing."""
    if candle_minutes <= 0 or max_missing_observations < 0:
        raise ValueError("invalid candle quality policy")
    if not 0 < minimum_coverage_ratio <= 1:
        raise ValueError("minimum_coverage_ratio must be in (0, 1]")
    now = parse_timestamp(now)
    source_rows = [row for row in rows if row.get("symbol", symbol) == symbol]
    sources = {row.get("source", SOURCE) for row in source_rows}
    if len(sources) > 1:
        raise ValueError("candles cannot mix data sources")
    unique_rows, duplicate_times, off_grid_times = deduplicate_minute_observations(source_rows)
    buckets: dict[datetime, list[dict[str, Any]]] = {}
    for row in unique_rows:
        if row.get("symbol", symbol) != symbol:
            continue
        observed_at = parse_timestamp(row["observation_time"])
        buckets.setdefault(floor_candle(observed_at, candle_minutes), []).append(row)

    candles = []
    for start, bucket in sorted(buckets.items()):
        end = start + timedelta(minutes=candle_minutes)
        session = session_for_bar(start, end)
        if session is None or end >= now.astimezone(THAI_TIMEZONE):
            continue
        by_time = {parse_timestamp(row["observation_time"]): row for row in bucket}
        bucket_duplicates = {stamp for stamp in duplicate_times if start <= stamp < end}
        bucket_off_grid = {stamp for stamp in off_grid_times if start <= stamp < end}
        expected_count, actual_count, missing_count, coverage, missing, health, flags = assess_coverage(
            start,
            candle_minutes,
            set(by_time),
            max_missing_observations=max_missing_observations,
            minimum_coverage_ratio=minimum_coverage_ratio,
            has_duplicate=bool(bucket_duplicates),
            has_off_grid=bool(bucket_off_grid),
        )
        if actual_count == 0:
            continue
        ordered = [by_time[stamp] for stamp in sorted(by_time) if start <= stamp < end]
        volume_complete = health == "healthy" and all(row.get("volume_delta") is not None for row in ordered)
        if not volume_complete:
            flags.append("VOLUME_UNAVAILABLE")
            if health == "healthy":
                health = "degraded"
        lineage = [
            {"observation_time": row["observation_time"], "response_hash": row.get("response_hash")}
            for row in ordered
        ]
        raw_sha256 = hashlib.sha256(json.dumps(lineage, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        prices = [float(row["price"]) for row in ordered]
        source = ordered[-1].get("source", SOURCE)
        source_symbol = ordered[-1].get("source_symbol", symbol)
        candles.append(
            {
                "timestamp": start.isoformat(),
                "bar_end": end.isoformat(),
                "trade_date": start.date().isoformat(),
                "symbol": symbol,
                "source": source,
                "source_symbol": source_symbol,
                "market": MARKET,
                "currency": CURRENCY,
                "interval": f"{candle_minutes}m",
                "open": prices[0],
                "high": max(prices),
                "low": min(prices),
                "close": prices[-1],
                "volume": sum(float(row["volume_delta"]) for row in ordered) if volume_complete else None,
                "tick_volume": None,
                "spread": None,
                "session": session,
                "is_set_trading_window": True,
                "is_complete": health == "healthy",
                "health": health,
                "expected_observations": expected_count,
                "actual_observations": actual_count,
                "missing_observations": missing_count,
                "coverage_ratio": coverage,
                "gap_timestamps": [stamp.isoformat() for stamp in missing],
                "is_imputed": False,
                "imputation_method": None,
                "quality_flags": flags,
                "timezone_verified": True,
                "session_verified": True,
                "source_timezone": None,
                "retrieved_at": now.isoformat(),
                "raw_record_id": f"{('oanor' if source == SOURCE else source)}:{symbol}:{candle_minutes}m:{start.isoformat()}:{raw_sha256}",
                "raw_file": None,
                "raw_sha256": raw_sha256,
            }
        )
    return candles


def empty_closed_buckets(
    rows: list[dict[str, Any]],
    *,
    symbol: str,
    now: datetime,
    start: datetime,
    end: datetime,
    candle_minutes: int,
    source: str | None = None,
) -> list[dict[str, Any]]:
    """Report fully empty closed session buckets without making candle rows."""
    now = parse_timestamp(now)
    start = parse_timestamp(start)
    end = parse_timestamp(end)
    if candle_minutes <= 0:
        raise ValueError("invalid empty-bucket window")
    if end < start:
        return []
    relevant = [row for row in rows if row.get("symbol", symbol) == symbol]
    sources = {row.get("source", SOURCE) for row in relevant}
    if len(sources) > 1:
        raise ValueError("bucket diagnostics cannot mix data sources")
    if source is None:
        source = next(iter(sources), SOURCE)
    elif sources and sources != {source}:
        raise ValueError("bucket diagnostic source does not match observations")
    occupied: set[datetime] = set()
    for row in relevant:
        observed_at = parse_timestamp(row["observation_time"])
        if observed_at == observed_at.replace(second=0, microsecond=0):
            occupied.add(floor_candle(observed_at, candle_minutes))
    bucket_start = floor_candle(start, candle_minutes)
    diagnostics = []
    while bucket_start < end:
        bucket_end = bucket_start + timedelta(minutes=candle_minutes)
        if bucket_end > end or bucket_end >= now or session_for_bar(bucket_start, bucket_end) is None:
            bucket_start += timedelta(minutes=candle_minutes)
            continue
        if bucket_start not in occupied:
            diagnostics.append({
                "timestamp": bucket_start.isoformat(),
                "bar_end": bucket_end.isoformat(),
                "symbol": symbol,
                "source": source,
                "interval": f"{candle_minutes}m",
                "health": "invalid",
                "expected_observations": candle_minutes,
                "actual_observations": 0,
                "missing_observations": candle_minutes,
                "coverage_ratio": 0.0,
                "gap_timestamps": [
                    (bucket_start + timedelta(minutes=offset)).isoformat()
                    for offset in range(candle_minutes)
                ],
                "quality_flags": ["NO_OBSERVATIONS", "MISSING_OBSERVATION", "QUALITY_THRESHOLD_EXCEEDED"],
            })
        bucket_start += timedelta(minutes=candle_minutes)
    return diagnostics
