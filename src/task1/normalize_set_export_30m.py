"""Normalize SET_DATA_EXPORT stock 30m CSV files for provisional Task 1 use.

The source ZIP is treated as immutable input.  This module selects the direct
30-minute KBANK and ADVANC files, adds the Task 1 canonical/provenance fields,
validates the result, and writes auditable derived artifacts.

The export does not declare bar semantics or retrieval metadata.  Therefore
the output is explicitly provisional and records those assumptions instead of
presenting the file as an approved official intraday release.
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
from .intraday import validate_intraday_frame


TIMEZONE = "Asia/Bangkok"
INTERVAL = "30m"
BAR_MINUTES = 30
SYMBOLS = ("ADVANC", "KBANK")
SOURCE = "set_data_export"
EXPECTED_COLUMNS = ("time", "open", "high", "low", "close", "Volume")
RUN_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")


def _json_default(value: Any) -> Any:
    if isinstance(value, (pd.Timestamp, datetime)):
        return value.isoformat()
    if isinstance(value, (Path,)):
        return str(value)
    if isinstance(value, np.generic):
        return value.item()
    if isinstance(value, (set, frozenset, tuple)):
        return list(value)
    raise TypeError(f"Cannot serialize {type(value).__name__}")


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, default=_json_default)
        + "\n",
        encoding="utf-8",
    )


def _sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _member_paths(archive: ZipFile) -> dict[str, str]:
    """Find exactly one direct stock 30m member for each Task 1 symbol."""

    members = archive.namelist()
    selected: dict[str, str] = {}
    for symbol in SYMBOLS:
        pattern = re.compile(
            rf"^SET_DATA_EXPORT/STOCK/[^/]+/SET_DLY_{symbol}, 30_[^/]+\.csv$"
        )
        matches = [member for member in members if pattern.fullmatch(member)]
        if len(matches) != 1:
            raise ValueError(
                f"Expected exactly one 30m stock CSV for {symbol}, found {matches}"
            )
        selected[symbol] = matches[0]
    return selected


def _parse_timestamp(value: str, *, row_number: int) -> pd.Timestamp:
    try:
        timestamp = pd.Timestamp(value)
    except (TypeError, ValueError) as error:
        raise ValueError(f"Invalid time at source row {row_number}: {value!r}") from error
    if timestamp.tzinfo is None or timestamp.utcoffset() is None:
        raise ValueError(f"Source time must be timezone-aware at row {row_number}")
    return timestamp.tz_convert(TIMEZONE)


def _read_member(
    archive: ZipFile,
    *,
    member: str,
    symbol: str,
    retrieved_at: pd.Timestamp,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    raw_bytes = archive.read(member)
    member_sha256 = _sha256_bytes(raw_bytes)
    text = raw_bytes.decode("utf-8-sig")
    reader = csv.DictReader(text.splitlines())
    if tuple(reader.fieldnames or ()) != EXPECTED_COLUMNS:
        raise ValueError(
            f"Unexpected columns for {member}: {reader.fieldnames}; "
            f"expected {EXPECTED_COLUMNS}"
        )

    records: list[dict[str, Any]] = []
    seen_timestamps: set[pd.Timestamp] = set()
    duplicate_count = 0
    timestamp_alignment_failures = 0
    invalid_ohlc = 0
    volume_negative = 0
    volume_zero = 0
    parse_failures = 0
    for row_number, row in enumerate(reader, start=2):
        try:
            timestamp = _parse_timestamp(row["time"], row_number=row_number)
            values = {
                column: float(row[column])
                for column in ("open", "high", "low", "close", "Volume")
            }
        except (TypeError, ValueError, KeyError) as error:
            parse_failures += 1
            raise ValueError(f"Cannot parse {member} row {row_number}") from error

        if timestamp in seen_timestamps:
            duplicate_count += 1
        seen_timestamps.add(timestamp)
        aligned = (
            timestamp.minute in (0, 30)
            and timestamp.second == 0
            and timestamp.microsecond == 0
        )
        timestamp_alignment_failures += int(not aligned)
        open_price, high_price, low_price, close_price = (
            values["open"],
            values["high"],
            values["low"],
            values["close"],
        )
        finite = all(np.isfinite(value) for value in values.values())
        valid_ohlc = (
            finite
            and low_price <= open_price <= high_price
            and low_price <= close_price <= high_price
            and min(open_price, high_price, low_price, close_price) > 0
        )
        invalid_ohlc += int(not valid_ohlc)
        volume_negative += int(values["Volume"] < 0)
        volume_zero += int(values["Volume"] == 0)
        local_trade_date = timestamp.tz_localize(None).normalize()
        canonical_row = {
            "timestamp": timestamp,
            "bar_end": timestamp + pd.Timedelta(minutes=BAR_MINUTES),
            "trade_date": local_trade_date,
            "symbol": symbol,
            "source": SOURCE,
            "source_symbol": f"SET_DLY_{symbol}",
            "market": "SET",
            "currency": "THB",
            "interval": INTERVAL,
            "open": values["open"],
            "high": values["high"],
            "low": values["low"],
            "close": values["close"],
            "volume": values["Volume"],
            # Historical rows are treated as completed bars.  The source does
            # not explicitly declare this field, so the assumption is recorded
            # in the quality and manifest artifacts.
            "is_complete": True,
            "retrieved_at": retrieved_at,
            "raw_record_id": (
                f"set-export:{member}:{row_number}:{member_sha256[:16]}"
            ),
            "source_member": member,
            "source_row_number": row_number,
            "source_member_sha256": member_sha256,
        }
        records.append(canonical_row)

    frame = pd.DataFrame(records)
    if frame.empty:
        raise ValueError(f"Source member is empty: {member}")
    frame = frame.sort_values(["symbol", "interval", "timestamp"], kind="stable")
    summary = {
        "symbol": symbol,
        "member": member,
        "member_sha256": member_sha256,
        "rows": len(frame),
        "start_date": frame["trade_date"].min().date().isoformat(),
        "end_date": frame["trade_date"].max().date().isoformat(),
        "trading_days": int(frame["trade_date"].nunique()),
        "duplicate_timestamps": duplicate_count,
        "timestamp_alignment_failures": timestamp_alignment_failures,
        "invalid_ohlc_rows": invalid_ohlc,
        "volume_negative_rows": volume_negative,
        "volume_zero_rows": volume_zero,
        "parse_failures": parse_failures,
        "source_declares_bar_completion": False,
        "timestamp_semantics_assumption": "start",
    }
    return frame, summary


def _cutoff_audit(frame: pd.DataFrame) -> pd.DataFrame:
    audit_rows: list[dict[str, Any]] = []
    cutoff_time = pd.Timestamp("15:45:00").time()
    for (symbol, trade_date), group in frame.groupby(
        ["symbol", "trade_date"], sort=True
    ):
        usable = group[
            (group["timestamp"] + pd.Timedelta(minutes=BAR_MINUTES)).dt.time
            <= cutoff_time
        ]
        count = len(group)
        usable_count = len(usable)
        audit_rows.append(
            {
                "symbol": symbol,
                "trade_date": trade_date,
                "source_rows": count,
                "usable_rows": usable_count,
                "excluded_after_cutoff": count - usable_count,
                "first_bar_start": group["timestamp"].min(),
                "last_bar_start": group["timestamp"].max(),
                "last_usable_bar_end": (
                    pd.NaT
                    if usable.empty
                    else usable["timestamp"].max() + pd.Timedelta(minutes=BAR_MINUTES)
                ),
                "has_usable_bar_before_cutoff": usable_count > 0,
                "day_coverage_label": (
                    "partial_observed_day"
                    if count < 12
                    else "observed_regular_day"
                ),
            }
        )
    return pd.DataFrame(audit_rows)


def _coverage(audit: pd.DataFrame) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for symbol, group in audit.groupby("symbol", sort=True):
        result[str(symbol)] = {
            "trading_days": int(group["trade_date"].nunique()),
            "start_date": pd.Timestamp(group["trade_date"].min()).date().isoformat(),
            "end_date": pd.Timestamp(group["trade_date"].max()).date().isoformat(),
            "bar_count_distribution": {
                str(int(key)): int(value)
                for key, value in group["source_rows"].value_counts().sort_index().items()
            },
            "cutoff_usable_rows_distribution": {
                str(int(key)): int(value)
                for key, value in group["usable_rows"].value_counts().sort_index().items()
            },
            "days_without_usable_bar": int(
                (~group["has_usable_bar_before_cutoff"]).sum()
            ),
            "partial_observed_days_lt_12_bars": int(
                (group["source_rows"] < 12).sum()
            ),
        }
    return result


def normalize_set_export(
    input_zip: Path,
    output_dir: Path,
    *,
    run_id: str = "set-export-30m-provisional-v1",
) -> Path:
    """Create a validated, auditable canonical 30m derived release."""

    if not RUN_ID_PATTERN.fullmatch(run_id):
        raise ValueError("run_id contains unsupported characters")
    input_zip = input_zip.resolve()
    output_dir = output_dir.resolve()
    if not input_zip.is_file():
        raise FileNotFoundError(input_zip)
    if output_dir.exists() and any(output_dir.iterdir()):
        raise FileExistsError(f"Output directory is not empty: {output_dir}")
    output_dir.mkdir(parents=True, exist_ok=True)

    archive_sha256 = sha256_file(input_zip)
    archive_mtime = datetime.fromtimestamp(input_zip.stat().st_mtime, tz=timezone.utc)
    retrieved_at = pd.Timestamp(archive_mtime).tz_convert("UTC")
    with ZipFile(input_zip) as archive:
        selected_members = _member_paths(archive)
        frames: list[pd.DataFrame] = []
        member_summaries: list[dict[str, Any]] = []
        for symbol in SYMBOLS:
            frame, summary = _read_member(
                archive,
                member=selected_members[symbol],
                symbol=symbol,
                retrieved_at=retrieved_at,
            )
            frames.append(frame)
            member_summaries.append(summary)

    combined = pd.concat(frames, ignore_index=True)
    key = ["symbol", "interval", "timestamp"]
    if combined.duplicated(key).any():
        raise ValueError("Combined SET export contains duplicate canonical keys")
    if set(combined["symbol"]) != set(SYMBOLS):
        raise ValueError("Combined SET export does not contain both Task 1 symbols")

    combined = validate_intraday_frame(combined, timezone=TIMEZONE)
    audit = _cutoff_audit(combined)
    if (~audit["has_usable_bar_before_cutoff"]).any():
        raise ValueError("A symbol/date has no usable 30m bar before the cutoff")

    output_parquet = output_dir / "master_30m_set_export.parquet"
    parquet.write_table(
        pa.Table.from_pandas(combined, preserve_index=False), output_parquet
    )
    audit.to_csv(output_dir / "cutoff_audit.csv", index=False)

    quality = {
        "status": "PASS_WITH_WARNINGS",
        "release_status": "PROVISIONAL_ONLY",
        "checks": {
            "required_symbols": bool(set(combined["symbol"]) == set(SYMBOLS)),
            "required_columns": True,
            "parquet_contract_validation": True,
            "duplicate_keys": int(combined.duplicated(key).sum()),
            "timestamp_timezone": TIMEZONE,
            "timestamp_alignment": all(
                timestamp.minute in (0, 30)
                and timestamp.second == 0
                and timestamp.microsecond == 0
                for timestamp in combined["timestamp"]
            ),
            "ohlc_valid": all(
                (combined["low"] <= combined["open"])
                & (combined["open"] <= combined["high"])
                & (combined["low"] <= combined["close"])
                & (combined["close"] <= combined["high"])
            ),
            "volume_non_negative": bool((combined["volume"] >= 0).all()),
            "all_bars_marked_complete_by_assumption": bool(
                combined["is_complete"].all()
            ),
            "cutoff_has_usable_bar": bool(
                audit["has_usable_bar_before_cutoff"].all()
            ),
            "source_declared_timestamp_semantics": False,
            "source_declared_bar_completion": False,
            "source_declared_volume_semantics": False,
        },
        "warnings": [
            "Source ZIP contains no metadata proving timestamp semantics.",
            "Timestamp is treated as the start of a 30-minute bar by assumption.",
            "Source does not declare per-bar completion; historical rows are marked complete by assumption.",
            "Volume is retained for provenance but excluded from the current Task 1 feature contract.",
            "Observed bar counts vary by trading date; cutoff_audit.csv must be reviewed before promotion.",
            "retrieved_at is the source archive filesystem timestamp, not proof of historical availability.",
        ],
        "member_summaries": member_summaries,
    }
    _write_json(output_dir / "quality.json", quality)
    _write_json(output_dir / "coverage.json", _coverage(audit))

    manifest = {
        "schema_version": "1.0",
        "run_id": run_id,
        "status": "PROVISIONAL_ONLY",
        "task": "task1_intraday_source_normalization",
        "input": {
            "archive_path": str(input_zip),
            "archive_sha256": archive_sha256,
            "archive_mtime_utc": archive_mtime,
            "selected_members": selected_members,
        },
        "output": {
            "parquet": output_parquet.name,
            "rows": len(combined),
            "symbols": {
                str(symbol): int(count)
                for symbol, count in combined["symbol"].value_counts().sort_index().items()
            },
            "interval": INTERVAL,
            "timezone": TIMEZONE,
            "timestamp_semantics": "start_assumed",
            "volume_policy": "retained_in_canonical_input_but_not_used_as_task1_feature",
        },
        "protocol": {
            "prediction_cutoff": "15:45:00 Asia/Bangkok",
            "bar_end_rule": "timestamp + 30 minutes",
            "raw_input_immutable": True,
            "test_evaluated": False,
        },
        "artifacts": {
            "parquet": output_parquet.name,
            "cutoff_audit": "cutoff_audit.csv",
            "quality": "quality.json",
            "coverage": "coverage.json",
            "checksums": "checksums.json",
            "readme": "README.md",
        },
    }
    _write_json(output_dir / "manifest.json", manifest)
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
        "# SET_DATA_EXPORT 30m — Task 1 provisional release\n\n"
        "This is a derived, provisional release built from the immutable source ZIP. "
        "It contains direct 30m stock bars for KBANK and ADVANC.\n\n"
        "The source does not provide metadata proving timestamp semantics, bar "
        "completion, or volume semantics. The normalization therefore records "
        "explicit assumptions in `manifest.json` and `quality.json`. Review "
        "`cutoff_audit.csv` before using this input in a new experiment.\n\n"
        "Volume is retained for lineage but is not used by the current Task 1 "
        "Overnight Gap feature contract. This release has not evaluated Test/Holdout.\n",
        encoding="utf-8",
    )
    return output_dir


def build_argument_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-zip", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--run-id", default="set-export-30m-provisional-v1")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_argument_parser().parse_args(argv)
    output = normalize_set_export(
        args.input_zip,
        args.output_dir,
        run_id=args.run_id,
    )
    print(f"[Task 1 data] Provisional artifacts written to: {output}")
    print("[Task 1 data] Test/Holdout was not evaluated.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
