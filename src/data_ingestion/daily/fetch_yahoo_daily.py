"""Ingest immutable Yahoo daily raw data with provenance and checksums."""

from __future__ import annotations

import argparse
import hashlib
import json
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from datetime import UTC, date, datetime, time as datetime_time, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import yaml

from ..common.artifact_io import USER_AGENT, write_new


BANGKOK = ZoneInfo("Asia/Bangkok")
FetchResult = tuple[bytes, int]
Fetcher = Callable[[str, int, int, float], FetchResult]


def parse_date(value: str, *, field: str) -> date:
    """Parse one ISO date and identify the invalid config field on failure."""
    try:
        return date.fromisoformat(value)
    except ValueError as error:
        raise ValueError(f"{field} must be an ISO date, got {value!r}") from error


def load_ingestion_config(default_path: Path, symbols_path: Path) -> dict[str, Any]:
    """Load and validate the approved Phase 3 daily-ingestion configuration."""
    default_config = yaml.safe_load(default_path.read_text(encoding="utf-8"))
    symbols_config = yaml.safe_load(symbols_path.read_text(encoding="utf-8"))

    data_config = default_config.get("data") or {}
    coverage = data_config.get("historical_coverage") or {}
    source = data_config.get("historical_source") or {}
    configured_symbols = data_config.get("symbols") or []
    symbol_records = symbols_config.get("symbols") or {}

    if coverage.get("strategy") != "fixed_window":
        raise ValueError("data.historical_coverage.strategy must be fixed_window")

    start_date = parse_date(str(coverage.get("start_date")), field="start_date")
    end_date = parse_date(str(coverage.get("end_date")), field="end_date")
    if start_date > end_date:
        raise ValueError("historical coverage start_date must not be after end_date")

    if source.get("name") != "yahoo_chart" or source.get("interval") != "1d":
        raise ValueError("Phase 3 ingestion requires yahoo_chart with interval 1d")

    endpoint = source.get("endpoint")
    if not isinstance(endpoint, str) or "{source_symbol}" not in endpoint:
        raise ValueError("Yahoo endpoint must contain {source_symbol}")

    symbols = []
    for symbol in configured_symbols:
        record = symbol_records.get(symbol) or {}
        source_symbol = (record.get("source_symbols") or {}).get("yahoo_chart")
        if record.get("canonical_symbol") != symbol or not source_symbol:
            raise ValueError(f"Missing Yahoo source mapping for {symbol}")
        symbols.append(
            {
                "symbol": symbol,
                "source_symbol": source_symbol,
                "market": record.get("market"),
                "currency": record.get("currency"),
                "timezone": record.get("timezone"),
            }
        )

    if {record["symbol"] for record in symbols} != {"KBANK", "ADVANC"}:
        raise ValueError("Phase 3 scope must contain exactly KBANK and ADVANC")

    return {
        "contract_version": str((default_config.get("contract") or {}).get("version")),
        "source": source,
        "start_date": start_date,
        "end_date": end_date,
        "symbols": symbols,
        "config_files": [str(default_path), str(symbols_path)],
    }


def yahoo_daily_url(
    endpoint: str,
    source_symbol: str,
    start_date: date,
    end_date: date,
    events: list[str],
) -> tuple[str, dict[str, str | int]]:
    """Build a Yahoo daily URL whose period2 includes the requested end date."""
    start_epoch = int(datetime.combine(start_date, datetime_time.min, BANGKOK).timestamp())
    end_exclusive = end_date + timedelta(days=1)
    end_epoch = int(datetime.combine(end_exclusive, datetime_time.min, BANGKOK).timestamp())
    parameters: dict[str, str | int] = {
        "period1": start_epoch,
        "period2": end_epoch,
        "interval": "1d",
        "events": ",".join(events),
        "includeAdjustedClose": "true",
    }
    url = f"{endpoint.format(source_symbol=source_symbol)}?{urllib.parse.urlencode(parameters)}"
    return url, parameters


def fetch_with_retry(url: str, timeout: int, attempts: int, backoff_seconds: float) -> FetchResult:
    """Fetch one response with bounded retries for transient network failures."""
    if attempts < 1:
        raise ValueError("attempts must be at least 1")

    request = urllib.request.Request(
        url,
        headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
    )
    for attempt in range(1, attempts + 1):
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return response.read(), attempt
        except (TimeoutError, urllib.error.URLError):
            if attempt == attempts:
                raise
            time.sleep(backoff_seconds * attempt)
    raise AssertionError("retry loop exited unexpectedly")


def sha256_hex(payload: bytes) -> str:
    """Return the SHA-256 digest for an immutable raw payload."""
    return hashlib.sha256(payload).hexdigest()


def inspect_yahoo_response(
    payload: bytes,
    *,
    expected_source_symbol: str,
    requested_start: date,
    requested_end: date,
) -> dict[str, Any]:
    """Inspect response completeness without modifying raw provider data."""
    parsed = json.loads(payload.decode("utf-8"))
    chart = parsed.get("chart") or {}
    if chart.get("error"):
        raise ValueError(f"Yahoo response error: {chart['error']}")
    results = chart.get("result") or []
    if len(results) != 1:
        raise ValueError("Yahoo response must contain exactly one chart result")

    result = results[0]
    metadata = result.get("meta") or {}
    timestamps = result.get("timestamp") or []
    quote = ((result.get("indicators") or {}).get("quote") or [{}])[0]
    required_fields = ("open", "high", "low", "close", "volume")
    array_lengths = {field: len(quote.get(field) or []) for field in required_fields}
    problems = []

    if not timestamps:
        problems.append("response contains no timestamps")
    if metadata.get("symbol") != expected_source_symbol:
        problems.append("response symbol does not match request")
    if metadata.get("dataGranularity") != "1d":
        problems.append("response dataGranularity is not 1d")
    if metadata.get("currency") != "THB":
        problems.append("response currency is not THB")
    if metadata.get("exchangeTimezoneName") != "Asia/Bangkok":
        problems.append("response timezone is not Asia/Bangkok")

    row_count = len(timestamps)
    for field, field_length in array_lengths.items():
        if field_length != row_count:
            problems.append(
                f"{field} array length {field_length} does not match timestamp count {row_count}"
            )

    trade_dates = [datetime.fromtimestamp(value, BANGKOK).date() for value in timestamps]
    out_of_range = [
        value.isoformat()
        for value in trade_dates
        if value < requested_start or value > requested_end
    ]
    if out_of_range:
        problems.append("response contains trade dates outside the requested range")

    null_ohlcv_rows = 0
    if all(length == row_count for length in array_lengths.values()):
        null_ohlcv_rows = sum(
            any(quote[field][index] is None for field in required_fields)
            for index in range(row_count)
        )
        if null_ohlcv_rows:
            problems.append(f"response contains {null_ohlcv_rows} null OHLCV rows")

    duplicate_timestamps = row_count - len(set(timestamps))
    if duplicate_timestamps:
        problems.append(f"response contains {duplicate_timestamps} duplicate timestamps")

    adjusted_close = ((result.get("indicators") or {}).get("adjclose") or [{}])[0].get(
        "adjclose"
    )
    return {
        "status": "ok" if not problems else "partial",
        "problems": problems,
        "rows": row_count,
        "null_ohlcv_rows": null_ohlcv_rows,
        "duplicate_timestamps": duplicate_timestamps,
        "actual_start_date": min(trade_dates).isoformat() if trade_dates else None,
        "actual_end_date": max(trade_dates).isoformat() if trade_dates else None,
        "array_lengths": array_lengths,
        "adjusted_close_present": isinstance(adjusted_close, list),
        "metadata": {
            "symbol": metadata.get("symbol"),
            "exchange_name": metadata.get("exchangeName"),
            "instrument_type": metadata.get("instrumentType"),
            "currency": metadata.get("currency"),
            "timezone": metadata.get("exchangeTimezoneName"),
            "data_granularity": metadata.get("dataGranularity"),
        },
    }


def run_ingestion(
    config: dict[str, Any],
    *,
    output_root: Path,
    run_id: str,
    timeout: int,
    attempts: int,
    backoff_seconds: float,
    fetcher: Fetcher = fetch_with_retry,
    retrieved_at: datetime | None = None,
) -> tuple[Path, dict[str, Any]]:
    """Run one immutable extraction and return its run manifest."""
    interval = config["source"]["interval"]
    run_dir = output_root / interval / "_runs" / run_id
    symbol_dirs = {
        item["symbol"]: output_root / interval / item["symbol"] / run_id
        for item in config["symbols"]
    }
    targets = [run_dir, *symbol_dirs.values()]
    existing = [str(path) for path in targets if path.exists()]
    if existing:
        raise FileExistsError(f"Immutable run target already exists: {existing[0]}")

    run_dir.mkdir(parents=True, exist_ok=False)
    for symbol_dir in symbol_dirs.values():
        symbol_dir.mkdir(parents=True, exist_ok=False)

    retrieval_time = (retrieved_at or datetime.now(UTC)).astimezone(UTC)
    events = list(config["source"].get("events") or [])
    symbol_manifests = []
    retrieval_events = []

    for item in config["symbols"]:
        symbol = item["symbol"]
        symbol_dir = symbol_dirs[symbol]
        raw_path = symbol_dir / "response.json"
        manifest_path = symbol_dir / "manifest.json"
        url, parameters = yahoo_daily_url(
            config["source"]["endpoint"],
            item["source_symbol"],
            config["start_date"],
            config["end_date"],
            events,
        )
        started_at = datetime.now(UTC).isoformat()
        manifest: dict[str, Any] = {
            "status": "error",
            "symbol": symbol,
            "source_symbol": item["source_symbol"],
            "source": config["source"]["name"],
            "market": item["market"],
            "currency": item["currency"],
            "timezone": item["timezone"],
            "interval": interval,
            "run_id": run_id,
            "retrieved_at": retrieval_time.isoformat(),
            "request": {
                "url": url,
                "parameters": parameters,
                "timeout_seconds": timeout,
                "max_attempts": attempts,
                "pagination": "not_applicable_single_chart_response",
            },
            "requested_coverage": {
                "start_date": config["start_date"].isoformat(),
                "end_date": config["end_date"].isoformat(),
            },
            "adjustment_policy": {
                "raw_quote_ohlc_retained": True,
                "auto_adjust": False,
                "back_adjust": False,
                "repair": False,
                "adjusted_close_retained_when_present": bool(
                    config["source"].get("retain_adjusted_close")
                ),
            },
            "volume_semantics": config["source"].get("volume_semantics"),
            "storage_policy": config["source"].get("storage_policy"),
            "fallback": config["source"].get("fallback"),
            "raw_payload_unmodified": True,
        }

        try:
            payload, attempt_count = fetcher(url, timeout, attempts, backoff_seconds)
            write_new(raw_path, payload)
            inspection = inspect_yahoo_response(
                payload,
                expected_source_symbol=item["source_symbol"],
                requested_start=config["start_date"],
                requested_end=config["end_date"],
            )
            manifest.update(
                {
                    "status": inspection["status"],
                    "attempt_count": attempt_count,
                    "raw_file": str(raw_path),
                    "raw_bytes": len(payload),
                    "raw_sha256": sha256_hex(payload),
                    "coverage": inspection,
                }
            )
        except Exception as error:
            manifest["error"] = f"{type(error).__name__}: {error}"

        manifest_payload = json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8") + b"\n"
        write_new(manifest_path, manifest_payload)
        symbol_manifests.append(manifest)
        retrieval_events.append(
            {
                "event": "symbol_retrieval_finished",
                "started_at": started_at,
                "finished_at": datetime.now(UTC).isoformat(),
                "symbol": symbol,
                "status": manifest["status"],
                "manifest_file": str(manifest_path),
            }
        )

    run_status = "ok" if all(item["status"] == "ok" for item in symbol_manifests) else "partial"
    run_manifest = {
        "status": run_status,
        "phase": "Phase 3 - Raw ingestion",
        "contract_version": config["contract_version"],
        "run_id": run_id,
        "retrieved_at": retrieval_time.isoformat(),
        "source": config["source"]["name"],
        "interval": interval,
        "requested_coverage": {
            "start_date": config["start_date"].isoformat(),
            "end_date": config["end_date"].isoformat(),
        },
        "config_files": config["config_files"],
        "symbols": symbol_manifests,
    }
    log_payload = b"".join(
        json.dumps(event, ensure_ascii=False).encode("utf-8") + b"\n"
        for event in retrieval_events
    )
    write_new(run_dir / "retrieval_log.jsonl", log_payload)
    manifest_payload = json.dumps(run_manifest, ensure_ascii=False, indent=2).encode("utf-8") + b"\n"
    write_new(run_dir / "manifest.json", manifest_payload)
    return run_dir, run_manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=Path("configs/default.yaml"))
    parser.add_argument("--symbols-config", type=Path, default=Path("configs/symbols.yaml"))
    parser.add_argument(
        "--output-root",
        type=Path,
        default=Path("data/raw/yahoo_chart"),
        help="Ignored private raw-data root.",
    )
    parser.add_argument("--run-id", help="Immutable run identifier; defaults to UTC timestamp.")
    parser.add_argument("--timeout", type=int, default=30)
    parser.add_argument("--attempts", type=int, default=3)
    parser.add_argument("--backoff-seconds", type=float, default=1.0)
    args = parser.parse_args()

    now = datetime.now(UTC)
    run_id = args.run_id or now.strftime("%Y%m%dT%H%M%S%fZ")
    config = load_ingestion_config(args.config, args.symbols_config)
    run_dir, manifest = run_ingestion(
        config,
        output_root=args.output_root,
        run_id=run_id,
        timeout=args.timeout,
        attempts=args.attempts,
        backoff_seconds=args.backoff_seconds,
        retrieved_at=now,
    )
    print(run_dir)
    print(json.dumps(manifest, ensure_ascii=False, indent=2))
    return 0 if manifest["status"] == "ok" else 1


if __name__ == "__main__":
    raise SystemExit(main())
