"""Ingest immutable SETSMART EOD raw data with provenance and checksums."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import yaml

from ..common.artifact_io import USER_AGENT, write_new


FetchResult = tuple[bytes, int]
Fetcher = Callable[[str, str, int, int, float], FetchResult]

# Defaults from Company Fundamental Data - API Specification V1.0 (2023-12-13).
# They stay here only as a fallback; configs/default.yaml wins when it declares
# data.setsmart_source, per the configuration rule in configs/README.md.
DEFAULT_ENDPOINT = "https://www.setsmart.com/api/listed-company-api/eod-price-by-symbol"
DEFAULT_MAX_YEARS_PER_REQUEST = 6
DEFAULT_ADJUSTED_PRICE_FLAGS = ("N", "Y")
DEFAULT_CANONICAL_FLAG = "N"
DEFAULT_API_KEY_ENV = "SETSMART_API_KEY"
REQUIRED_RECORD_FIELDS = ("date", "symbol", "open", "high", "low", "close")


class SetsmartRequestError(RuntimeError):
    """A SETSMART request the provider rejected on its own terms."""


def parse_date(value: str, *, field: str) -> date:
    """Parse one ISO date and identify the invalid config field on failure."""
    try:
        return date.fromisoformat(value)
    except ValueError as error:
        raise ValueError(f"{field} must be an ISO date, got {value!r}") from error


def load_setsmart_config(
    default_path: Path,
    symbols_path: Path,
    *,
    start_date: date | None = None,
    end_date: date | None = None,
) -> dict[str, Any]:
    """Load the SETSMART ingestion configuration without touching the Yahoo contract."""
    default_config = yaml.safe_load(default_path.read_text(encoding="utf-8"))
    symbols_config = yaml.safe_load(symbols_path.read_text(encoding="utf-8"))

    data_config = default_config.get("data") or {}
    source = dict(data_config.get("setsmart_source") or {})
    coverage = data_config.get("historical_coverage") or {}
    configured_symbols = data_config.get("symbols") or []
    symbol_records = symbols_config.get("symbols") or {}

    source.setdefault("name", "setsmart_eod")
    source.setdefault("endpoint", DEFAULT_ENDPOINT)
    source.setdefault("interval", "1d")
    source.setdefault("adjusted_price_flags", list(DEFAULT_ADJUSTED_PRICE_FLAGS))
    source.setdefault("canonical_adjusted_price_flag", DEFAULT_CANONICAL_FLAG)
    source.setdefault("max_years_per_request", DEFAULT_MAX_YEARS_PER_REQUEST)
    source.setdefault("api_key_env", DEFAULT_API_KEY_ENV)

    if source["interval"] != "1d":
        raise ValueError("SETSMART ingestion currently supports interval 1d only")

    flags = [str(flag).upper() for flag in source["adjusted_price_flags"]]
    if not flags or any(flag not in {"N", "Y"} for flag in flags):
        raise ValueError("adjusted_price_flags must be a non-empty subset of ['N', 'Y']")
    if source["canonical_adjusted_price_flag"] not in flags:
        raise ValueError("canonical_adjusted_price_flag must be one of adjusted_price_flags")
    source["adjusted_price_flags"] = flags

    max_years = int(source["max_years_per_request"])
    if max_years < 1:
        raise ValueError("max_years_per_request must be at least 1")
    source["max_years_per_request"] = max_years

    if "api_key" in source or "apiKey" in source:
        raise ValueError("API keys must live in .env, never in a YAML config")

    # The SETSMART window is shorter than the contract's historical coverage, so its
    # own coverage block wins over the Yahoo-era window when both are present.
    source_coverage = source.get("coverage") or {}
    resolved_start = start_date or parse_date(
        str(source_coverage.get("start_date") or coverage.get("start_date")),
        field="start_date",
    )
    resolved_end = end_date or parse_date(
        str(source_coverage.get("end_date") or coverage.get("end_date")),
        field="end_date",
    )
    if resolved_start > resolved_end:
        raise ValueError("start_date must not be after end_date")

    package_start_value = source.get("package_history_start")
    if package_start_value:
        package_start = parse_date(str(package_start_value), field="package_history_start")
        source["package_history_start"] = package_start.isoformat()
        if resolved_start < package_start:
            # SETSMART rejects the whole request rather than clipping it, so fail here
            # with a message that names the boundary instead of burning an API call.
            raise ValueError(
                f"start_date {resolved_start.isoformat()} is before the SETSMART package "
                f"history start {package_start.isoformat()}. Use yahoo_chart for the "
                f"earlier window, as data/SETSMART_SOURCE_EVALUATION.md describes."
            )

    symbols = []
    for symbol in configured_symbols:
        record = symbol_records.get(symbol) or {}
        if record.get("canonical_symbol") != symbol:
            raise ValueError(f"Missing canonical symbol mapping for {symbol}")
        # SETSMART addresses securities by their SET symbol, so the provider symbol
        # equals the canonical symbol unless symbols.yaml overrides it explicitly.
        source_symbol = (record.get("source_symbols") or {}).get("setsmart_eod", symbol)
        symbols.append(
            {
                "symbol": symbol,
                "source_symbol": source_symbol,
                "market": record.get("market"),
                "currency": record.get("currency"),
                "timezone": record.get("timezone"),
            }
        )

    if not symbols:
        raise ValueError("data.symbols must not be empty")

    return {
        "contract_version": str((default_config.get("contract") or {}).get("version")),
        "source": source,
        "start_date": resolved_start,
        "end_date": resolved_end,
        "symbols": symbols,
        "config_files": [str(default_path), str(symbols_path)],
    }


def chunk_date_range(
    start_date: date, end_date: date, max_years: int
) -> list[tuple[date, date]]:
    """Split a range into windows the API accepts, honouring its per-request year limit."""
    if start_date > end_date:
        raise ValueError("start_date must not be after end_date")

    chunks: list[tuple[date, date]] = []
    window_start = start_date
    while window_start <= end_date:
        try:
            boundary = window_start.replace(year=window_start.year + max_years)
        except ValueError:
            # 29 February shifted into a non-leap year.
            boundary = window_start.replace(year=window_start.year + max_years, day=28)
        window_end = min(boundary - timedelta(days=1), end_date)
        chunks.append((window_start, window_end))
        window_start = window_end + timedelta(days=1)
    return chunks


def setsmart_eod_url(
    endpoint: str,
    source_symbol: str,
    start_date: date,
    end_date: date,
    adjusted_price_flag: str,
) -> tuple[str, dict[str, str]]:
    """Build one SETSMART EOD request URL and return its query parameters."""
    parameters = {
        "symbol": source_symbol,
        "startDate": start_date.isoformat(),
        "endDate": end_date.isoformat(),
        "adjustedPriceFlag": adjusted_price_flag,
    }
    return f"{endpoint}?{urllib.parse.urlencode(parameters)}", parameters


def resolve_api_key(env_name: str) -> str:
    """Read the API key from the environment and refuse to continue without it."""
    api_key = os.environ.get(env_name, "").strip()
    if not api_key:
        raise ValueError(
            f"{env_name} is not set. Create an API key at SETSMART Tools > API Service "
            f"and put it in .env as {env_name}=<key>."
        )
    return api_key


def is_retryable_http_error(status_code: int, body: str) -> bool:
    """Decide whether one more attempt could plausibly succeed.

    SETSMART answers a rejected request with HTTP 500 and a ``"status":"fail"``
    envelope rather than a 4xx, so an out-of-package date range would otherwise
    burn every retry before reporting a problem no retry can fix.
    """
    if status_code in {400, 401, 403, 404}:
        return False
    return '"status":"fail"' not in body.replace(" ", "")


def fetch_with_retry(
    url: str, api_key: str, timeout: int, attempts: int, backoff_seconds: float
) -> FetchResult:
    """Fetch one response with bounded retries for transient network failures."""
    if attempts < 1:
        raise ValueError("attempts must be at least 1")

    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/json",
            "api-key": api_key,
        },
    )
    for attempt in range(1, attempts + 1):
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return response.read(), attempt
        except urllib.error.HTTPError as error:
            body = error.read().decode("utf-8", "replace").strip()
            if not is_retryable_http_error(error.code, body):
                raise SetsmartRequestError(f"HTTP {error.code}: {body[:300]}") from error
            if attempt == attempts:
                raise SetsmartRequestError(f"HTTP {error.code}: {body[:300]}") from error
            time.sleep(backoff_seconds * attempt)
        except (TimeoutError, urllib.error.URLError):
            if attempt == attempts:
                raise
            time.sleep(backoff_seconds * attempt)
    raise AssertionError("retry loop exited unexpectedly")


def sha256_hex(payload: bytes) -> str:
    """Return the SHA-256 digest for an immutable raw payload."""
    return hashlib.sha256(payload).hexdigest()


def inspect_setsmart_response(
    payload: bytes,
    *,
    expected_symbol: str,
    expected_flag: str,
    requested_start: date,
    requested_end: date,
) -> dict[str, Any]:
    """Inspect response completeness without modifying raw provider data."""
    parsed = json.loads(payload.decode("utf-8"))
    if isinstance(parsed, dict):
        message = parsed.get("message") or parsed.get("error") or parsed
        raise ValueError(f"SETSMART response error: {message}")
    if not isinstance(parsed, list):
        raise ValueError("SETSMART response must be a JSON array of EOD records")

    problems = []
    if not parsed:
        problems.append("response contains no records")

    trade_dates: list[date] = []
    missing_fields = 0
    null_ohlc_rows = 0
    zero_volume_rows = 0
    wrong_symbol_rows = 0
    wrong_flag_rows = 0
    security_types = set()

    for record in parsed:
        if not isinstance(record, dict):
            raise ValueError("SETSMART response must contain JSON objects")
        if any(field not in record for field in REQUIRED_RECORD_FIELDS):
            missing_fields += 1
            continue
        if record["symbol"] != expected_symbol:
            wrong_symbol_rows += 1
        if str(record.get("adjustedPriceFlag", "")).upper() != expected_flag:
            wrong_flag_rows += 1
        security_types.add(record.get("securityType"))
        trade_dates.append(parse_date(str(record["date"]), field="record date"))
        if any(record[field] is None for field in ("open", "high", "low", "close")):
            null_ohlc_rows += 1
        if not record.get("totalVolume"):
            zero_volume_rows += 1

    if missing_fields:
        problems.append(f"response contains {missing_fields} records missing required fields")
    if wrong_symbol_rows:
        problems.append(f"response contains {wrong_symbol_rows} records for another symbol")
    if wrong_flag_rows:
        problems.append(f"response contains {wrong_flag_rows} records with an unexpected flag")
    if null_ohlc_rows:
        problems.append(f"response contains {null_ohlc_rows} null OHLC rows")

    out_of_range = [
        value.isoformat()
        for value in trade_dates
        if value < requested_start or value > requested_end
    ]
    if out_of_range:
        problems.append("response contains trade dates outside the requested range")

    duplicate_dates = len(trade_dates) - len(set(trade_dates))
    if duplicate_dates:
        problems.append(f"response contains {duplicate_dates} duplicate trade dates")

    if trade_dates != sorted(trade_dates):
        problems.append("response trade dates are not in ascending order")

    return {
        "status": "ok" if not problems else "partial",
        "problems": problems,
        "rows": len(parsed),
        "null_ohlc_rows": null_ohlc_rows,
        # Reported for monitoring only. Unlike Yahoo, SETSMART does not emit rows for
        # non-trading days, so a zero here is a genuine no-trade session.
        "zero_volume_rows": zero_volume_rows,
        "duplicate_trade_dates": duplicate_dates,
        "actual_start_date": min(trade_dates).isoformat() if trade_dates else None,
        "actual_end_date": max(trade_dates).isoformat() if trade_dates else None,
        "security_types": sorted(value for value in security_types if value is not None),
    }


def run_ingestion(
    config: dict[str, Any],
    *,
    output_root: Path,
    run_id: str,
    api_key: str,
    timeout: int,
    attempts: int,
    backoff_seconds: float,
    fetcher: Fetcher = fetch_with_retry,
    retrieved_at: datetime | None = None,
) -> tuple[Path, dict[str, Any]]:
    """Run one immutable extraction and return its run manifest."""
    source = config["source"]
    interval = source["interval"]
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
    chunks = chunk_date_range(
        config["start_date"], config["end_date"], source["max_years_per_request"]
    )
    symbol_manifests = []
    retrieval_events = []

    for item in config["symbols"]:
        symbol = item["symbol"]
        symbol_dir = symbol_dirs[symbol]
        requests: list[dict[str, Any]] = []

        for adjusted_price_flag in source["adjusted_price_flags"]:
            for chunk_start, chunk_end in chunks:
                url, parameters = setsmart_eod_url(
                    source["endpoint"],
                    item["source_symbol"],
                    chunk_start,
                    chunk_end,
                    adjusted_price_flag,
                )
                raw_name = (
                    f"eod_{adjusted_price_flag}"
                    f"_{chunk_start.isoformat()}_{chunk_end.isoformat()}.json"
                )
                raw_path = symbol_dir / raw_name
                started_at = datetime.now(UTC).isoformat()
                entry: dict[str, Any] = {
                    "status": "error",
                    "adjusted_price_flag": adjusted_price_flag,
                    "is_canonical_price_basis": (
                        adjusted_price_flag == source["canonical_adjusted_price_flag"]
                    ),
                    "requested_coverage": {
                        "start_date": chunk_start.isoformat(),
                        "end_date": chunk_end.isoformat(),
                    },
                    "request": {
                        "url": url,
                        "parameters": parameters,
                        "timeout_seconds": timeout,
                        "max_attempts": attempts,
                        "api_key_header": "api-key",
                        "api_key_env": source["api_key_env"],
                    },
                }
                try:
                    payload, attempt_count = fetcher(
                        url, api_key, timeout, attempts, backoff_seconds
                    )
                    write_new(raw_path, payload)
                    inspection = inspect_setsmart_response(
                        payload,
                        expected_symbol=item["source_symbol"],
                        expected_flag=adjusted_price_flag,
                        requested_start=chunk_start,
                        requested_end=chunk_end,
                    )
                    entry.update(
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
                    entry["error"] = f"{type(error).__name__}: {error}"

                requests.append(entry)
                retrieval_events.append(
                    {
                        "event": "request_finished",
                        "started_at": started_at,
                        "finished_at": datetime.now(UTC).isoformat(),
                        "symbol": symbol,
                        "adjusted_price_flag": adjusted_price_flag,
                        "start_date": chunk_start.isoformat(),
                        "end_date": chunk_end.isoformat(),
                        "status": entry["status"],
                    }
                )

        symbol_status = "ok" if all(entry["status"] == "ok" for entry in requests) else "partial"
        manifest: dict[str, Any] = {
            "status": symbol_status,
            "symbol": symbol,
            "source_symbol": item["source_symbol"],
            "source": source["name"],
            "market": item["market"],
            "currency": item["currency"],
            "timezone": item["timezone"],
            "interval": interval,
            "run_id": run_id,
            "retrieved_at": retrieval_time.isoformat(),
            "requested_coverage": {
                "start_date": config["start_date"].isoformat(),
                "end_date": config["end_date"].isoformat(),
            },
            "adjustment_policy": {
                "canonical_adjusted_price_flag": source["canonical_adjusted_price_flag"],
                "adjusted_price_flags_retained": source["adjusted_price_flags"],
                "raw_payload_unmodified": True,
            },
            "volume_semantics": source.get("volume_semantics"),
            "storage_policy": source.get("storage_policy"),
            "redistribution": source.get("redistribution"),
            "requests": requests,
        }
        manifest_path = symbol_dir / "manifest.json"
        write_new(
            manifest_path,
            json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8") + b"\n",
        )
        symbol_manifests.append(manifest)

    run_status = "ok" if all(item["status"] == "ok" for item in symbol_manifests) else "partial"
    run_manifest = {
        "status": run_status,
        "phase": "SETSMART raw ingestion",
        "contract_version": config["contract_version"],
        "run_id": run_id,
        "retrieved_at": retrieval_time.isoformat(),
        "source": source["name"],
        "interval": interval,
        "requested_coverage": {
            "start_date": config["start_date"].isoformat(),
            "end_date": config["end_date"].isoformat(),
        },
        "request_chunks": [
            {"start_date": start.isoformat(), "end_date": end.isoformat()}
            for start, end in chunks
        ],
        "config_files": config["config_files"],
        "symbols": symbol_manifests,
    }
    log_payload = b"".join(
        json.dumps(event, ensure_ascii=False).encode("utf-8") + b"\n"
        for event in retrieval_events
    )
    write_new(run_dir / "retrieval_log.jsonl", log_payload)
    write_new(
        run_dir / "manifest.json",
        json.dumps(run_manifest, ensure_ascii=False, indent=2).encode("utf-8") + b"\n",
    )
    return run_dir, run_manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=Path("configs/default.yaml"))
    parser.add_argument("--symbols-config", type=Path, default=Path("configs/symbols.yaml"))
    parser.add_argument(
        "--output-root",
        type=Path,
        default=Path("data/raw/setsmart_eod"),
        help="Ignored private raw-data root.",
    )
    parser.add_argument(
        "--start-date",
        help="Override the configured start date. SETSMART Investor keeps 5 years of history.",
    )
    parser.add_argument("--end-date", help="Override the configured end date.")
    parser.add_argument("--run-id", help="Immutable run identifier; defaults to UTC timestamp.")
    parser.add_argument("--timeout", type=int, default=30)
    parser.add_argument("--attempts", type=int, default=3)
    parser.add_argument("--backoff-seconds", type=float, default=1.0)
    args = parser.parse_args()

    try:
        from dotenv import load_dotenv

        load_dotenv()
    except ImportError:
        pass

    now = datetime.now(UTC)
    run_id = args.run_id or now.strftime("%Y%m%dT%H%M%S%fZ")
    config = load_setsmart_config(
        args.config,
        args.symbols_config,
        start_date=parse_date(args.start_date, field="--start-date") if args.start_date else None,
        end_date=parse_date(args.end_date, field="--end-date") if args.end_date else None,
    )
    api_key = resolve_api_key(config["source"]["api_key_env"])
    run_dir, manifest = run_ingestion(
        config,
        output_root=args.output_root,
        run_id=run_id,
        api_key=api_key,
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
