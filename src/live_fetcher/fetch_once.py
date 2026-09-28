"""Fetch one Oanor batch, persist observations, and build ready candles."""

from __future__ import annotations

from datetime import UTC, datetime, time, timedelta
import hashlib
import json
from typing import Any, Callable
from uuid import uuid4
from zoneinfo import ZoneInfo

from . import CURRENCY, MARKET, SESSIONS, SOURCE, SYMBOLS, TIMEZONE
from .oanor_client import FetchResult, OanorClient, OanorEntitlementError, OanorError
from .supabase_storage import SupabaseStorage


THAI_TIMEZONE = ZoneInfo(TIMEZONE)


def utc_now() -> datetime:
    return datetime.now(UTC)


def floor_minute(moment: datetime) -> datetime:
    return moment.replace(second=0, microsecond=0)


def floor_candle(moment: datetime, candle_minutes: int = 10) -> datetime:
    if candle_minutes <= 0:
        raise ValueError("candle_minutes must be positive")
    local = moment.astimezone(THAI_TIMEZONE)
    return local.replace(
        minute=local.minute - local.minute % candle_minutes,
        second=0,
        microsecond=0,
    )


def _session_for_bar(start: datetime, end: datetime) -> str | None:
    local_start = start.astimezone(THAI_TIMEZONE)
    local_end = end.astimezone(THAI_TIMEZONE)
    if local_start.date() != local_end.date():
        return None
    for name, start_text, end_text in SESSIONS:
        session_start = time.fromisoformat(start_text)
        session_end = time.fromisoformat(end_text)
        if session_start <= local_start.time() and local_end.time() <= session_end:
            return name
    return None


def sanitize_error(error: Exception, secrets: tuple[str, ...] = ()) -> str:
    message = str(error) or type(error).__name__
    for secret in secrets:
        if secret:
            message = message.replace(secret, "[redacted]")
    return message[:500]


def _observation_row(result: FetchResult, batch_id: str, quote: dict[str, Any]) -> dict[str, Any]:
    source_time = result.source_data_time
    observation_time = floor_minute(source_time)
    return {
        "batch_id": batch_id,
        "symbol": quote["symbol"],
        "source": SOURCE,
        "source_symbol": quote["source_symbol"],
        "request_time": result.request_time.isoformat(),
        "received_time": result.received_time.isoformat(),
        "source_data_time": source_time.isoformat(),
        "observation_time": observation_time.isoformat(),
        "market": MARKET,
        "currency": CURRENCY,
        "price": quote["price"],
        "source_volume": quote["source_volume"],
        "volume_delta": None,
        "latency_ms": result.latency_ms,
        "data_delay_seconds": round((result.received_time - source_time.astimezone(UTC)).total_seconds(), 3),
        "response_hash": result.response_hash,
        "status": "OK",
        "error_message": None,
    }


def _failure_rows(batch_id: str, request_time: datetime, status: str, error: str) -> list[dict[str, Any]]:
    return [
        {
            "batch_id": batch_id,
            "symbol": symbol,
            "source": SOURCE,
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
        for symbol in SYMBOLS
    ]


def recalculate_volume_deltas(rows: list[dict[str, Any]], previous_volume: float | None) -> None:
    previous = previous_volume
    for row in sorted(rows, key=lambda item: item["observation_time"]):
        current = float(row["source_volume"])
        row["volume_delta"] = current if previous is None or current < previous else current - previous
        previous = current


def _parse_time(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("stored timestamp has no timezone")
    return parsed


def build_closed_candles(
    rows: list[dict[str, Any]],
    *,
    symbol: str,
    now: datetime,
    candle_minutes: int = 10,
) -> list[dict[str, Any]]:
    """Build only closed, in-session buckets with every persisted source minute."""
    if candle_minutes <= 0:
        raise ValueError("candle_minutes must be positive")
    buckets: dict[datetime, list[dict[str, Any]]] = {}
    for row in rows:
        observed_at = _parse_time(row["observation_time"])
        buckets.setdefault(floor_candle(observed_at, candle_minutes), []).append(row)

    candles = []
    for start, bucket in sorted(buckets.items()):
        end = start + timedelta(minutes=candle_minutes)
        session = _session_for_bar(start, end)
        if session is None or end >= now.astimezone(THAI_TIMEZONE):
            continue
        by_time = {_parse_time(row["observation_time"]): row for row in bucket}
        expected = {start + timedelta(minutes=offset) for offset in range(candle_minutes)}
        if set(by_time) != expected or any(row.get("volume_delta") is None for row in by_time.values()):
            continue
        ordered = [by_time[start + timedelta(minutes=offset)] for offset in range(candle_minutes)]
        lineage = [
            {"observation_time": row["observation_time"], "response_hash": row["response_hash"]}
            for row in ordered
        ]
        raw_sha256 = hashlib.sha256(
            json.dumps(lineage, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()
        prices = [float(row["price"]) for row in ordered]
        candles.append(
            {
                "timestamp": start.isoformat(),
                "bar_end": end.isoformat(),
                "trade_date": start.date().isoformat(),
                "symbol": symbol,
                "source": SOURCE,
                "source_symbol": symbol,
                "market": MARKET,
                "currency": CURRENCY,
                "interval": f"{candle_minutes}m",
                "open": prices[0],
                "high": max(prices),
                "low": min(prices),
                "close": prices[-1],
                "volume": sum(float(row["volume_delta"]) for row in ordered),
                "tick_volume": None,
                "spread": None,
                "session": session,
                "is_set_trading_window": True,
                "is_complete": True,
                "timezone_verified": True,
                "session_verified": True,
                "source_timezone": None,
                "retrieved_at": now.isoformat(),
                "raw_record_id": f"oanor:{symbol}:{candle_minutes}m:{start.isoformat()}:{raw_sha256}",
                "raw_file": None,
                "raw_sha256": raw_sha256,
            }
        )
    return candles


def _window(source_time: datetime) -> tuple[datetime, datetime, datetime]:
    current_start = floor_candle(source_time, 30)
    start = current_start - timedelta(minutes=30)
    end = floor_minute(source_time) + timedelta(minutes=1)
    local_day_start = current_start.replace(hour=0, minute=0, second=0, microsecond=0)
    return start, end, local_day_start


def fetch_once(
    client: OanorClient,
    storage: SupabaseStorage,
    *,
    clock: Callable[[], datetime] = utc_now,
) -> dict[str, Any]:
    batch_id = str(uuid4())
    request_started = clock()
    try:
        result = client.fetch_quotes(SYMBOLS)
    except OanorError as error:
        status = "UNSUPPORTED_ENTITLEMENT" if isinstance(error, OanorEntitlementError) else "ERROR"
        message = sanitize_error(error, (client.api_key, storage.service_role_key))
        storage.upsert_observations(_failure_rows(batch_id, request_started, status, message))
        return {
            "status": "error",
            "batch_id": batch_id,
            "symbols": {symbol: {"status": status, "error": message} for symbol in SYMBOLS},
            "candles_upserted": 0,
        }

    observations = []
    symbol_results: dict[str, dict[str, Any]] = {}
    for symbol in SYMBOLS:
        quote = result.quotes.get(symbol)
        if quote is None:
            message = "Oanor response did not contain requested symbol"
            row = _failure_rows(batch_id, result.request_time, "NO_DATA", message)[SYMBOLS.index(symbol)]
            row["received_time"] = result.received_time.isoformat()
            row["response_hash"] = result.response_hash
            observations.append(row)
            symbol_results[symbol] = {"status": "NO_DATA", "error": message, "revision_detected": False}
            continue
        row = _observation_row(result, batch_id, quote)
        existing = storage.observation_at(symbol, row["observation_time"])
        revision = bool(existing and existing.get("response_hash") != row["response_hash"])
        observations.append(row)
        symbol_results[symbol] = {"status": "OK", "error": None, "revision_detected": revision}

    storage.upsert_observations(observations)
    candles_by_interval = {"5m": [], "10m": [], "30m": []}
    for row in observations:
        if row["status"] != "OK":
            continue
        start, end, day_start = _window(_parse_time(row["source_data_time"]))
        persisted = storage.observations_between(row["symbol"], start.isoformat(), end.isoformat())
        previous = storage.previous_observation(row["symbol"], start.isoformat(), day_start.isoformat())
        previous_volume = float(previous["source_volume"]) if previous else None
        recalculate_volume_deltas(persisted, previous_volume)
        storage.upsert_observations(persisted)
        for candle_minutes, interval in ((5, "5m"), (10, "10m"), (30, "30m")):
            candles_by_interval[interval].extend(
                build_closed_candles(
                    persisted,
                    symbol=row["symbol"],
                    now=result.received_time,
                    candle_minutes=candle_minutes,
                )
            )

    for interval, candles in candles_by_interval.items():
        storage.upsert_candles(candles, table=f"candles_{interval}")
    statuses = {item["status"] for item in symbol_results.values()}
    return {
        "status": "ok" if statuses == {"OK"} else "partial",
        "batch_id": batch_id,
        "request_time": result.request_time.isoformat(),
        "received_time": result.received_time.isoformat(),
        "symbols": symbol_results,
        "candles_upserted": sum(len(candles) for candles in candles_by_interval.values()),
        "candles_by_interval": {interval: len(candles) for interval, candles in candles_by_interval.items()},
    }
