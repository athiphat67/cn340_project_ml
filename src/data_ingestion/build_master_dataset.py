"""Build the Phase 7 model-ready draft master dataset."""

from __future__ import annotations

import argparse
import io
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as parquet

from .data_paths import PROCESSED_MASTER
from .fetch_and_compare import write_new
from .fetch_yahoo_daily import sha256_hex


SYMBOLS = ("KBANK", "ADVANC")
REQUIRED_FIELDS = (
    "timestamp",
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
    "is_complete",
    "retrieved_at",
    "raw_record_id",
)
FORBIDDEN_FIELDS = ("target", "feature", "split")
MASTER_FILENAME = "master_prices_v1_draft.parquet"


def load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line
    ]


def json_bytes(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, indent=2).encode("utf-8") + b"\n"


def jsonl_bytes(values: list[dict[str, Any]]) -> bytes:
    return b"".join(
        json.dumps(value, ensure_ascii=False).encode("utf-8") + b"\n" for value in values
    )


def table_rows(path: Path) -> tuple[pa.Schema, list[dict[str, Any]]]:
    table = parquet.read_table(path)
    columns = {name: table[name].to_pylist() for name in table.column_names}
    rows = [
        {name: values[index] for name, values in columns.items()}
        for index in range(table.num_rows)
    ]
    return table.schema, rows


def exclusion_reason(
    reconciliation: dict[tuple[str, str], dict[str, Any]],
    symbol: str,
    trade_date: str,
) -> str:
    item = reconciliation.get((symbol, trade_date), {})
    if item.get("classification") == "official_set_holiday_candidate":
        return "OFFICIAL_SET_HOLIDAY"
    return "PROVIDER_ZERO_VOLUME_UNRESOLVED"


def validate_master(table: pa.Table) -> dict[str, Any]:
    missing_columns = [name for name in REQUIRED_FIELDS if name not in table.column_names]
    forbidden_columns = [name for name in FORBIDDEN_FIELDS if name in table.column_names]
    rows = table.to_pylist()
    keys = [(row["symbol"], row["interval"], row["trade_date"]) for row in rows]
    sorted_keys = sorted(
        keys,
        key=lambda key: (key[0], key[1], key[2]),
    )
    required_nulls = {
        name: table[name].null_count
        for name in REQUIRED_FIELDS
        if name in table.column_names and table[name].null_count
    }
    checks = {
        "required_columns": not missing_columns,
        "allowed_symbols": set(table["symbol"].to_pylist()) == set(SYMBOLS),
        "primary_key_unique": len(keys) == len(set(keys)),
        "deterministic_order": keys == sorted_keys,
        "required_fields_non_null": not required_nulls,
        "complete_rows_only": all(table["is_complete"].to_pylist()),
        "positive_volume_only": all(value > 0 for value in table["volume"].to_pylist()),
        "lineage_present": table["raw_record_id"].null_count == 0,
        "no_downstream_columns": not forbidden_columns,
    }
    return {
        "status": "PASS" if all(checks.values()) else "FAIL",
        "checks": checks,
        "missing_columns": missing_columns,
        "forbidden_columns": forbidden_columns,
        "required_nulls": required_nulls,
        "duplicate_primary_keys": len(keys) - len(set(keys)),
    }


def build_master_dataset(
    normalized_dir: Path,
    *,
    reconciliation_dir: Path,
    output_root: Path,
    dataset_version: str,
) -> tuple[Path, dict[str, Any]]:
    """Build one immutable draft master release and its quality evidence."""
    normalization = load_json(normalized_dir / "transformation_manifest.json")
    reconciliation_report = load_json(reconciliation_dir / "reconciliation_report.json")
    source_reconciliation = load_json(reconciliation_dir / "source_reconciliation.json")
    corporate_actions = load_json(reconciliation_dir / "corporate_action_ledger.json")
    if normalization["status"] == "FAIL" or reconciliation_report["status"] == "FAIL":
        raise ValueError("Cannot build a master dataset from failed upstream evidence")

    anomaly_rows = load_jsonl(reconciliation_dir / "anomaly_resolution.jsonl")
    zero_volume_reconciliation = {
        (item["symbol"], item["trade_date"]): item
        for item in anomaly_rows
        if item["rule"] == "ZERO_VOLUME"
    }
    output_dir = output_root / dataset_version
    output_dir.mkdir(parents=True, exist_ok=False)

    schema = None
    input_rows = []
    for symbol in SYMBOLS:
        current_schema, rows = table_rows(normalized_dir / f"{symbol}.parquet")
        if schema is None:
            schema = current_schema
        elif current_schema != schema:
            raise ValueError("Normalized symbol files do not share one canonical schema")
        input_rows.extend(rows)
    if schema is None:
        raise ValueError("No normalized rows were loaded")

    accepted = []
    exclusions = []
    for row in input_rows:
        if row["volume"] == 0:
            trade_date = row["trade_date"].isoformat()
            exclusions.append(
                {
                    "symbol": row["symbol"],
                    "interval": row["interval"],
                    "trade_date": trade_date,
                    "reason_code": exclusion_reason(
                        zero_volume_reconciliation, row["symbol"], trade_date
                    ),
                    "action": "EXCLUDE_FROM_MODEL_READY_DRAFT",
                    "raw_record_id": row["raw_record_id"],
                    "source": row["source"],
                    "source_symbol": row["source_symbol"],
                }
            )
            continue
        accepted.append(row)

    accepted.sort(key=lambda row: (row["symbol"], row["interval"], row["trade_date"]))
    exclusions.sort(key=lambda row: (row["symbol"], row["interval"], row["trade_date"]))
    master_table = pa.Table.from_pylist(accepted, schema=schema)
    quality = validate_master(master_table)
    if quality["status"] == "FAIL":
        raise ValueError("Draft master dataset failed validation")

    buffer = io.BytesIO()
    parquet.write_table(master_table, buffer, compression="zstd")
    parquet_bytes = buffer.getvalue()
    write_new(output_dir / MASTER_FILENAME, parquet_bytes)

    coverage = {}
    lineage = {}
    for symbol in SYMBOLS:
        symbol_rows = [row for row in accepted if row["symbol"] == symbol]
        coverage[symbol] = {
            "rows": len(symbol_rows),
            "start_date": min(row["trade_date"] for row in symbol_rows).isoformat(),
            "end_date": max(row["trade_date"] for row in symbol_rows).isoformat(),
            "excluded_zero_volume_rows": sum(
                item["symbol"] == symbol for item in exclusions
            ),
        }
        lineage[symbol] = {
            "source": sorted({row["source"] for row in symbol_rows}),
            "source_symbol": sorted({row["source_symbol"] for row in symbol_rows}),
            "raw_files": sorted({row["raw_file"] for row in symbol_rows}),
            "raw_sha256": sorted({row["raw_sha256"] for row in symbol_rows}),
            "raw_record_ids": len({row["raw_record_id"] for row in symbol_rows}),
        }

    write_new(output_dir / "exclusions.jsonl", jsonl_bytes(exclusions))
    write_new(
        output_dir / "master_prices_v1_draft.quality.json",
        json_bytes(
            {
                **quality,
                "excluded_zero_volume_rows": len(exclusions),
                "upstream_quarantined_ohlc_rows": reconciliation_report["summary"][
                    "quarantined_ohlc_rows"
                ],
                "corporate_action_status": corporate_actions["status"],
            }
        ),
    )
    write_new(
        output_dir / "master_prices_v1_draft.coverage.json", json_bytes(coverage)
    )
    write_new(output_dir / "master_prices_v1_draft.lineage.json", json_bytes(lineage))

    manifest = {
        "status": "PASS_WITH_WARNINGS",
        "phase": "Phase 7 - Draft canonical master dataset",
        "dataset_version": dataset_version,
        "release_kind": "model_ready_draft",
        "created_at": datetime.now(UTC).isoformat(),
        "input_normalization_id": normalization["normalization_id"],
        "input_reconciliation_id": reconciliation_report["reconciliation_id"],
        "source_precedence": source_reconciliation["source_precedence"],
        "canonical_price_basis": "raw",
        "zero_volume_policy": "exclude from model-ready draft; retain upstream evidence",
        "corporate_action_policy": "preserve separate adjusted_close; do not rewrite raw OHLC",
        "target_feature_or_split_columns_created": False,
        "final_release_authorized": False,
        "summary": {
            "input_rows": len(input_rows),
            "output_rows": len(accepted),
            "excluded_zero_volume_rows": len(exclusions),
            "upstream_quarantined_ohlc_rows": reconciliation_report["summary"][
                "quarantined_ohlc_rows"
            ],
        },
        "output_sha256": sha256_hex(parquet_bytes),
        "validation_status": quality["status"],
        "warnings": [
            "Zero-volume source rows are excluded from this draft and remain in upstream evidence.",
            "Corporate actions are not fully verified against the official SET ledger.",
        ],
        "outputs": [
            MASTER_FILENAME,
            "master_prices_v1_draft.quality.json",
            "master_prices_v1_draft.coverage.json",
            "master_prices_v1_draft.lineage.json",
            "exclusions.jsonl",
        ],
    }
    write_new(
        output_dir / "master_prices_v1_draft.manifest.json", json_bytes(manifest)
    )
    return output_dir, manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--normalized-dir", type=Path, required=True)
    parser.add_argument("--reconciliation-dir", type=Path, required=True)
    parser.add_argument("--output-root", type=Path, default=PROCESSED_MASTER)
    parser.add_argument("--dataset-version", required=True)
    args = parser.parse_args()
    output_dir, manifest = build_master_dataset(
        args.normalized_dir,
        reconciliation_dir=args.reconciliation_dir,
        output_root=args.output_root,
        dataset_version=args.dataset_version,
    )
    print(output_dir)
    print(json.dumps(manifest, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
