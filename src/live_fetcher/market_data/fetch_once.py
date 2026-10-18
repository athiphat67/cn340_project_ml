"""Persist one provider batch and build ready polling candles."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
import hashlib
import json
from typing import Any, Callable
from uuid import uuid4

from .. import CURRENCY, MARKET, SOURCE, SYMBOLS
from .candles import (
    build_closed_candles,
    empty_closed_buckets,
    floor_candle,
    floor_minute,
    recalculate_volume_deltas,
)
from .contracts import DataKind, DataQuality, RuntimeDataContract
from .data_quality import (
    THAI_TIMEZONE,
    deduplicate_minute_observations,
    parse_timestamp as _parse_time,
)
from .source_adapters import (
    SourceBatch,
    SourceError,
    SourceObservation,
    fetch_batch,
)
from .supabase_storage import SupabaseStorage


def utc_now() -> datetime:
    return datetime.now(UTC)


def sanitize_error(error: Exception, secrets: tuple[str, ...] = ()) -> str:
    message = str(error) or type(error).__name__
    for secret in secrets:
        if secret:
            message = message.replace(secret, "[redacted]")
    return message[:500]


def _observation_row(result: SourceBatch, batch_id: str, quote: SourceObservation) -> dict[str, Any]:
    if quote.provenance != result.source_id:
        raise ValueError("observation provenance does not match source batch")
    contract = RuntimeDataContract(
        kind=quote.kind, provenance=quote.provenance,
        source_data_time=quote.source_data_time, received_time=result.received_time,
        quality=DataQuality.DEGRADED,
    )
    contract.require(DataKind.QUOTE_SNAPSHOT)
    source_time = contract.source_data_time
    if source_time > result.received_time:
        raise ValueError("source data time is after receipt time")
    observation_time = floor_minute(source_time)
    response_hash = result.response_hash
    if result.source_id != SOURCE:
        symbol_payload = [
            quote.provenance, quote.kind.value, quote.symbol, quote.source_symbol,
            source_time.isoformat(), quote.price, quote.source_volume,
        ]
        response_hash = hashlib.sha256(
            json.dumps(symbol_payload, separators=(",", ":"), ensure_ascii=True).encode("ascii")
        ).hexdigest()
    return {
        "batch_id": batch_id,
        "symbol": quote.symbol,
        "source": contract.provenance,
        "source_symbol": quote.source_symbol,
        "request_time": result.request_time.isoformat(),
        "received_time": result.received_time.isoformat(),
        "source_data_time": source_time.isoformat(),
        "observation_time": observation_time.isoformat(),
        "market": MARKET,
        "currency": CURRENCY,
        "price": quote.price,
        "source_volume": quote.source_volume,
        "volume_delta": None,
        "latency_ms": result.latency_ms,
        "data_delay_seconds": round((result.received_time - source_time.astimezone(UTC)).total_seconds(), 3),
        "response_hash": response_hash,
        "status": "OK",
        "error_message": None,
    }


def _failure_rows(
    batch_id: str, request_time: datetime, status: str, error: str, *, source_id: str = SOURCE,
    symbols: tuple[str, ...] = SYMBOLS,
) -> list[dict[str, Any]]:
    return [
        {
            "batch_id": batch_id,
            "symbol": symbol,
            "source": source_id,
            "source_symbol": symbol,
            "request_time": request_time.isoformat(),
            "received_time": None,
            "source_data_time": None,
            "observation_time": None,
            "market": MARKET,
            "currency": CURRENCY,
            "price": None,
            "source_volume": None,
            "volume_delta": None,
            "latency_ms": None,
            "data_delay_seconds": None,
            "response_hash": None,
            "status": status,
            "error_message": error,
        }
        for symbol in symbols
    ]


def _window(source_time: datetime) -> tuple[datetime, datetime, datetime]:
    current_start = floor_candle(source_time, 30)
    start = current_start - timedelta(minutes=30)
    end = floor_minute(source_time) + timedelta(minutes=1)
    local_day_start = current_start.replace(hour=0, minute=0, second=0, microsecond=0)
    return start, end, local_day_start


def finalize_session_candles(
    storage: SupabaseStorage,
    source_id: str,
    start: datetime,
    end: datetime,
    *,
    max_missing_observations: int = 1,
    minimum_coverage_ratio: float = 0.8,
) -> dict[str, int]:
    """Build any final closed bars from observations collected in a session."""
    candles_by_interval = {"5m": [], "10m": [], "30m": []}
    for symbol in SYMBOLS:
        rows = storage.observations_between(
            symbol, start.isoformat(), end.isoformat(), source=source_id,
        )
        rows = [row for row in rows if row.get("source", source_id) == source_id]
        for minutes, interval in ((5, "5m"), (10, "10m"), (30, "30m")):
            candles_by_interval[interval].extend(build_closed_candles(
                rows,
                symbol=symbol,
                now=end + timedelta(seconds=1),
                candle_minutes=minutes,
                max_missing_observations=max_missing_observations,
                minimum_coverage_ratio=minimum_coverage_ratio,
            ))
    for interval, candles in candles_by_interval.items():
        storage.upsert_candles(candles, table=f"candles_{interval}")
    return {interval: len(candles) for interval, candles in candles_by_interval.items()}


def fetch_once(
    client: Any,
    storage: SupabaseStorage,
    *,
    clock: Callable[[], datetime] = utc_now,
    max_missing_observations: int = 1,
    minimum_coverage_ratio: float = 0.8,
    symbols: tuple[str, ...] = SYMBOLS,
) -> dict[str, Any]:
    if not symbols or len(set(symbols)) != len(symbols) or any(symbol not in SYMBOLS for symbol in symbols):
        raise ValueError("unsupported collection symbols")
    batch_id = str(uuid4())
    request_started = clock()
    source_id = getattr(client, "source_id", SOURCE)
    try:
        result = fetch_batch(client, symbols)
    except SourceError as error:
        status = "UNSUPPORTED_ENTITLEMENT" if error.category in {"quota", "entitlement"} else "ERROR"
        message = sanitize_error(error, (getattr(client, "api_key", ""), storage.service_role_key))
        storage.upsert_observations(_failure_rows(batch_id, request_started, status, message, source_id=source_id, symbols=symbols))
        retry = (
            "do_not_retry" if error.category in {"quota", "entitlement"}
            else "bounded_client_retries_exhausted" if error.category == "transient"
            else "not_retryable"
        )
        return {
            "status": "error",
            "batch_id": batch_id,
            "symbols": {symbol: {"status": status, "error": message} for symbol in symbols},
            "candles_upserted": 0,
            "recovery": {
                "backfill": (
                    "unsupported_by_oanor_quote_endpoint" if source_id == SOURCE
                    else "unsupported_by_source"
                ),
                "retry": retry,
                "error_category": error.category,
                **({"retry_after_seconds": error.retry_after_seconds} if error.retry_after_seconds is not None else {}),
            },
        }

    observations = []
    symbol_results: dict[str, dict[str, Any]] = {}
    for symbol in symbols:
        quote = result.observations.get(symbol)
        if quote is None:
            message = (
                "Oanor response did not contain requested symbol"
                if result.source_id == SOURCE
                else "source batch did not contain requested symbol"
            )
            row = _failure_rows(batch_id, result.request_time, "NO_DATA", message,
                                source_id=result.source_id, symbols=(symbol,))[0]
            row["received_time"] = result.received_time.isoformat()
            row["response_hash"] = result.response_hash
            observations.append(row)
            symbol_results[symbol] = {"status": "NO_DATA", "error": message, "revision_detected": False}
            continue
        if quote.symbol != symbol:
            raise ValueError("source observation symbol does not match requested symbol")
        row = _observation_row(result, batch_id, quote)
        existing = storage.observation_at(symbol, row["observation_time"], source=result.source_id)
        revision = bool(existing and existing.get("response_hash") != row["response_hash"])
        observations.append(row)
        symbol_results[symbol] = {"status": "OK", "error": None, "revision_detected": revision}

    storage.upsert_observations(observations)
    candles_by_interval = {"5m": [], "10m": [], "30m": []}
    empty_buckets_by_interval = {"5m": [], "10m": [], "30m": []}
    for row in observations:
        if row["status"] != "OK":
            continue
        symbol_source_time = _parse_time(row["source_data_time"])
        start, end, day_start = _window(symbol_source_time)
        same_day = [
            item for item in storage.observations_between(
                row["symbol"], day_start.isoformat(), end.isoformat(), source=result.source_id,
            )
            if item.get("source", result.source_id) == result.source_id
        ]
        persisted = [
            item for item in same_day
            if start <= _parse_time(item["observation_time"]) < end
        ]
        previous = storage.previous_observation(
            row["symbol"], start.isoformat(), day_start.isoformat(), source=result.source_id,
        )
        if previous:
            previous_source = previous.get("source")
            if previous_source is not None and previous_source != result.source_id:
                previous = None
            elif previous_source is None and result.source_id != SOURCE:
                # Legacy storage omits source from this query; never anchor another provider to it.
                previous = None
        previous_volume = float(previous["source_volume"]) if previous else None
        previous_time = previous.get("observation_time") if previous else None
        persistable, _, _ = deduplicate_minute_observations(persisted)
        recalculate_volume_deltas(persisted, previous_volume, previous_time)
        storage.upsert_observations(persistable)
        current_minute = floor_minute(symbol_source_time)
        prior_minutes = [
            _parse_time(item["observation_time"])
            for item in same_day
            if _parse_time(item["observation_time"]) < current_minute
        ]
        last_prior = max(prior_minutes) if prior_minutes else None
        for candle_minutes, interval in ((5, "5m"), (10, "10m"), (30, "30m")):
            diagnostic_start = (
                day_start if last_prior is None
                else floor_candle(last_prior, candle_minutes) + timedelta(minutes=candle_minutes)
            )
            candle_rows = persisted
            if last_prior is not None:
                prior_bucket_start = floor_candle(last_prior, candle_minutes)
                prior_bucket_end = prior_bucket_start + timedelta(minutes=candle_minutes)
                if prior_bucket_start < start:
                    candle_rows = [
                        *persisted,
                        *(
                            item for item in same_day
                            if prior_bucket_start <= _parse_time(item["observation_time"]) < prior_bucket_end
                        ),
                    ]
            empty_buckets_by_interval[interval].extend(empty_closed_buckets(
                same_day,
                symbol=row["symbol"],
                now=result.received_time,
                start=diagnostic_start,
                end=end,
                candle_minutes=candle_minutes,
                source=result.source_id,
            ))
            candles_by_interval[interval].extend(
                build_closed_candles(
                    candle_rows,
                    symbol=row["symbol"],
                    now=result.received_time,
                    candle_minutes=candle_minutes,
                    max_missing_observations=max_missing_observations,
                    minimum_coverage_ratio=minimum_coverage_ratio,
                )
            )

    for symbol, item in symbol_results.items():
        observations_between = getattr(storage, "observations_between", None)
        if item["status"] == "OK" or observations_between is None:
            continue
        start, end, day_start = _window(result.source_data_time)
        same_day = [
            stored for stored in observations_between(
                symbol, day_start.isoformat(), end.isoformat(), source=result.source_id,
            )
            if stored.get("source", result.source_id) == result.source_id
        ]
        current_minute = floor_minute(result.source_data_time)
        prior_minutes = [
            _parse_time(stored["observation_time"])
            for stored in same_day
            if _parse_time(stored["observation_time"]) < current_minute
        ]
        last_prior = max(prior_minutes) if prior_minutes else None
        for candle_minutes, interval in ((5, "5m"), (10, "10m"), (30, "30m")):
            diagnostic_start = (
                day_start if last_prior is None
                else floor_candle(last_prior, candle_minutes) + timedelta(minutes=candle_minutes)
            )
            empty_buckets_by_interval[interval].extend(empty_closed_buckets(
                same_day,
                symbol=symbol,
                now=result.received_time,
                start=diagnostic_start,
                end=end,
                candle_minutes=candle_minutes,
                source=result.source_id,
            ))

    for interval, candles in candles_by_interval.items():
        storage.upsert_candles(candles, table=f"candles_{interval}")
    statuses = {item["status"] for item in symbol_results.values()}
    quality_counts = {interval: {state: 0 for state in ("healthy", "degraded", "invalid")} for interval in candles_by_interval}
    for interval, candles in candles_by_interval.items():
        for candle in candles:
            quality_counts[interval][candle["health"]] += 1
    return {
        "status": "ok" if statuses == {"OK"} else "partial",
        "batch_id": batch_id,
        "request_time": result.request_time.isoformat(),
        "received_time": result.received_time.isoformat(),
        "symbols": symbol_results,
        "candles_upserted": sum(len(candles) for candles in candles_by_interval.values()),
        "candles_by_interval": {interval: len(candles) for interval, candles in candles_by_interval.items()},
        "candle_quality_counts": quality_counts,
        "empty_candle_buckets": empty_buckets_by_interval,
        "recovery": {
            "backfill": "unsupported_by_oanor_quote_endpoint" if result.source_id == SOURCE else "unsupported_by_source",
            "retry": "bounded" if result.source_id == SOURCE else "source_policy",
        },
    }
