"""Normalize an iTick 30-minute raw run into one auditable master dataset."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pyarrow as pa
import pyarrow.parquet as parquet

from .data_paths import PROCESSED_ITICK


BANGKOK = ZoneInfo("Asia/Bangkok")
INTERVAL = timedelta(minutes=30)
PRE_OPEN_AM, MORNING, LUNCH = time(9, 30), time(10), time(12, 30)
PRE_OPEN_PM, AFTERNOON, PRE_CLOSE, MARKET_CLOSE = time(13, 30), time(14), time(16, 30), time(17)
REQUIRED_SOURCE_FIELDS = ("t", "o", "h", "l", "c", "v", "tu")
CLEAN_START_DATE = date(2025, 4, 28)


def sha256_bytes(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def write_new(path: Path, payload: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as output:
        output.write(payload)


def session_for(timestamp: datetime) -> tuple[str, bool]:
    """Classify a local bar label without silently deleting exceptions."""
    local_time = timestamp.timetz().replace(tzinfo=None)
    if local_time < PRE_OPEN_AM:
        return "outside_session", False
    if local_time < MORNING:
        return "pre_open_am", False
    if local_time < LUNCH:
        return "morning", True
    if local_time < PRE_OPEN_PM:
        return "intermission", False
    if local_time < AFTERNOON:
        return "pre_open_pm", False
    if local_time < PRE_CLOSE:
        return "afternoon", True
    if local_time < MARKET_CLOSE:
        return "pre_close", False
    return "off_hour", False


def is_set_trading_window(timestamp: datetime) -> bool:
    """Return whether a bar label is within the usable SET 30-minute window.

    iTick labels the opening and closing bars at 09:30 and 16:30.  Those bars
    are valid data and must remain in the canonical dataset even though they
    are not part of the continuous AM/PM sessions.
    """
    local_time = timestamp.timetz().replace(tzinfo=None)
    return PRE_OPEN_AM <= local_time <= PRE_CLOSE


def source_row_error(row: dict[str, Any]) -> str | None:
    missing = [field for field in REQUIRED_SOURCE_FIELDS if row.get(field) is None]
    if missing:
        return f"MISSING_{'_'.join(missing)}"
    try:
        open_, high, low, close, volume, turnover = (
            Decimal(str(row[field])) for field in ("o", "h", "l", "c", "v", "tu")
        )
    except (InvalidOperation, ValueError):
        return "NON_NUMERIC_OHLCV"
    if min(open_, high, low, close) <= 0:
        return "NON_POSITIVE_PRICE"
    if high < max(open_, close, low) or low > min(open_, close, high):
        return "OHLC_RANGE"
    if volume < 0:
        return "NEGATIVE_VOLUME"
    if turnover < 0:
        return "NEGATIVE_TURNOVER"
    return None


def schema() -> pa.Schema:
    price, amount = pa.decimal128(38, 15), pa.decimal128(38, 6)
    return pa.schema([
        pa.field("timestamp", pa.timestamp("us", tz="Asia/Bangkok"), nullable=False),
        pa.field("bar_end", pa.timestamp("us", tz="Asia/Bangkok"), nullable=False),
        pa.field("trade_date", pa.date32(), nullable=False),
        pa.field("symbol", pa.string(), nullable=False), pa.field("source", pa.string(), nullable=False),
        pa.field("source_symbol", pa.string(), nullable=False), pa.field("market", pa.string(), nullable=False),
        pa.field("currency", pa.string(), nullable=False), pa.field("interval", pa.string(), nullable=False),
        pa.field("open", price, nullable=False), pa.field("high", price, nullable=False),
        pa.field("low", price, nullable=False), pa.field("close", price, nullable=False),
        pa.field("volume", amount, nullable=False), pa.field("turnover_value", amount, nullable=False),
        pa.field("session", pa.string(), nullable=False), pa.field("is_set_trading_window", pa.bool_(), nullable=False),
        pa.field("is_complete", pa.bool_(), nullable=False), pa.field("source_timezone", pa.string(), nullable=False),
        pa.field("retrieved_at", pa.timestamp("us", tz="UTC"), nullable=False),
        pa.field("raw_record_id", pa.string(), nullable=False), pa.field("raw_file", pa.string(), nullable=False),
        pa.field("raw_sha256", pa.string(), nullable=False),
    ])


def row_from_source(row: dict[str, Any], *, symbol: str, raw_file: str, raw_sha256: str, retrieved_at: datetime) -> dict[str, Any]:
    timestamp = datetime.fromtimestamp(int(row["t"]) / 1000, UTC).astimezone(BANGKOK)
    session, _ = session_for(timestamp)
    return {
        "timestamp": timestamp, "bar_end": timestamp + INTERVAL, "trade_date": timestamp.date(),
        "symbol": symbol, "source": "itick", "source_symbol": symbol, "market": "SET", "currency": "THB", "interval": "30m",
        "open": Decimal(str(row["o"])), "high": Decimal(str(row["h"])), "low": Decimal(str(row["l"])), "close": Decimal(str(row["c"])),
        "volume": Decimal(str(row["v"])), "turnover_value": Decimal(str(row.get("tu", 0))),
        "session": session, "is_set_trading_window": is_set_trading_window(timestamp),
        "is_complete": timestamp + INTERVAL <= retrieved_at.astimezone(BANGKOK), "source_timezone": "UTC", "retrieved_at": retrieved_at,
        "raw_record_id": f"itick:{symbol}:30m:{row['t']}:{raw_sha256}", "raw_file": raw_file, "raw_sha256": raw_sha256,
    }


def write_dataset(path: Path, rows: list[dict[str, Any]]) -> None:
    table = pa.Table.from_pylist(rows, schema=schema())
    parquet.write_table(table, path.with_suffix(".parquet"), compression="zstd")
    with path.with_suffix(".csv").open("x", newline="", encoding="utf-8") as output:
        writer = csv.DictWriter(output, fieldnames=table.column_names)
        writer.writeheader()
        for row in rows:
            writer.writerow({key: value.isoformat() if hasattr(value, "isoformat") else str(value) for key, value in row.items()})


def normalize_run(raw_run: Path, output_root: Path) -> tuple[Path, dict[str, Any]]:
    manifest = json.loads((raw_run / "manifest.json").read_text(encoding="utf-8"))
    if manifest.get("status") != "ok" or manifest.get("interval") != "30m":
        raise ValueError("Raw iTick run must be a complete 30m download")
    retrieved_at = datetime.fromisoformat(manifest["retrieved_at"]).astimezone(UTC)
    start_ms = int((retrieved_at - timedelta(days=int(manifest["lookback_days"]))).timestamp() * 1000)
    end_ms = int(retrieved_at.timestamp() * 1000)
    output_dir = output_root
    output_dir.mkdir(parents=True, exist_ok=False)
    report: dict[str, Any] = {
        "status": "PASS_WITH_WARNINGS", "source": "itick", "source_gate": "prototype_only_30m_deferred",
        "raw_run": str(raw_run), "retrieved_at": retrieved_at.isoformat(), "source_timezone": "UTC", "canonical_timezone": "Asia/Bangkok",
        "requested_start": datetime.fromtimestamp(start_ms / 1000, UTC).isoformat(), "requested_end": retrieved_at.isoformat(),
        "session_reference": "SET Trading Hours",
        "clean_start_date": CLEAN_START_DATE.isoformat(), "symbols": {},
    }
    quarantine: list[dict[str, Any]] = []
    for symbol in manifest["symbols"]:
        rows: list[dict[str, Any]] = []
        seen: set[int] = set()
        counts = {"input_rows": 0, "filtered_out_of_range": 0, "duplicates_removed": 0, "quarantined_rows": 0}
        for raw_path in sorted((raw_run / symbol).glob("page_*.json")):
            payload = raw_path.read_bytes()
            digest = sha256_bytes(payload)
            for source_row in json.loads(payload.decode("utf-8")).get("data") or []:
                counts["input_rows"] += 1
                try:
                    timestamp_ms = int(source_row.get("t"))
                except (TypeError, ValueError):
                    counts["quarantined_rows"] += 1
                    quarantine.append({"symbol": symbol, "timestamp_ms": None, "reason": "INVALID_T", "raw_file": str(raw_path), "raw_sha256": digest})
                    continue
                if not start_ms <= timestamp_ms <= end_ms:
                    counts["filtered_out_of_range"] += 1
                    continue
                if timestamp_ms in seen:
                    counts["duplicates_removed"] += 1
                    continue
                seen.add(timestamp_ms)
                error = source_row_error(source_row)
                if error:
                    counts["quarantined_rows"] += 1
                    quarantine.append({"symbol": symbol, "timestamp_ms": timestamp_ms, "reason": error, "raw_file": str(raw_path), "raw_sha256": digest})
                    continue
                normalized = row_from_source(
                    source_row, symbol=symbol, raw_file=str(raw_path), raw_sha256=digest, retrieved_at=retrieved_at)
                if normalized["trade_date"] < CLEAN_START_DATE:
                    counts["quarantined_rows"] += 1
                    quarantine.append({"symbol": symbol, "timestamp_ms": timestamp_ms,
                                       "reason": "PRE_2025_04_28_VOLUME_ANOMALY", "raw_file": str(raw_path),
                                       "raw_sha256": digest})
                    continue
                if not normalized["is_set_trading_window"]:
                    counts["quarantined_rows"] += 1
                    quarantine.append({"symbol": symbol, "timestamp_ms": timestamp_ms,
                                       "reason": "OUTSIDE_SET_0930_1630", "raw_file": str(raw_path),
                                       "raw_sha256": digest})
                    continue
                rows.append(normalized)
        rows.sort(key=lambda row: row["timestamp"])
        if not rows:
            raise ValueError(f"No clean rows found for {symbol}")
        write_dataset(output_dir / symbol, rows)
        session_counts: dict[str, int] = {}
        for row in rows:
            session_counts[row["session"]] = session_counts.get(row["session"], 0) + 1
        report["symbols"][symbol] = {**counts, "clean_rows": len(rows),
            "first_timestamp": rows[0]["timestamp"].isoformat(), "last_timestamp": rows[-1]["timestamp"].isoformat(),
            "session_counts": session_counts, "incomplete_rows": sum(not row["is_complete"] for row in rows)}
    write_new(output_dir / "metadata.json", (json.dumps(report, indent=2) + "\n").encode())
    write_new(output_dir / "quarantine.jsonl", b"".join(json.dumps(row).encode() + b"\n" for row in quarantine))
    return output_dir, report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw-run", type=Path, required=True)
    parser.add_argument("--output-root", type=Path, default=PROCESSED_ITICK)
    args = parser.parse_args()
    output_dir, report = normalize_run(args.raw_run, args.output_root)
    print(output_dir)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
