"""Normalize a validated SETSMART EOD run into canonical Parquet files.

Data Phase 6 of the V1.1 plan. The canonical table keeps exactly the V1 column set
so downstream tasks need no change; every extra SETSMART field is written to a
second table joined on ``symbol + trade_date``.
"""

from __future__ import annotations

import argparse
import io
import json
from datetime import UTC, date, datetime, time
from decimal import Decimal
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pyarrow as pa
import pyarrow.parquet as parquet

from ..common.artifact_io import write_new
from .fetch_setsmart_eod import sha256_hex
from .normalize_yahoo_daily import parquet_schema
from .validate_setsmart_eod import (
    CANONICAL_FLAG,
    PRICE_FIELDS,
    SOURCE_NAME,
    parse_records,
)


BANGKOK = ZoneInfo("Asia/Bangkok")
# SET opens at 10:00; V1 stamped every daily bar at the open and V1.1 keeps that.
DAILY_MARKER_TIME = time(hour=10, minute=0)
# canonical column -> SETSMART field, for the supplementary statistics table.
STATISTICS_FIELDS = (
    ("prior", "prior", "price"),
    ("average", "average", "price"),
    ("aom_volume", "aomVolume", "volume"),
    ("aom_value", "aomValue", "price"),
    ("tr_volume", "trVolume", "volume"),
    ("tr_value", "trValue", "price"),
    ("total_value", "totalValue", "price"),
    ("pe", "pe", "price"),
    ("pbv", "pbv", "price"),
    ("bvps", "bvps", "price"),
    ("dividend_yield", "dividendYield", "price"),
    ("market_cap", "marketCap", "price"),
    ("volume_turnover", "volumeTurnover", "price"),
)
# A null trade report means "no big-lot trade happened", which is a known fact
# rather than missing data, so it normalizes to zero instead of null.
ZERO_FILLED_FIELDS = ("tr_volume", "tr_value")


def json_bytes(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, indent=2).encode("utf-8") + b"\n"


def jsonl_bytes(values: list[dict[str, Any]]) -> bytes:
    return b"".join(
        json.dumps(value, ensure_ascii=False).encode("utf-8") + b"\n" for value in values
    )


def load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    return [
        json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line
    ]


def statistics_schema() -> pa.Schema:
    # SETSMART publishes dividendYield and volumeTurnover with the full tail of a
    # float32 widened to float64, so the supplementary table needs scale 18 to
    # store the provider value without a lossy rescale.
    price_type = pa.decimal128(38, 18)
    volume_type = pa.decimal128(30, 6)
    fields = [
        pa.field("trade_date", pa.date32(), nullable=False),
        pa.field("symbol", pa.string(), nullable=False),
        pa.field("source", pa.string(), nullable=False),
        pa.field("interval", pa.string(), nullable=False),
    ]
    for column, _, kind in STATISTICS_FIELDS:
        fields.append(
            pa.field(
                column,
                volume_type if kind == "volume" else price_type,
                nullable=column not in ZERO_FILLED_FIELDS,
            )
        )
    fields.extend(
        [
            pa.field("adjusted_price_flag", pa.string(), nullable=False),
            pa.field("raw_record_id", pa.string(), nullable=False),
        ]
    )
    return pa.schema(fields)


def raw_record_id(symbol_manifest: dict[str, Any], trade_date: date, checksum: str) -> str:
    return (
        f"{SOURCE_NAME}:{symbol_manifest['source_symbol']}:{symbol_manifest['interval']}"
        f":{trade_date.isoformat()}:{checksum}"
    )


def canonical_rows(
    symbol_manifest: dict[str, Any],
    request: dict[str, Any],
    records: list[dict[str, Any]],
    adjusted_close_by_date: dict[str, Decimal],
) -> list[dict[str, Any]]:
    retrieved_at = datetime.fromisoformat(symbol_manifest["retrieved_at"]).astimezone(UTC)
    rows = []
    for record in records:
        trade_date = date.fromisoformat(record["date"])
        rows.append(
            {
                "timestamp": datetime.combine(trade_date, DAILY_MARKER_TIME, tzinfo=BANGKOK),
                "trade_date": trade_date,
                "symbol": symbol_manifest["symbol"],
                "source": SOURCE_NAME,
                "source_symbol": symbol_manifest["source_symbol"],
                "market": symbol_manifest["market"],
                "currency": symbol_manifest["currency"],
                "interval": symbol_manifest["interval"],
                **{field: record[field] for field in PRICE_FIELDS},
                "volume": record["totalVolume"],
                # A SETSMART end-of-day row only exists once the session has closed.
                "is_complete": True,
                "retrieved_at": retrieved_at,
                "adjusted_close": adjusted_close_by_date.get(record["date"]),
                "raw_record_id": raw_record_id(
                    symbol_manifest, trade_date, request["raw_sha256"]
                ),
                "raw_file": request["raw_file"],
                "raw_sha256": request["raw_sha256"],
            }
        )
    return rows


def statistics_rows(
    symbol_manifest: dict[str, Any],
    request: dict[str, Any],
    records: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    rows = []
    for record in records:
        trade_date = date.fromisoformat(record["date"])
        row = {
            "trade_date": trade_date,
            "symbol": symbol_manifest["symbol"],
            "source": SOURCE_NAME,
            "interval": symbol_manifest["interval"],
            "adjusted_price_flag": record["adjustedPriceFlag"],
            "raw_record_id": raw_record_id(
                symbol_manifest, trade_date, request["raw_sha256"]
            ),
        }
        for column, field, _ in STATISTICS_FIELDS:
            value = record[field]
            if value is None and column in ZERO_FILLED_FIELDS:
                value = Decimal(0)
            row[column] = value
        rows.append(row)
    return rows


def write_parquet(path: Path, rows: list[dict[str, Any]], schema: pa.Schema) -> bytes:
    table = pa.Table.from_pylist(rows, schema=schema)
    buffer = io.BytesIO()
    parquet.write_table(table, buffer, compression="zstd")
    payload = buffer.getvalue()
    write_new(path, payload)
    return payload


def validate_normalized_file(path: Path, expected_symbol: str) -> dict[str, Any]:
    """Revalidate the canonical invariants after Parquet serialization."""
    table = parquet.read_table(path)
    required_columns = [field.name for field in parquet_schema()]
    missing_columns = [name for name in required_columns if name not in table.column_names]
    symbols = set(table["symbol"].to_pylist())
    trade_dates = table["trade_date"].to_pylist()
    timestamps = table["timestamp"].to_pylist()
    required_nulls = {
        name: table[name].null_count
        for name in required_columns
        if name in table.column_names and name != "adjusted_close" and table[name].null_count
    }
    ohlc_violations = 0
    volume_violations = 0
    for open_value, high, low, close, volume in zip(
        table["open"].to_pylist(),
        table["high"].to_pylist(),
        table["low"].to_pylist(),
        table["close"].to_pylist(),
        table["volume"].to_pylist(),
        strict=True,
    ):
        if high < max(open_value, close, low) or low > min(open_value, close, high):
            ohlc_violations += 1
        if volume < 0:
            volume_violations += 1
    checks = {
        "schema_columns": not missing_columns,
        "canonical_symbol": symbols == {expected_symbol},
        "trade_date_sorted": trade_dates == sorted(trade_dates),
        "duplicate_trade_dates": len(trade_dates) == len(set(trade_dates)),
        "required_fields_non_null": not required_nulls,
        "ohlc_invariants": ohlc_violations == 0,
        "volume_non_negative": volume_violations == 0,
        "daily_marker_time": all(
            value.timetz().replace(tzinfo=None) == DAILY_MARKER_TIME for value in timestamps
        ),
    }
    return {
        "status": "PASS" if all(checks.values()) else "FAIL",
        "file": path.name,
        "symbol": expected_symbol,
        "rows": table.num_rows,
        "checks": checks,
        "missing_columns": missing_columns,
        "required_nulls": required_nulls,
        "ohlc_violations": ohlc_violations,
        "volume_violations": volume_violations,
    }


def normalize_run(
    run_manifest_path: Path,
    *,
    validation_dir: Path,
    output_root: Path,
    normalization_id: str,
) -> tuple[Path, dict[str, Any]]:
    """Write canonical and supplementary Parquet files for one validated run."""
    run_manifest = load_json(run_manifest_path)
    validation = load_json(validation_dir / "validation_report.json")
    if validation["input_run_id"] != run_manifest["run_id"]:
        raise ValueError("Validation report does not belong to the input ingestion run")
    if validation["status"] == "FAIL":
        raise ValueError("Cannot normalize a SETSMART validation with status FAIL")

    quarantine_keys = {
        (item["symbol"], item["trade_date"])
        for item in load_jsonl(validation_dir / "quarantine.jsonl")
    }
    output_dir = output_root / run_manifest["source"] / run_manifest["interval"] / normalization_id
    output_dir.mkdir(parents=True, exist_ok=False)

    lineage: list[dict[str, Any]] = []
    cleaning: list[dict[str, Any]] = []
    post_validation: list[dict[str, Any]] = []
    outputs: list[str] = []
    total_input = 0
    total_output = 0
    total_excluded = 0

    for symbol_manifest in run_manifest["symbols"]:
        symbol = symbol_manifest["symbol"]
        by_flag = {
            request["adjusted_price_flag"]: request
            for request in symbol_manifest["requests"]
        }
        canonical_request = by_flag[CANONICAL_FLAG]
        canonical_payload = Path(canonical_request["raw_file"]).read_bytes()
        if sha256_hex(canonical_payload) != canonical_request["raw_sha256"]:
            raise ValueError(f"Raw checksum mismatch for {symbol}")
        records = parse_records(canonical_payload)

        adjusted_close_by_date: dict[str, Decimal] = {}
        adjusted_request = by_flag.get("Y")
        if adjusted_request is not None:
            adjusted_payload = Path(adjusted_request["raw_file"]).read_bytes()
            if sha256_hex(adjusted_payload) != adjusted_request["raw_sha256"]:
                raise ValueError(f"Adjusted raw checksum mismatch for {symbol}")
            adjusted_close_by_date = {
                item["date"]: item["close"] for item in parse_records(adjusted_payload)
            }

        rows = canonical_rows(
            symbol_manifest, canonical_request, records, adjusted_close_by_date
        )
        statistics = statistics_rows(symbol_manifest, canonical_request, records)
        total_input += len(rows)

        accepted = []
        accepted_statistics = []
        for row, statistic in zip(rows, statistics, strict=True):
            if (symbol, row["trade_date"].isoformat()) in quarantine_keys:
                total_excluded += 1
                continue
            accepted.append(row)
            accepted_statistics.append(statistic)
        accepted.sort(key=lambda row: row["trade_date"])
        accepted_statistics.sort(key=lambda row: row["trade_date"])

        canonical_name = f"{symbol}.parquet"
        statistics_name = f"{symbol}_statistics.parquet"
        write_parquet(output_dir / canonical_name, accepted, parquet_schema())
        write_parquet(
            output_dir / statistics_name, accepted_statistics, statistics_schema()
        )
        post_validation.append(
            validate_normalized_file(output_dir / canonical_name, symbol)
        )
        outputs.extend([canonical_name, statistics_name])
        total_output += len(accepted)
        cleaning.append(
            {
                "symbol": symbol,
                "input_rows": len(rows),
                "output_rows": len(accepted),
                "excluded_quarantine_rows": len(rows) - len(accepted),
                "imputation": "none",
                "forward_fill": "none",
                "zero_filled_fields": list(ZERO_FILLED_FIELDS),
                "output_file": canonical_name,
                "statistics_file": statistics_name,
            }
        )
        for row in accepted:
            lineage.append(
                {
                    "normalized_file": canonical_name,
                    "symbol": symbol,
                    "trade_date": row["trade_date"].isoformat(),
                    "raw_record_id": row["raw_record_id"],
                    "raw_file": row["raw_file"],
                    "raw_sha256": row["raw_sha256"],
                }
            )

    column_mapping = {
        "trade_date": "date",
        "timestamp": "trade_date at 10:00 Asia/Bangkok, the SET opening marker",
        "symbol": "symbol",
        "source": f"constant {SOURCE_NAME}",
        "source_symbol": "symbol",
        "open": "open (adjustedPriceFlag=N)",
        "high": "high (adjustedPriceFlag=N)",
        "low": "low (adjustedPriceFlag=N)",
        "close": "close (adjustedPriceFlag=N)",
        "volume": "totalVolume",
        "adjusted_close": "close (adjustedPriceFlag=Y)",
        "is_complete": "constant true; an EOD row exists only after the session closes",
        "retrieved_at": "ingestion manifest retrieved_at",
        "raw_record_id": "source + source_symbol + interval + trade_date + raw_sha256",
        "statistics_table": {
            column: field for column, field, _ in STATISTICS_FIELDS
        },
    }
    write_new(output_dir / "column_mapping.json", json_bytes(column_mapping))

    cleaning_report = {
        "input_run_id": run_manifest["run_id"],
        "validation_id": validation["validation_id"],
        "input_rows": total_input,
        "output_rows": total_output,
        "excluded_rows": total_excluded,
        "imputation": "none",
        "forward_fill": "none",
        "clamping": "none",
        "quarantine_policy": "exclude Phase 3-4 quarantine keys; preserve ledger reference",
        "rows_are_features_or_targets": False,
        "symbols": cleaning,
    }
    write_new(output_dir / "cleaning_report.json", json_bytes(cleaning_report))
    write_new(output_dir / "lineage.jsonl", jsonl_bytes(lineage))
    post_validation_status = (
        "PASS" if all(item["status"] == "PASS" for item in post_validation) else "FAIL"
    )
    write_new(
        output_dir / "post_validation_report.json",
        json_bytes({"status": post_validation_status, "checks": post_validation}),
    )
    if post_validation_status == "FAIL":
        raise ValueError("Post-normalization validation failed")

    manifest = {
        "status": "PASS_WITH_WARNINGS"
        if total_excluded or validation["status"] != "PASS"
        else "PASS",
        "phase": "Data Phase 6 - Normalize and clean SETSMART EOD",
        "normalization_id": normalization_id,
        "input_run_id": run_manifest["run_id"],
        "validation_id": validation["validation_id"],
        "source": run_manifest["source"],
        "interval": run_manifest["interval"],
        "created_at": datetime.now(UTC).isoformat(),
        "storage_format": "parquet",
        "raw_mutated": False,
        "canonical_price_basis": "raw_unadjusted_adjustedPriceFlag_N",
        "adjusted_close_basis": "adjustedPriceFlag_Y_close",
        "timestamp_semantics": "trade_date at 10:00 Asia/Bangkok; not the close time",
        "volume_semantics": "SETSMART totalVolume in shares",
        "calendar_source": "set_official_via_setsmart_returned_trade_dates",
        "decimal_parsing_enforced": True,
        "target_or_feature_columns_created": False,
        "post_validation_status": post_validation_status,
        "licence": "personal_use_only",
        "summary": {
            "input_rows": total_input,
            "output_rows": total_output,
            "excluded_quarantine_rows": total_excluded,
        },
        "outputs": [
            *sorted(outputs),
            "column_mapping.json",
            "cleaning_report.json",
            "lineage.jsonl",
            "post_validation_report.json",
        ],
    }
    write_new(output_dir / "transformation_manifest.json", json_bytes(manifest))
    return output_dir, manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-manifest", type=Path, required=True)
    parser.add_argument("--validation-dir", type=Path, required=True)
    parser.add_argument("--output-root", type=Path, default=Path("data/processed"))
    parser.add_argument("--normalization-id", required=True)
    args = parser.parse_args()
    output_dir, manifest = normalize_run(
        args.run_manifest,
        validation_dir=args.validation_dir,
        output_root=args.output_root,
        normalization_id=args.normalization_id,
    )
    print(output_dir)
    print(json.dumps(manifest, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
