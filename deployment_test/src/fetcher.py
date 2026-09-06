"""Bounded local Oanor snapshot fetcher and 10-minute candle builder."""

from __future__ import annotations

import argparse
import csv
from datetime import UTC, datetime, time as clock_time, timedelta
import os
from pathlib import Path
import time
from typing import Any
from zoneinfo import ZoneInfo

from dotenv import load_dotenv

from .candles import build_closed_candles
from .fetch_test import _fallback_record, _quote_for_symbol, _record_base, load_config
from .oanor_client import OanorDataError, OanorSETClient
from .quality import inspect_rows, normalize_values
from .storage import (
    CANDLE_FIELDS,
    OBSERVATION_FIELDS,
    append_log,
    capture_payload,
    load_last_good,
    response_hash,
    save_last_good,
    thai_iso,
    write_csv_rows,
)


ROOT = Path(__file__).resolve().parents[1]


def _floor_minute(moment: datetime) -> datetime:
    return moment.replace(second=0, microsecond=0)


def _next_schedule(now: datetime, schedule_second: int) -> datetime:
    target = now.replace(second=schedule_second, microsecond=0)
    return target if target > now else target + timedelta(minutes=1)


def _missing_candle_symbols(path: Path, required_symbols: list[str]) -> list[str]:
    with path.open(newline="", encoding="utf-8") as handle:
        present = {row["symbol"] for row in csv.DictReader(handle)}
    return sorted(set(required_symbols) - present)


def _session_name(moment: datetime, sessions: list[dict[str, str]]) -> str:
    local_time = moment.timetz().replace(tzinfo=None)
    for index, session in enumerate(sessions):
        start = clock_time.fromisoformat(session["start"])
        end = clock_time.fromisoformat(session["end"])
        if start <= local_time < end:
            return "morning" if index == 0 else "afternoon"
    return "outside_session"


def _previous_volume(symbol: str, current_date: datetime.date) -> float | None:
    cached = load_last_good(ROOT / "cache", symbol)
    if not cached:
        return None
    observation = cached.get("latest_observation") or {}
    timestamp = observation.get("timestamp")
    try:
        cached_date = datetime.fromisoformat(str(timestamp)).date()
    except (TypeError, ValueError):
        return None
    if cached_date != current_date:
        return None
    value = observation.get("cumulative_volume")
    return float(value) if value not in (None, "") else None


def _recalculate_volume_deltas(
    rows: list[dict[str, Any]],
    previous_volume: float | None,
) -> None:
    previous = previous_volume
    for row in sorted(rows, key=lambda item: item["observation_time"]):
        current = float(row["source_volume"])
        if previous is None or current < previous:
            row["volume_delta"] = current
        else:
            row["volume_delta"] = current - previous
        previous = current


def _quality_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Adapt observation-ledger rows to the shared OHLCV quality checker."""
    return [
        {
            "timestamp": row["_source_time"],
            "open": row["price"],
            "high": row["price"],
            "low": row["price"],
            "close": row["price"],
            "volume": row["volume_delta"],
        }
        for row in rows
    ]


def _observation_from_quote(
    quote: dict[str, Any],
    *,
    requested_at: datetime,
    received_at: datetime,
    latency_ms: int,
    raw_hash: str,
    timezone_name: str,
) -> tuple[dict[str, Any] | None, list[str]]:
    rows, errors = normalize_values({"data": [quote]}, timezone_name)
    if errors or not rows:
        return None, errors or ["quote did not produce a normalized observation"]
    row = rows[-1]
    source_time = row["timestamp"]
    observation_time = _floor_minute(source_time)
    return (
        {
            "request_time": requested_at.isoformat(),
            "request_time_th": thai_iso(requested_at),
            "received_time": received_at.isoformat(),
            "received_time_th": thai_iso(received_at),
            "source_data_time": source_time.isoformat(),
            "observation_time": observation_time.isoformat(),
            "symbol": str(quote.get("ticker", quote.get("symbol", ""))).upper(),
            "source_symbol": str(quote.get("ticker", quote.get("symbol", ""))).upper(),
            "market": "SET",
            "currency": str(quote.get("currency", "THB")),
            "price": row["close"],
            "source_volume": row["cumulative_volume"],
            "volume_delta": 0.0,
            "latency_ms": latency_ms,
            "data_delay_seconds": round((received_at - source_time).total_seconds(), 3),
            "response_hash": raw_hash,
            "_observation_time": observation_time,
            "_source_time": source_time,
        },
        [],
    )


def _candle_record(
    candle: dict[str, Any],
    *,
    symbol: str,
    retrieved_at: datetime,
    raw_file: str,
    raw_hash: str,
    sessions: list[dict[str, str]],
) -> dict[str, Any]:
    timestamp = datetime.fromisoformat(candle["timestamp"])
    session = _session_name(timestamp, sessions)
    identity = response_hash({"symbol": symbol, "candle": candle})
    return {
        **candle,
        "trade_date": timestamp.date().isoformat(),
        "symbol": symbol,
        "source": "oanor_set",
        "source_symbol": symbol,
        "market": "SET",
        "currency": "THB",
        "interval": "10m",
        "tick_volume": "",
        "spread": "",
        "session": session,
        "is_set_trading_window": session != "outside_session",
        "timezone_verified": True,
        "session_verified": True,
        "source_timezone": "",
        "retrieved_at": retrieved_at.isoformat(),
        "raw_record_id": f"oanor:{symbol}:10m:{candle['timestamp']}:{identity}",
        "raw_file": raw_file,
        "raw_sha256": raw_hash,
    }


def _error_records(config: dict[str, Any], requested_at: datetime, error: Exception) -> list[dict[str, Any]]:
    message = str(error)
    unsupported = any(marker in message for marker in ("HTTP 401", "HTTP 402", "HTTP 403", "subscription"))
    records = []
    for symbol in config["symbols"]:
        record = _record_base(symbol, requested_at, source="oanor_set")
        if unsupported:
            record.update({"status": "UNSUPPORTED_ENTITLEMENT", "error_message": message})
        else:
            record = _fallback_record(record, ROOT / "cache", message)
        records.append(record)
    return records


def run_fetcher(
    config: dict[str, Any],
    *,
    duration_seconds: float,
) -> Path:
    if duration_seconds <= 0:
        raise ValueError("duration_seconds must be positive")
    source = config["source"]
    client = OanorSETClient(
        api_key=os.environ.get(source["api_key_env"], ""),
        base_url=source["rest_url"],
        timeout_seconds=float(config["probe"]["timeout_seconds"]),
        min_request_interval_seconds=float(config["probe"].get("min_request_interval_seconds", 0)),
    )
    run_id = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    output_dir = ROOT / "output" / run_id
    output_dir.mkdir(parents=True, exist_ok=False)
    observation_map: dict[tuple[str, datetime], dict[str, Any]] = {}
    candle_map: dict[tuple[str, str], dict[str, Any]] = {}
    poll_duplicate_counts = {symbol: 0 for symbol in config["symbols"]}
    previous_volumes = {
        symbol: _previous_volume(
            symbol,
            datetime.now(ZoneInfo(config["market"]["timezone"])).date(),
        )
        for symbol in config["symbols"]
    }
    deadline = time.monotonic() + duration_seconds
    sessions = config["market"]["sessions"]
    timezone = ZoneInfo(config["market"]["timezone"])
    schedule_second = int(config["probe"].get("schedule_second", 3))
    if not 0 <= schedule_second <= 59:
        raise ValueError("schedule_second must be between 0 and 59")
    next_request = _next_schedule(datetime.now(timezone), schedule_second)

    while time.monotonic() < deadline:
        remaining = deadline - time.monotonic()
        wait_seconds = (next_request - datetime.now(timezone)).total_seconds()
        if wait_seconds > 0:
            time.sleep(min(wait_seconds, remaining))
            continue
        requested_at = datetime.now(UTC)
        records: list[dict[str, Any]] = []
        try:
            result, retries = client.fetch_with_retry(
                config["symbols"],
                int(config["probe"]["max_retries"]),
                float(config["probe"]["retry_backoff_seconds"]),
            )
        except OanorDataError as error:
            records = _error_records(config, requested_at, error)
            for record in records:
                append_log(ROOT / "logs" / "fetch_log.csv", record)
            print(f"fetch_error status={records[0]['status']} error={records[0]['error_message']}")
            if records[0]["status"] == "UNSUPPORTED_ENTITLEMENT":
                break
        else:
            received_at = datetime.now(UTC)
            raw_hash = response_hash(result.raw_payload)
            capture_name = f"{run_id}_{requested_at.strftime('%H%M%S%fZ')}"
            capture_path = capture_payload(ROOT / "captures", capture_name, result.raw_payload)
            for symbol in config["symbols"]:
                record = _record_base(symbol, requested_at, source="oanor_set")
                quote = _quote_for_symbol(result.payload, symbol)
                observation, errors = (
                    _observation_from_quote(
                        quote,
                        requested_at=requested_at,
                        received_at=received_at,
                        latency_ms=result.latency_ms,
                        raw_hash=raw_hash,
                        timezone_name=config["market"]["timezone"],
                    )
                    if quote is not None
                    else (None, ["Oanor response did not contain requested symbol"])
                )
                if observation is None:
                    record.update({"status": "NO_DATA", "error_message": "; ".join(errors), "retry_count": retries})
                    record = _fallback_record(record, ROOT / "cache", "; ".join(errors))
                    records.append(record)
                    continue

                key = (symbol, observation["_observation_time"])
                if key in observation_map:
                    poll_duplicate_counts[symbol] += 1
                observation_map[key] = observation
                symbol_rows = [
                    item for (item_symbol, _), item in observation_map.items() if item_symbol == symbol
                ]
                _recalculate_volume_deltas(symbol_rows, previous_volumes[symbol])
                normalized_rows = [
                    {
                        "timestamp": item["_observation_time"],
                        "open": item["price"],
                        "high": item["price"],
                        "low": item["price"],
                        "close": item["price"],
                        "volume": item["volume_delta"],
                    }
                    for item in symbol_rows
                ]
                candles = build_closed_candles(
                    normalized_rows,
                    candle_minutes=int(config["probe"]["candle_minutes"]),
                    retrieved_at=received_at,
                )
                for candle in candles:
                    enriched = _candle_record(
                        candle,
                        symbol=symbol,
                        retrieved_at=received_at,
                        raw_file=capture_path.name,
                        raw_hash=raw_hash,
                        sessions=sessions,
                    )
                    candle_map[(symbol, enriched["timestamp"])] = enriched
                inspection = inspect_rows(
                    _quality_rows(symbol_rows),
                    interval_minutes=1,
                    sessions=sessions,
                )
                previous = load_last_good(ROOT / "cache", symbol)
                revision = bool(
                    previous
                    and previous.get("latest_data_time") == observation["source_data_time"]
                    and previous.get("response_hash") != raw_hash
                )
                latest_candle_end = max(
                    (item["bar_end"] for (item_symbol, _), item in candle_map.items() if item_symbol == symbol),
                    default="",
                )
                warning = bool(errors or inspection["duplicate_count"] or inspection["invalid_ohlcv_count"])
                record.update(
                    {
                        "received_time": received_at.isoformat(),
                        "received_time_th": thai_iso(received_at),
                        "available_fields": ",".join(sorted(quote)),
                        "latest_data_time": observation["source_data_time"],
                        "latest_complete_bar_end": latest_candle_end,
                        "candle_count": sum(item_symbol == symbol for item_symbol, _ in candle_map),
                        "candle_ready": any(item_symbol == symbol for item_symbol, _ in candle_map),
                        "latency_ms": result.latency_ms,
                        "data_delay_seconds": observation["data_delay_seconds"],
                        "row_count": inspection["row_count"],
                        "unique_observation_count": inspection["row_count"],
                        "poll_duplicate_count": poll_duplicate_counts[symbol],
                        "missing_count": inspection["missing_count"],
                        "duplicate_count": inspection["duplicate_count"],
                        "invalid_ohlcv_count": inspection["invalid_ohlcv_count"],
                        "out_of_session_count": inspection["out_of_session_count"],
                        "retry_count": retries,
                        "response_hash": raw_hash,
                        "revision_detected": revision,
                        "status": "OK_WITH_WARNINGS" if warning else "OK",
                        "error_message": "; ".join(errors),
                    }
                )
                save_last_good(
                    ROOT / "cache",
                    symbol,
                    {
                        "saved_at": received_at.isoformat(),
                        "latest_data_time": observation["source_data_time"],
                        "latest_complete_bar_end": latest_candle_end,
                        "latest_observation": {
                            "timestamp": observation["_source_time"],
                            "open": observation["price"],
                            "high": observation["price"],
                            "low": observation["price"],
                            "close": observation["price"],
                            "volume": observation["source_volume"],
                            "cumulative_volume": observation["source_volume"],
                        },
                        "candles": [
                            item for (item_symbol, _), item in candle_map.items() if item_symbol == symbol
                        ],
                        "response_hash": raw_hash,
                    },
                )
                records.append(record)

            write_csv_rows(
                output_dir / "observations.csv",
                OBSERVATION_FIELDS,
                sorted(observation_map.values(), key=lambda item: (item["symbol"], item["observation_time"])),
            )
            write_csv_rows(
                output_dir / "candles_10m.csv",
                CANDLE_FIELDS,
                sorted(candle_map.values(), key=lambda item: (item["symbol"], item["timestamp"])),
            )
            for record in records:
                append_log(ROOT / "logs" / "fetch_log.csv", record)
            print(
                " ".join(
                    [
                        f"received={received_at.isoformat()}",
                        f"status={','.join(record['status'] for record in records)}",
                        f"latency_ms={result.latency_ms}",
                        f"observations={len(observation_map)}",
                        f"candles={len(candle_map)}",
                    ]
                )
            )
        next_request += timedelta(minutes=1)
        while next_request <= datetime.now(timezone):
            next_request += timedelta(minutes=1)
    return output_dir


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=ROOT / "config.local.yaml")
    parser.add_argument("--minutes", type=float, default=15)
    parser.add_argument(
        "--schedule-second",
        type=int,
        default=None,
        help="wall-clock second in each minute to fetch (default: config value)",
    )
    parser.add_argument(
        "--require-candle",
        action="store_true",
        help="exit non-zero when this run produces no completed 10m candle",
    )
    args = parser.parse_args()
    if not args.config.exists():
        parser.error(f"missing {args.config}; copy deployment_test/config.example.yaml first")
    load_dotenv(ROOT.parent / ".env")
    config = load_config(args.config)
    if args.schedule_second is not None:
        config.setdefault("probe", {})["schedule_second"] = args.schedule_second
    try:
        output_dir = run_fetcher(config, duration_seconds=args.minutes * 60)
    except OanorDataError as error:
        parser.error(str(error))
    print(f"output_dir={output_dir}")
    if args.require_candle:
        candle_path = output_dir / "candles_10m.csv"
        missing_symbols = _missing_candle_symbols(candle_path, config["symbols"])
        if missing_symbols:
            print(f"ERROR: no completed 10m candle for {','.join(missing_symbols)} in {candle_path}")
            return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
