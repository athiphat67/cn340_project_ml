"""Normalize an iTick 30-minute raw run into an auditable Parquet prototype."""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pyarrow as pa
import pyarrow.parquet as parquet


BANGKOK = ZoneInfo("Asia/Bangkok")
INTERVAL = timedelta(minutes=30)
SYMBOLS = ("ADVANC", "KBANK")


def sha256_bytes(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def write_new(path: Path, payload: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as output:
        output.write(payload)


def session_for(timestamp: datetime) -> tuple[str, bool]:
    """Classify a bar by SET local label time without deleting exceptions."""
    local_time = timestamp.timetz().replace(tzinfo=None)
    if local_time < datetime.strptime("09:30", "%H:%M").time():
        return "outside_session", False
    if local_time < datetime.strptime("10:00", "%H:%M").time():
        return "pre_open_am", False
    if local_time < datetime.strptime("12:30", "%H:%M").time():
        return "morning", True
    if local_time < datetime.strptime("13:30", "%H:%M").time():
        return "intermission", False
    if local_time < datetime.strptime("14:00", "%H:%M").time():
        return "pre_open_pm", False
    if local_time < datetime.strptime("16:30", "%H:%M").time():
        return "afternoon", True
    if local_time < datetime.strptime("17:00", "%H:%M").time():
        return "pre_close", False
    return "off_hour", False


def schema() -> pa.Schema:
    price = pa.decimal128(38, 15)
    volume = pa.decimal128(38, 6)
    return pa.schema([
        pa.field("timestamp", pa.timestamp("us", tz="Asia/Bangkok"), nullable=False),
        pa.field("bar_end", pa.timestamp("us", tz="Asia/Bangkok"), nullable=False),
        pa.field("trade_date", pa.date32(), nullable=False),
        pa.field("symbol", pa.string(), nullable=False),
        pa.field("source", pa.string(), nullable=False),
        pa.field("source_symbol", pa.string(), nullable=False),
        pa.field("market", pa.string(), nullable=False),
        pa.field("currency", pa.string(), nullable=False),
        pa.field("interval", pa.string(), nullable=False),
        pa.field("open", price, nullable=False),
        pa.field("high", price, nullable=False),
        pa.field("low", price, nullable=False),
        pa.field("close", price, nullable=False),
        pa.field("volume", volume, nullable=False),
        pa.field("turnover_value", volume, nullable=False),
        pa.field("session", pa.string(), nullable=False),
        pa.field("is_regular_session", pa.bool_(), nullable=False),
        pa.field("is_complete", pa.bool_(), nullable=False),
        pa.field("source_timezone", pa.string(), nullable=False),
        pa.field("retrieved_at", pa.timestamp("us", tz="UTC"), nullable=False),
        pa.field("raw_record_id", pa.string(), nullable=False),
        pa.field("raw_file", pa.string(), nullable=False),
        pa.field("raw_sha256", pa.string(), nullable=False),
    ])


def row_from_source(
    source_row: dict[str, Any], *, symbol: str, raw_file: str, raw_sha256: str,
    retrieved_at: datetime,
) -> dict[str, Any]:
    timestamp = datetime.fromtimestamp(int(source_row["t"]) / 1000, UTC).astimezone(BANGKOK)
    session, regular = session_for(timestamp)
    return {
        "timestamp": timestamp,
        "bar_end": timestamp + INTERVAL,
        "trade_date": timestamp.date(),
        "symbol": symbol,
        "source": "itick",
        "source_symbol": symbol,
        "market": "SET",
        "currency": "THB",
        "interval": "30m",
        "open": Decimal(str(source_row["o"])),
        "high": Decimal(str(source_row["h"])),
        "low": Decimal(str(source_row["l"])),
        "close": Decimal(str(source_row["c"])),
        "volume": Decimal(str(source_row["v"])),
        "turnover_value": Decimal(str(source_row.get("tu", 0))),
        "session": session,
        "is_regular_session": regular,
        "is_complete": timestamp + INTERVAL <= retrieved_at.astimezone(BANGKOK),
        "source_timezone": "UTC",
        "retrieved_at": retrieved_at,
        "raw_record_id": f"itick:{symbol}:30m:{source_row['t']}:{raw_sha256}",
        "raw_file": raw_file,
        "raw_sha256": raw_sha256,
    }


def normalize_run(raw_run: Path, output_root: Path) -> tuple[Path, dict[str, Any]]:
    manifest = json.loads((raw_run / "manifest.json").read_text(encoding="utf-8"))
    if manifest.get("status") != "ok":
        raise ValueError("Raw iTick run is not complete")
    retrieved_at = datetime.fromisoformat(manifest["retrieved_at"]).astimezone(UTC)
    requested_start = retrieved_at - timedelta(days=int(manifest["lookback_days"]))
    requested_end = retrieved_at
    output_dir = output_root / "itick" / "30m" / (retrieved_at.strftime("%Y%m%dT%H%M%SZ") + "-filtered")
    output_dir.mkdir(parents=True, exist_ok=False)
    report: dict[str, Any] = {
        "status": "PASS_WITH_WARNINGS",
        "source": "itick",
        "source_gate": "prototype_only_30m_deferred",
        "raw_run": str(raw_run),
        "retrieved_at": retrieved_at.isoformat(),
        "source_timezone": "UTC",
        "canonical_timezone": "Asia/Bangkok",
        "requested_start": requested_start.isoformat(),
        "requested_end": requested_end.isoformat(),
        "actual_range_is_filtered_to_request": True,
        "session_reference": "SET Trading Hours",
        "symbols": {},
    }
    write_new(output_dir / "metadata.json", (json.dumps(report, indent=2) + "\n").encode())

    for symbol in SYMBOLS:
        rows: list[dict[str, Any]] = []
        seen: set[int] = set()
        input_count = 0
        filtered_count = 0
        for raw_path in sorted((raw_run / symbol).glob("page_*.json")):
            payload = raw_path.read_bytes()
            digest = sha256_bytes(payload)
            parsed = json.loads(payload.decode("utf-8"))
            for source_row in parsed.get("data") or []:
                input_count += 1
                timestamp_ms = int(source_row["t"])
                if not (int(requested_start.timestamp() * 1000) <= timestamp_ms <= int(requested_end.timestamp() * 1000)):
                    filtered_count += 1
                    continue
                if timestamp_ms in seen:
                    continue
                seen.add(timestamp_ms)
                rows.append(row_from_source(source_row, symbol=symbol,
                    raw_file=str(raw_path), raw_sha256=digest, retrieved_at=retrieved_at))
        rows.sort(key=lambda row: row["timestamp"])
        if not rows:
            raise ValueError(f"No rows found for {symbol}")
        path = output_dir / f"{symbol}.parquet"
        table = pa.Table.from_pylist(rows, schema=schema())
        parquet.write_table(table, path, compression="zstd")
        sessions: dict[str, int] = {}
        for row in rows:
            sessions[row["session"]] = sessions.get(row["session"], 0) + 1
        report["symbols"][symbol] = {
            "input_rows": input_count, "output_rows": len(rows),
            "filtered_out_of_range": filtered_count,
            "duplicates_removed": input_count - filtered_count - len(rows),
            "first_timestamp": rows[0]["timestamp"].isoformat(),
            "last_timestamp": rows[-1]["timestamp"].isoformat(),
            "session_counts": sessions,
            "regular_session_rows": sum(row["is_regular_session"] for row in rows),
            "incomplete_rows": sum(not row["is_complete"] for row in rows),
        }
    (output_dir / "metadata.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return output_dir, report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw-run", type=Path, required=True)
    parser.add_argument("--output-root", type=Path, default=Path("data/processed"))
    args = parser.parse_args()
    output_dir, report = normalize_run(args.raw_run, args.output_root)
    print(output_dir)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
