"""Local-only logs, response captures, and last-good fallback snapshots."""

from __future__ import annotations

import csv
from datetime import date, datetime
import hashlib
import json
from pathlib import Path
import tempfile
from typing import Any
from zoneinfo import ZoneInfo


THAI_TIMEZONE = ZoneInfo("Asia/Bangkok")


LOG_FIELDS = (
    "request_time",
    "request_time_th",
    "received_time",
    "received_time_th",
    "source",
    "transport",
    "symbol",
    "available_fields",
    "latest_data_time",
    "latest_complete_bar_end",
    "candle_count",
    "candle_ready",
    "latency_ms",
    "data_delay_seconds",
    "row_count",
    "unique_observation_count",
    "poll_duplicate_count",
    "missing_count",
    "duplicate_count",
    "invalid_ohlcv_count",
    "out_of_session_count",
    "future_timestamp_count",
    "status",
    "retry_count",
    "fallback_used",
    "fallback_data_time",
    "response_hash",
    "revision_detected",
    "error_message",
)

OBSERVATION_FIELDS = (
    "request_time",
    "request_time_th",
    "received_time",
    "received_time_th",
    "source_data_time",
    "observation_time",
    "symbol",
    "source_symbol",
    "market",
    "currency",
    "price",
    "source_volume",
    "volume_delta",
    "latency_ms",
    "data_delay_seconds",
    "response_hash",
)

CANDLE_FIELDS = (
    "timestamp",
    "bar_end",
    "trade_date",
    "symbol",
    "source",
    "source_symbol",
    "market",
    "currency",
    "interval",
    "open",
    "high",
    "low",
    "close",
    "volume",
    "tick_volume",
    "spread",
    "session",
    "is_set_trading_window",
    "is_complete",
    "timezone_verified",
    "session_verified",
    "source_timezone",
    "retrieved_at",
    "raw_record_id",
    "raw_file",
    "raw_sha256",
)


def _json_default(value: Any) -> str:
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    raise TypeError(f"Object of type {type(value).__name__} is not JSON serializable")


def thai_iso(moment: datetime) -> str:
    """Serialize an aware datetime in Thailand time with an explicit +07:00 offset."""
    return moment.astimezone(THAI_TIMEZONE).isoformat()


def response_hash(payload: dict[str, Any]) -> str:
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def migrate_log_schema(path: Path) -> None:
    """Add newly introduced log columns without discarding existing observations."""
    if not path.exists():
        return
    with path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        if tuple(reader.fieldnames or ()) == LOG_FIELDS:
            return
        rows = list(reader)
    with tempfile.NamedTemporaryFile("w", newline="", encoding="utf-8", dir=path.parent, delete=False) as handle:
        writer = csv.DictWriter(handle, fieldnames=LOG_FIELDS, extrasaction="ignore")
        writer.writeheader()
        writer.writerows({field: row.get(field, "") for field in LOG_FIELDS} for row in rows)
        temporary = Path(handle.name)
    temporary.replace(path)


def append_log(path: Path, record: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    migrate_log_schema(path)
    needs_header = not path.exists()
    with path.open("a", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=LOG_FIELDS, extrasaction="ignore")
        if needs_header:
            writer.writeheader()
        writer.writerow({field: record.get(field, "") for field in LOG_FIELDS})


def append_csv_row(path: Path, fields: tuple[str, ...], row: dict[str, Any]) -> None:
    """Append one non-secret structured observation row."""
    path.parent.mkdir(parents=True, exist_ok=True)
    needs_header = not path.exists()
    with path.open("a", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        if needs_header:
            writer.writeheader()
        writer.writerow({field: row.get(field, "") for field in fields})


def write_csv_rows(path: Path, fields: tuple[str, ...], rows: list[dict[str, Any]]) -> None:
    """Atomically replace a derived CSV with its current de-duplicated rows."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", newline="", encoding="utf-8", dir=path.parent, delete=False) as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows({field: row.get(field, "") for field in fields} for row in rows)
        temporary = Path(handle.name)
    temporary.replace(path)


def capture_payload(directory: Path, name: str, payload: dict[str, Any]) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{name}.json"
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path


def _cache_name(symbol: str) -> str:
    return symbol.replace(":", "_").replace("/", "_")


def save_last_good(directory: Path, symbol: str, snapshot: dict[str, Any]) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / f"last_good_{_cache_name(symbol)}.json"
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=directory, delete=False) as handle:
        json.dump(snapshot, handle, ensure_ascii=False, indent=2, default=_json_default)
        handle.write("\n")
        temporary = Path(handle.name)
    temporary.replace(target)
    return target


def load_last_good(directory: Path, symbol: str) -> dict[str, Any] | None:
    path = directory / f"last_good_{_cache_name(symbol)}.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None
