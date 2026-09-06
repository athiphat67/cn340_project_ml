"""Run Oanor freshness, quality, revision, and fallback probes."""

from __future__ import annotations

import argparse
from datetime import UTC, datetime, timedelta
import os
from pathlib import Path
import time
from typing import Any

from dotenv import load_dotenv
import yaml

from .candles import build_closed_candles
from .quality import inspect_rows, normalize_values
from .oanor_client import OanorDataError, OanorSETClient, extract_quotes as extract_oanor_quotes
from .storage import append_log, capture_payload, load_last_good, response_hash, save_last_good, thai_iso


ROOT = Path(__file__).resolve().parents[1]


def load_config(path: Path) -> dict[str, Any]:
    loaded = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(loaded, dict):
        raise ValueError(f"config must be a YAML object: {path}")
    return loaded


def utc_now() -> datetime:
    return datetime.now(UTC)


def _record_base(
    symbol: str,
    requested_at: datetime,
    *,
    source: str = "oanor_set",
    transport: str = "rest",
) -> dict[str, Any]:
    return {
        "request_time": requested_at.isoformat(),
        "request_time_th": thai_iso(requested_at),
        "received_time": "",
        "received_time_th": "",
        "source": source,
        "transport": transport,
        "symbol": symbol,
        "available_fields": "",
        "latest_data_time": "",
        "latest_complete_bar_end": "",
        "candle_count": 0,
        "candle_ready": False,
        "latency_ms": "",
        "data_delay_seconds": "",
        "row_count": "",
        "unique_observation_count": "",
        "poll_duplicate_count": 0,
        "missing_count": "",
        "duplicate_count": "",
        "invalid_ohlcv_count": "",
        "out_of_session_count": "",
        "future_timestamp_count": "",
        "status": "FAILED",
        "retry_count": 0,
        "fallback_used": False,
        "fallback_data_time": "",
        "response_hash": "",
        "revision_detected": False,
        "error_message": "",
    }


def build_client(config: dict[str, Any]) -> Any:
    source = config["source"]
    return OanorSETClient(
        api_key=os.environ.get(source["api_key_env"], ""),
        base_url=source["rest_url"],
        timeout_seconds=float(config["probe"]["timeout_seconds"]),
        min_request_interval_seconds=float(config["probe"].get("min_request_interval_seconds", 0)),
    )


def _quote_for_symbol(payload: dict[str, Any], symbol: str) -> dict[str, Any] | None:
    wanted = symbol.split(":", 1)[-1].upper()
    for quote in extract_oanor_quotes(payload):
        actual = str(quote.get("symbol", quote.get("ticker", ""))).split(":", 1)[-1].upper()
        if actual == wanted:
            return quote
    return None


def _fallback_record(record: dict[str, Any], cache_dir: Path, error: str) -> dict[str, Any]:
    cached = load_last_good(cache_dir, record["symbol"])
    record["error_message"] = error
    if cached is None or not (
        cached.get("latest_complete_bar_end")
        or cached.get("candles")
    ):
        return record
    fallback_time = cached.get("latest_complete_bar_end") or cached.get("latest_data_time", "")
    record.update(
        {
            "status": "FALLBACK",
            "fallback_used": True,
            "fallback_data_time": fallback_time,
            "latest_complete_bar_end": cached.get("latest_complete_bar_end", ""),
            "latest_data_time": cached.get("latest_data_time", ""),
            "candle_count": len(cached.get("candles") or []),
            "candle_ready": True,
        }
    )
    return record


def _process_quote(
    config: dict[str, Any],
    record: dict[str, Any],
    quote: dict[str, Any] | None,
    *,
    received_at: datetime,
    latency_ms: int,
    retries: int,
    payload: dict[str, Any],
    capture: bool,
    allow_fallback: bool,
) -> dict[str, Any]:
    if quote is None:
        if allow_fallback:
            return _fallback_record(record, ROOT / "cache", "SET response did not contain requested symbol")
        record.update({"status": "NO_DATA", "error_message": "SET response did not contain requested symbol"})
        return record

    rows, parsing_errors = normalize_values({"data": [quote]}, config["market"]["timezone"])
    inspection = inspect_rows(rows, interval_minutes=1, sessions=config["market"]["sessions"])
    latest_time = rows[-1]["timestamp"] if rows else None
    candles = build_closed_candles(
        rows,
        candle_minutes=int(config["probe"]["candle_minutes"]),
        retrieved_at=received_at,
    )
    future_timestamp_count = sum(
        row["timestamp"].astimezone(UTC) > received_at + timedelta(minutes=1) for row in rows
    )
    cache_dir = ROOT / "cache"
    previous = load_last_good(cache_dir, record["symbol"])
    current_hash = response_hash({"data": [quote]})
    revision_detected = bool(
        previous
        and previous.get("latest_data_time") == inspection["latest_data_time"]
        and previous.get("response_hash") != current_hash
    )
    warning = (
        not rows
        or parsing_errors
        or inspection["missing_count"]
        or inspection["duplicate_count"]
        or inspection["invalid_ohlcv_count"]
        or inspection["out_of_session_count"]
        or future_timestamp_count
    )
    record.update(
        {
            "received_time": received_at.isoformat(),
            "received_time_th": thai_iso(received_at),
            "available_fields": ",".join(sorted(quote)),
            "latest_data_time": inspection["latest_data_time"] or "",
            "latest_complete_bar_end": candles[-1]["bar_end"] if candles else "",
            "candle_count": len(candles),
            "candle_ready": bool(candles),
            "latency_ms": latency_ms,
            "data_delay_seconds": round((received_at - latest_time.astimezone(UTC)).total_seconds()) if latest_time else "",
            "row_count": inspection["row_count"],
            "unique_observation_count": inspection["row_count"],
            "missing_count": inspection["missing_count"],
            "duplicate_count": inspection["duplicate_count"],
            "invalid_ohlcv_count": inspection["invalid_ohlcv_count"],
            "out_of_session_count": inspection["out_of_session_count"],
            "future_timestamp_count": future_timestamp_count,
            "status": "OK_WITH_WARNINGS" if warning else "OK",
            "retry_count": retries,
            "response_hash": current_hash,
            "revision_detected": revision_detected,
            "error_message": "; ".join(parsing_errors),
        }
    )
    if capture:
        capture_payload(
            ROOT / "captures",
            f"{datetime.fromisoformat(record['request_time']).strftime('%Y%m%dT%H%M%S%fZ')}_batch",
            payload,
        )
    if rows and not parsing_errors:
        save_last_good(
            cache_dir,
            record["symbol"],
            {
                "saved_at": received_at.isoformat(),
                "latest_data_time": inspection["latest_data_time"],
                "latest_complete_bar_end": candles[-1]["bar_end"] if candles else "",
                "latest_observation": rows[-1],
                "candles": candles,
                "response_hash": current_hash,
            },
        )
    return record


def _failed_records(
    config: dict[str, Any],
    requested_at: datetime,
    error: Exception,
    *,
    allow_fallback: bool = False,
) -> list[dict[str, Any]]:
    status = "UNSUPPORTED_ENTITLEMENT" if any(
        marker in str(error) for marker in ("HTTP 401", "HTTP 402", "HTTP 403", "subscription is required")
    ) else "FAILED"
    source = config["source"]["name"]
    records = []
    for symbol in config["symbols"]:
        record = _record_base(symbol, requested_at, source=source)
        record.update({"status": status, "error_message": str(error)})
        if allow_fallback:
            record = _fallback_record(record, ROOT / "cache", str(error))
        records.append(record)
    return records


def preflight(config: dict[str, Any], client: Any) -> list[dict[str, Any]]:
    """Verify production-key access and both requested symbols in one batch."""
    requested_at = utc_now()
    try:
        result, retries = client.fetch_with_retry(
            config["symbols"],
            int(config["probe"]["max_retries"]),
            float(config["probe"]["retry_backoff_seconds"]),
        )
    except OanorDataError as error:
        records = _failed_records(config, requested_at, error)
    else:
        received_at = utc_now()
        records = []
        for symbol in config["symbols"]:
            record = _process_quote(
                config,
                _record_base(symbol, requested_at, source=config["source"]["name"]),
                _quote_for_symbol(result.payload, symbol),
                received_at=received_at,
                latency_ms=result.latency_ms,
                retries=retries,
                payload=getattr(result, "raw_payload", result.payload),
                capture=False,
                allow_fallback=False,
            )
            if record["status"] in {"OK", "OK_WITH_WARNINGS"}:
                record["status"] = "PRECHECK_OK"
            records.append(record)
    for record in records:
        append_log(ROOT / "logs" / "fetch_log.csv", record)
    return records


def probe_batch(config: dict[str, Any], client: Any) -> list[dict[str, Any]]:
    requested_at = utc_now()
    try:
        result, retries = client.fetch_with_retry(
            config["symbols"],
            int(config["probe"]["max_retries"]),
            float(config["probe"]["retry_backoff_seconds"]),
        )
    except OanorDataError as error:
        records = _failed_records(config, requested_at, error, allow_fallback=True)
    else:
        received_at = utc_now()
        records = [
            _process_quote(
                config,
                _record_base(symbol, requested_at, source=config["source"]["name"]),
                _quote_for_symbol(result.payload, symbol),
                received_at=received_at,
                latency_ms=result.latency_ms,
                retries=retries,
                payload=getattr(result, "raw_payload", result.payload),
                capture=index == 0,
                allow_fallback=True,
            )
            for index, symbol in enumerate(config["symbols"])
        ]
    for record in records:
        append_log(ROOT / "logs" / "fetch_log.csv", record)
    return records


def run_probe(config: dict[str, Any], *, repeats: int, force_failure: bool) -> list[dict[str, Any]]:
    if force_failure:
        records = [
            _fallback_record(
                _record_base(symbol, utc_now(), source=config["source"]["name"]),
                ROOT / "cache",
                "forced failure for fallback test",
            )
            for symbol in config["symbols"]
        ]
        for record in records:
            append_log(ROOT / "logs" / "fetch_log.csv", record)
        return records
    client = build_client(config)
    records = preflight(config, client)
    if any(record["status"] != "PRECHECK_OK" for record in records):
        return records
    for repeat in range(repeats):
        records.extend(probe_batch(config, client))
        if repeat < repeats - 1:
            time.sleep(float(config["probe"]["repeat_interval_seconds"]))
    return records


def print_records(records: list[dict[str, Any]]) -> None:
    for record in records:
        print(
            " ".join(
                [
                    f"symbol={record['symbol']}",
                    f"status={record['status']}",
                    f"latest={record['latest_data_time'] or '-'}",
                    f"latency_ms={record['latency_ms'] or '-'}",
                    f"fallback={record['fallback_used']}",
                ]
            )
        )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=ROOT / "config.local.yaml")
    parser.add_argument("--mode", choices=("preflight", "probe", "fallback"), default="preflight")
    parser.add_argument("--repeats", type=int, default=None)
    args = parser.parse_args()
    if not args.config.exists():
        parser.error(f"missing {args.config}; copy deployment_test/config.example.yaml first")
    load_dotenv(ROOT.parent / ".env")
    config = load_config(args.config)
    try:
        if args.mode == "preflight":
            records = preflight(config, build_client(config))
        elif args.mode == "fallback":
            records = run_probe(config, repeats=1, force_failure=True)
        else:
            repeats = args.repeats if args.repeats is not None else int(config["probe"]["repeat_count"])
            if repeats < 1:
                parser.error("--repeats must be positive")
            records = run_probe(config, repeats=repeats, force_failure=False)
    except OanorDataError as error:
        parser.error(str(error))
    print_records(records)
    return 0 if all(record["status"] not in {"FAILED", "UNSUPPORTED_ENTITLEMENT", "NO_DATA"} for record in records) else 1


if __name__ == "__main__":
    raise SystemExit(main())
