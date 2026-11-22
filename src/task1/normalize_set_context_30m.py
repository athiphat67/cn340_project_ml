"""Normalize SET_DATA_EXPORT 30m index/sector bars for Task 1 context.

The source archive is immutable.  Because it does not document timestamp or
bar-completion semantics, the derived release is deliberately provisional and
records those assumptions in machine-readable audit artifacts.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Sequence
from zipfile import ZipFile

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as parquet

from .data import sha256_file
from .market_context import validate_market_context_frame


TIMEZONE = "Asia/Bangkok"
SOURCE = "set_data_export"
CONTEXT_MEMBERS = {
    "SET": r"^SET_DATA_EXPORT/INDEX/SET_DLY_SET, 30_[^/]+\.csv$",
    "SET50": r"^SET_DATA_EXPORT/INDEX/SET_DLY_SET50, 30_[^/]+\.csv$",
    "BANK": r"^SET_DATA_EXPORT/SECTOR/SET_DLY_BANK, 30_[^/]+\.csv$",
    "ICT": r"^SET_DATA_EXPORT/SECTOR/SET_DLY_ICT, 30_[^/]+\.csv$",
}
EXPECTED_COLUMNS = ("time", "open", "high", "low", "close")
RUN_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")


def _json_default(value: Any) -> Any:
    if isinstance(value, (datetime, pd.Timestamp, Path)):
        return str(value) if isinstance(value, Path) else value.isoformat()
    if isinstance(value, np.generic):
        return value.item()
    raise TypeError(f"Cannot serialize {type(value).__name__}")


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, default=_json_default) + "\n",
        encoding="utf-8",
    )


def _find_members(archive: ZipFile) -> dict[str, str]:
    selected: dict[str, str] = {}
    for symbol, pattern in CONTEXT_MEMBERS.items():
        matches = [name for name in archive.namelist() if re.fullmatch(pattern, name)]
        if len(matches) != 1:
            raise ValueError(
                f"Expected exactly one direct 30m context CSV for {symbol}, "
                f"found {matches}"
            )
        selected[symbol] = matches[0]
    return selected


def _read_member(
    archive: ZipFile,
    member: str,
    context_symbol: str,
    retrieved_at: pd.Timestamp,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    raw = archive.read(member)
    member_sha256 = hashlib.sha256(raw).hexdigest()
    reader = csv.DictReader(raw.decode("utf-8-sig").splitlines())
    if tuple(reader.fieldnames or ()) != EXPECTED_COLUMNS:
        raise ValueError(f"Unexpected columns for {member}: {reader.fieldnames}")

    records: list[dict[str, Any]] = []
    for row_number, row in enumerate(reader, start=2):
        timestamp = pd.Timestamp(row["time"])
        if timestamp.tzinfo is None or timestamp.utcoffset() is None:
            raise ValueError(f"Source time must be timezone-aware at row {row_number}")
        timestamp = timestamp.tz_convert(TIMEZONE)
        prices = {
            column: float(row[column]) for column in ("open", "high", "low", "close")
        }
        if not all(np.isfinite(value) and value > 0 for value in prices.values()):
            raise ValueError(f"Invalid price at {member} row {row_number}")
        if not (
            prices["low"] <= prices["open"] <= prices["high"]
            and prices["low"] <= prices["close"] <= prices["high"]
        ):
            raise ValueError(f"Invalid OHLC relation at {member} row {row_number}")
        records.append(
            {
                "timestamp": timestamp,
                "bar_end": timestamp + pd.Timedelta(minutes=30),
                "trade_date": timestamp.tz_localize(None).normalize(),
                "context_symbol": context_symbol,
                "source": SOURCE,
                "source_symbol": f"SET_DLY_{context_symbol}",
                "market": "SET",
                "currency": "THB",
                "interval": "30m",
                **prices,
                "is_complete": True,
                "retrieved_at": retrieved_at,
                "raw_record_id": (
                    f"set-export:{member}:{row_number}:{member_sha256[:16]}"
                ),
                "source_member": member,
                "source_row_number": row_number,
                "source_member_sha256": member_sha256,
            }
        )
    frame = pd.DataFrame(records)
    if frame.empty:
        raise ValueError(f"Source member is empty: {member}")
    return frame, {
        "context_symbol": context_symbol,
        "member": member,
        "member_sha256": member_sha256,
        "rows": len(frame),
        "start_date": frame["trade_date"].min().date().isoformat(),
        "end_date": frame["trade_date"].max().date().isoformat(),
        "trading_days": int(frame["trade_date"].nunique()),
    }


def _cutoff_audit(frame: pd.DataFrame) -> pd.DataFrame:
    records: list[dict[str, Any]] = []
    for (symbol, trade_date), group in frame.groupby(
        ["context_symbol", "trade_date"], sort=True
    ):
        usable = group[group["bar_end"].dt.time <= pd.Timestamp("15:45").time()]
        records.append(
            {
                "context_symbol": symbol,
                "trade_date": trade_date,
                "source_rows": len(group),
                "usable_rows": len(usable),
                "excluded_after_cutoff": len(group) - len(usable),
                "last_usable_bar_end": pd.NaT if usable.empty else usable["bar_end"].max(),
                "has_usable_bar_before_cutoff": not usable.empty,
            }
        )
    return pd.DataFrame(records)


def normalize_set_context(
    input_zip: Path,
    output_dir: Path,
    *,
    run_id: str = "set-export-context-30m-provisional-v1",
) -> Path:
    """Write one validated provisional context Parquet plus audit artifacts."""

    if not RUN_ID_PATTERN.fullmatch(run_id):
        raise ValueError("run_id contains unsupported characters")
    input_zip, output_dir = input_zip.resolve(), output_dir.resolve()
    if not input_zip.is_file():
        raise FileNotFoundError(input_zip)
    if output_dir.exists() and any(output_dir.iterdir()):
        raise FileExistsError(f"Output directory is not empty: {output_dir}")
    output_dir.mkdir(parents=True, exist_ok=True)

    archive_sha256 = sha256_file(input_zip)
    archive_mtime = datetime.fromtimestamp(input_zip.stat().st_mtime, tz=timezone.utc)
    retrieved_at = pd.Timestamp(archive_mtime)
    with ZipFile(input_zip) as archive:
        selected = _find_members(archive)
        loaded = [
            _read_member(archive, selected[symbol], symbol, retrieved_at)
            for symbol in CONTEXT_MEMBERS
        ]
    frame = pd.concat([item[0] for item in loaded], ignore_index=True)
    frame = validate_market_context_frame(frame, timezone=TIMEZONE)
    audit = _cutoff_audit(frame)
    if not audit["has_usable_bar_before_cutoff"].all():
        raise ValueError("A context/date has no usable bar before cutoff")

    output_parquet = output_dir / "market_context_30m_set_export.parquet"
    parquet.write_table(pa.Table.from_pandas(frame, preserve_index=False), output_parquet)
    audit.to_csv(output_dir / "cutoff_audit.csv", index=False)
    summaries = [item[1] for item in loaded]
    _write_json(
        output_dir / "quality.json",
        {
            "status": "PASS_WITH_WARNINGS",
            "release_status": "PROVISIONAL_ONLY",
            "checks": {
                "required_context_symbols": sorted(frame["context_symbol"].unique()),
                "duplicate_keys": int(
                    frame.duplicated(["context_symbol", "interval", "timestamp"]).sum()
                ),
                "cutoff_has_usable_bar": bool(
                    audit["has_usable_bar_before_cutoff"].all()
                ),
            },
            "warnings": [
                "Timestamp is treated as bar start by assumption.",
                "Historical rows are marked complete by assumption.",
                "retrieved_at is the archive filesystem timestamp, not proof of availability.",
                "Context coverage begins later than the stock export and may remove model rows.",
            ],
            "member_summaries": summaries,
        },
    )
    _write_json(
        output_dir / "coverage.json",
        {
            symbol: {
                "rows": int(len(group)),
                "trading_days": int(group["trade_date"].nunique()),
                "start_date": group["trade_date"].min().date().isoformat(),
                "end_date": group["trade_date"].max().date().isoformat(),
            }
            for symbol, group in frame.groupby("context_symbol", sort=True)
        },
    )
    _write_json(
        output_dir / "manifest.json",
        {
            "schema_version": "1.0",
            "run_id": run_id,
            "status": "PROVISIONAL_ONLY",
            "task": "task1_market_context_normalization",
            "input": {
                "archive_path": str(input_zip),
                "archive_sha256": archive_sha256,
                "selected_members": selected,
            },
            "output": {
                "parquet": output_parquet.name,
                "rows": len(frame),
                "context_symbols": sorted(frame["context_symbol"].unique()),
                "interval": "30m",
                "timezone": TIMEZONE,
                "timestamp_semantics": "start_assumed",
            },
            "protocol": {
                "prediction_cutoff": "15:45:00 Asia/Bangkok",
                "bar_end_rule": "timestamp + 30 minutes",
                "test_evaluated": False,
            },
        },
    )
    checksums = {
        "input_archive_sha256": archive_sha256,
        "outputs": {
            path.name: sha256_file(path)
            for path in sorted(output_dir.iterdir())
            if path.name != "checksums.json"
        },
    }
    _write_json(output_dir / "checksums.json", checksums)
    (output_dir / "README.md").write_text(
        "# SET market context 30m — provisional Task 1 release\n\n"
        "Contains SET, SET50, BANK, and ICT direct 30-minute bars. The release "
        "is provisional because timestamp and completion semantics are inferred. "
        "No Test/Holdout data was evaluated.\n",
        encoding="utf-8",
    )
    return output_dir


def build_argument_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-zip", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--run-id", default="set-export-context-30m-provisional-v1")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_argument_parser().parse_args(argv)
    output = normalize_set_context(args.input_zip, args.output_dir, run_id=args.run_id)
    print(f"[Task 1 context] Provisional artifacts written to: {output}")
    print("[Task 1 context] Test/Holdout was not evaluated.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
