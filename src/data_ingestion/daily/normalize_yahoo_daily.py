"""Normalize an approved Yahoo daily raw run into canonical Parquet files."""

from __future__ import annotations

import argparse
import io
import json
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pyarrow as pa
import pyarrow.parquet as parquet

from ..common.artifact_io import write_new
from .fetch_yahoo_daily import sha256_hex
from .validate_yahoo_daily import is_incomplete_daily_row


BANGKOK = ZoneInfo("Asia/Bangkok")
PRICE_FIELDS = ("open", "high", "low", "close", "adjusted_close")
REQUIRED_FIELDS = ("open", "high", "low", "close", "volume")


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
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def raw_rows(payload: bytes, manifest: dict[str, Any]) -> list[dict[str, Any]]:
    parsed = json.loads(payload.decode("utf-8"), parse_float=Decimal)
    result = parsed["chart"]["result"][0]
    timestamps = result["timestamp"]
    quote = result["indicators"]["quote"][0]
    adjusted = ((result.get("indicators") or {}).get("adjclose") or [{}])[0].get(
        "adjclose"
    ) or []
    rows = []
    for index, timestamp in enumerate(timestamps):
        trade_date = datetime.fromtimestamp(timestamp, BANGKOK).date()
        key_row = {"timestamp": timestamp, "trade_date": trade_date.isoformat()}
        rows.append(
            {
                "timestamp": datetime.fromtimestamp(timestamp, BANGKOK),
                "trade_date": trade_date,
                "symbol": manifest["symbol"],
                "source": manifest["source"],
                "source_symbol": manifest["source_symbol"],
                "market": manifest["market"],
                "currency": manifest["currency"],
                "interval": manifest["interval"],
                "open": quote["open"][index],
                "high": quote["high"][index],
                "low": quote["low"][index],
                "close": quote["close"][index],
                "volume": Decimal(quote["volume"][index])
                if quote["volume"][index] is not None
                else None,
                "is_complete": not is_incomplete_daily_row(manifest, key_row),
                "retrieved_at": datetime.fromisoformat(manifest["retrieved_at"]).astimezone(UTC),
                "adjusted_close": adjusted[index] if index < len(adjusted) else None,
                "raw_record_id": (
                    f"{manifest['source']}:{manifest['source_symbol']}:{manifest['interval']}"
                    f":{trade_date.isoformat()}:{manifest['raw_sha256']}"
                ),
                "raw_file": manifest["raw_file"],
                "raw_sha256": manifest["raw_sha256"],
            }
        )
    return rows


def parquet_schema() -> pa.Schema:
    # Yahoo adjusted-close values can contain binary-float precision beyond
    # the two decimal places used by raw OHLC values. Preserve those values
    # exactly instead of allowing Arrow to rescale and lose information.
    price_type = pa.decimal128(38, 15)
    volume_type = pa.decimal128(30, 6)
    return pa.schema(
        [
            pa.field("timestamp", pa.timestamp("us", tz="Asia/Bangkok"), nullable=False),
            pa.field("trade_date", pa.date32(), nullable=False),
            pa.field("symbol", pa.string(), nullable=False),
            pa.field("source", pa.string(), nullable=False),
            pa.field("source_symbol", pa.string(), nullable=False),
            pa.field("market", pa.string(), nullable=False),
            pa.field("currency", pa.string(), nullable=False),
            pa.field("interval", pa.string(), nullable=False),
            pa.field("open", price_type, nullable=False),
            pa.field("high", price_type, nullable=False),
            pa.field("low", price_type, nullable=False),
            pa.field("close", price_type, nullable=False),
            pa.field("volume", volume_type, nullable=False),
            pa.field("is_complete", pa.bool_(), nullable=False),
            pa.field("retrieved_at", pa.timestamp("us", tz="UTC"), nullable=False),
            pa.field("adjusted_close", price_type, nullable=True),
            pa.field("raw_record_id", pa.string(), nullable=False),
            pa.field("raw_file", pa.string(), nullable=False),
            pa.field("raw_sha256", pa.string(), nullable=False),
        ]
    )


def write_parquet(path: Path, rows: list[dict[str, Any]]) -> None:
    table = pa.Table.from_pylist(rows, schema=parquet_schema())
    buffer = io.BytesIO()
    parquet.write_table(table, buffer, compression="zstd")
    write_new(path, buffer.getvalue())


def validate_normalized_file(path: Path, expected_symbol: str) -> dict[str, Any]:
    """Revalidate canonical invariants after Parquet serialization."""
    table = parquet.read_table(path)
    required_columns = [field.name for field in parquet_schema()]
    missing_columns = [name for name in required_columns if name not in table.column_names]
    symbol_values = set(table["symbol"].to_pylist()) if "symbol" in table.column_names else set()
    timestamps = table["timestamp"].to_pylist() if "timestamp" in table.column_names else []
    duplicates = len(timestamps) - len(set(timestamps))
    sorted_ok = timestamps == sorted(timestamps)
    null_counts = {
        name: table[name].null_count for name in required_columns if name in table.column_names
    }
    required_nulls = {
        name: count
        for name, count in null_counts.items()
        if name != "adjusted_close" and count
    }

    ohlc_violations = 0
    volume_violations = 0
    if all(name in table.column_names for name in REQUIRED_FIELDS):
        for row in zip(
            *(table[name].to_pylist() for name in ("open", "high", "low", "close", "volume")),
            strict=True,
        ):
            open_value, high, low, close, volume = row
            if (
                high < max(open_value, close)
                or low > min(open_value, close)
                or min(open_value, high, low, close) < 0
            ):
                ohlc_violations += 1
            if volume < 0:
                volume_violations += 1

    checks = {
        "schema_columns": not missing_columns,
        "canonical_symbol": symbol_values == {expected_symbol},
        "timestamp_sorted": sorted_ok,
        "duplicate_timestamps": duplicates == 0,
        "required_fields_non_null": not required_nulls,
        "ohlc_invariants": ohlc_violations == 0,
        "volume_non_negative": volume_violations == 0,
    }
    return {
        "status": "PASS" if all(checks.values()) else "FAIL",
        "file": path.name,
        "symbol": expected_symbol,
        "rows": table.num_rows,
        "checks": checks,
        "missing_columns": missing_columns,
        "unexpected_symbols": sorted(symbol_values - {expected_symbol}),
        "duplicate_timestamps": duplicates,
        "required_nulls": required_nulls,
        "ohlc_violations": ohlc_violations,
        "volume_violations": volume_violations,
    }


def normalize_run(
    phase3_manifest_path: Path,
    *,
    validation_dir: Path,
    output_root: Path,
    normalization_id: str,
) -> tuple[Path, dict[str, Any]]:
    """Create canonical Parquet source files while excluding Phase 4 quarantine keys."""
    phase3 = load_json(phase3_manifest_path)
    validation = load_json(validation_dir / "validation_report.json")
    if validation["input_run_id"] != phase3["run_id"]:
        raise ValueError("Validation report does not belong to the Phase 3 input run")
    if validation["status"] == "FAIL":
        raise ValueError("Cannot normalize a Phase 4 validation with status FAIL")

    quarantine_entries = load_jsonl(validation_dir / "quarantine.jsonl")
    quarantine_keys = {
        (item["symbol"], item["timestamp"]) for item in quarantine_entries
    }
    output_dir = output_root / phase3["source"] / phase3["interval"] / normalization_id
    output_dir.mkdir(parents=True, exist_ok=False)

    column_mapping = {
        "timestamp": "chart.result.timestamp -> timezone-aware provider marker",
        "trade_date": "Asia/Bangkok date(timestamp)",
        "symbol": "Phase 3 canonical symbol mapping",
        "source": "Phase 3 manifest.source",
        "source_symbol": "Phase 3 manifest.source_symbol",
        "open": "chart.result.indicators.quote[0].open",
        "high": "chart.result.indicators.quote[0].high",
        "low": "chart.result.indicators.quote[0].low",
        "close": "chart.result.indicators.quote[0].close",
        "volume": "chart.result.indicators.quote[0].volume",
        "adjusted_close": "chart.result.indicators.adjclose[0].adjclose",
        "is_complete": "Phase 4 completeness rule",
        "retrieved_at": "Phase 3 manifest.retrieved_at",
        "raw_record_id": "source + source_symbol + interval + trade_date + raw_sha256",
    }
    write_new(output_dir / "column_mapping.json", json_bytes(column_mapping))

    lineage = []
    cleaning = []
    total_input = 0
    total_output = 0
    total_excluded = 0
    total_deduplicated = 0
    post_validation = []

    for symbol_manifest in phase3["symbols"]:
        raw_path = Path(symbol_manifest["raw_file"])
        payload = raw_path.read_bytes()
        if sha256_hex(payload) != symbol_manifest["raw_sha256"]:
            raise ValueError(f"Raw checksum mismatch for {symbol_manifest['symbol']}")
        rows = raw_rows(payload, symbol_manifest)
        total_input += len(rows)
        accepted = []
        seen = set()
        excluded = 0
        deduplicated = 0
        for row in rows:
            key = (row["symbol"], int(row["timestamp"].timestamp()))
            if key in quarantine_keys:
                excluded += 1
                continue
            if key in seen:
                deduplicated += 1
                continue
            seen.add(key)
            accepted.append(row)

        accepted.sort(key=lambda row: (row["symbol"], row["trade_date"], row["timestamp"]))
        parquet_name = f"{symbol_manifest['symbol']}.parquet"
        parquet_path = output_dir / parquet_name
        write_parquet(parquet_path, accepted)
        post_validation.append(validate_normalized_file(parquet_path, symbol_manifest["symbol"]))
        total_output += len(accepted)
        total_excluded += excluded
        total_deduplicated += deduplicated
        cleaning.append(
            {
                "symbol": symbol_manifest["symbol"],
                "input_rows": len(rows),
                "output_rows": len(accepted),
                "excluded_quarantine_rows": excluded,
                "deduplicated_rows": deduplicated,
                "imputation": "none",
                "forward_fill": "none",
                "output_file": parquet_name,
            }
        )
        for row in accepted:
            lineage.append(
                {
                    "normalized_file": parquet_name,
                    "symbol": row["symbol"],
                    "trade_date": row["trade_date"].isoformat(),
                    "raw_record_id": row["raw_record_id"],
                    "raw_file": row["raw_file"],
                    "raw_sha256": row["raw_sha256"],
                }
            )

    cleaning_report = {
        "input_run_id": phase3["run_id"],
        "validation_id": validation["validation_id"],
        "input_rows": total_input,
        "output_rows": total_output,
        "excluded_rows": total_excluded,
        "deduplicated_rows": total_deduplicated,
        "imputation": "none",
        "forward_fill": "none",
        "quarantine_policy": "exclude Phase 4 quarantine keys; preserve ledger reference",
        "rows_are_features_or_targets": False,
        "symbols": cleaning,
    }
    write_new(output_dir / "cleaning_report.json", json_bytes(cleaning_report))
    write_new(output_dir / "quarantine_report.jsonl", jsonl_bytes(quarantine_entries))
    write_new(output_dir / "lineage.jsonl", jsonl_bytes(lineage))
    post_validation_status = "PASS" if all(
        item["status"] == "PASS" for item in post_validation
    ) else "FAIL"
    write_new(
        output_dir / "post_validation_report.json",
        json_bytes(
            {
                "status": post_validation_status,
                "checks": post_validation,
            }
        ),
    )
    if post_validation_status == "FAIL":
        raise ValueError("Post-normalization validation failed")

    status = "PASS_WITH_WARNINGS" if total_excluded or validation["status"] != "PASS" else "PASS"
    transformation_manifest = {
        "status": status,
        "phase": "Phase 5 - Normalize and clean",
        "normalization_id": normalization_id,
        "input_run_id": phase3["run_id"],
        "validation_id": validation["validation_id"],
        "source": phase3["source"],
        "interval": phase3["interval"],
        "created_at": datetime.now(UTC).isoformat(),
        "storage_format": "parquet",
        "raw_mutated": False,
        "canonical_price_basis": "raw",
        "timestamp_semantics": "daily_provider_marker_not_close_time",
        "volume_semantics": "yahoo_reported_daily_volume",
        "target_or_feature_columns_created": False,
        "post_validation_status": post_validation_status,
        "summary": {
            "input_rows": total_input,
            "output_rows": total_output,
            "excluded_quarantine_rows": total_excluded,
            "deduplicated_rows": total_deduplicated,
        },
        "outputs": [
            "KBANK.parquet",
            "ADVANC.parquet",
            "column_mapping.json",
            "cleaning_report.json",
            "quarantine_report.jsonl",
            "lineage.jsonl",
            "post_validation_report.json",
        ],
    }
    write_new(output_dir / "transformation_manifest.json", json_bytes(transformation_manifest))
    return output_dir, transformation_manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--phase3-manifest", type=Path, required=True)
    parser.add_argument("--validation-dir", type=Path, required=True)
    parser.add_argument(
        "--output-root", type=Path, default=Path("data/processed")
    )
    parser.add_argument("--normalization-id", required=True)
    args = parser.parse_args()
    output_dir, manifest = normalize_run(
        args.phase3_manifest,
        validation_dir=args.validation_dir,
        output_root=args.output_root,
        normalization_id=args.normalization_id,
    )
    print(output_dir)
    print(json.dumps(manifest, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
