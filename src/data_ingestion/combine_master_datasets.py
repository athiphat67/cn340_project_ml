"""Combine the daily master release with the iTick 30-minute prototype.

The two inputs describe the same symbols at different granularities, so they are
unioned in long format and kept apart by ``interval`` rather than joined. Callers
must filter on ``interval`` before modelling; mixing 1d and 30m rows in one series
would double count the same trading day.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from collections import defaultdict
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as parquet

from .fetch_and_compare import write_new


SYMBOLS = ("KBANK", "ADVANC")
# Present on the 30m rows only; the daily release predates these columns.
INTRADAY_ONLY = ("bar_end", "turnover_value", "session", "is_set_trading_window", "source_timezone")


def unified_schema(daily: pa.Schema, intraday: pa.Schema) -> pa.Schema:
    """Daily columns first, then the intraday extras relaxed to nullable."""
    fields = list(daily)
    for name in INTRADAY_ONLY:
        fields.append(intraday.field(name).with_nullable(True))
    return pa.schema(fields)


def align(table: pa.Table, schema: pa.Schema) -> pa.Table:
    columns = []
    for field in schema:
        if field.name in table.column_names:
            columns.append(table[field.name].cast(field.type))
        else:
            columns.append(pa.nulls(table.num_rows, field.type))
    return pa.Table.from_arrays(columns, schema=schema)


def rows_of(table: pa.Table) -> list[dict[str, Any]]:
    columns = {name: table[name].to_pylist() for name in table.column_names}
    return [{name: values[i] for name, values in columns.items()} for i in range(table.num_rows)]


def daily_rollup(intraday_rows: list[dict[str, Any]]) -> dict[tuple[str, Any], dict[str, Any]]:
    """Rebuild a daily bar from the 30m labels so it can be compared with the release."""
    grouped: dict[tuple[str, Any], list[dict[str, Any]]] = defaultdict(list)
    for row in intraday_rows:
        grouped[(row["symbol"], row["trade_date"])].append(row)
    rollup = {}
    for key, bars in grouped.items():
        bars.sort(key=lambda item: item["timestamp"])
        rollup[key] = {
            "open": bars[0]["open"],
            "high": max(bar["high"] for bar in bars),
            "low": min(bar["low"] for bar in bars),
            "close": bars[-1]["close"],
            "volume": sum((bar["volume"] for bar in bars), Decimal(0)),
            "bars": len(bars),
        }
    return rollup


def reconcile(daily_rows: list[dict[str, Any]], intraday_rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Evidence only: the 30m source gate stays deferred whatever this reports."""
    rollup = daily_rollup(intraday_rows)
    daily_by_key = {(row["symbol"], row["trade_date"]): row for row in daily_rows}
    overlap = sorted(set(rollup) & set(daily_by_key), key=lambda k: (k[1], k[0]))
    close_diffs, volume_diffs = [], []
    for key in overlap:
        got, want = rollup[key], daily_by_key[key]
        if abs(got["close"] - want["close"]) > Decimal("0.000001"):
            close_diffs.append({
                "symbol": key[0], "trade_date": key[1].isoformat(),
                "itick_30m_close": str(got["close"]), "daily_release_close": str(want["close"]),
                "absolute_difference": str(abs(got["close"] - want["close"])),
            })
        if got["volume"] != want["volume"]:
            volume_diffs.append({
                "symbol": key[0], "trade_date": key[1].isoformat(),
                "itick_30m_volume_sum": str(got["volume"]), "daily_release_volume": str(want["volume"]),
            })
    return {
        "status": "EVIDENCE_ONLY",
        "purpose": "Compare 30m rollups with the approved daily release; does not clear the deferred 30m source gate.",
        "overlap_days": len(overlap),
        "overlap_start": overlap[0][1].isoformat() if overlap else None,
        "overlap_end": overlap[-1][1].isoformat() if overlap else None,
        "close_match_days": len(overlap) - len(close_diffs),
        "close_mismatch_days": len(close_diffs),
        "close_mismatches": close_diffs[:50],
        "volume_mismatch_days": len(volume_diffs),
        "volume_note": "iTick 30m volume scope is unconfirmed against SET; a mismatch is expected and is not a defect on its own.",
        "volume_mismatches": volume_diffs[:50],
    }


def combine(
    daily_path: Path, intraday_dir: Path, output_dir: Path, *, dataset_version: str, code_version: str
) -> dict[str, Any]:
    daily = parquet.read_table(daily_path)
    intraday_tables = [parquet.read_table(intraday_dir / f"{symbol}.parquet") for symbol in SYMBOLS]
    intraday = pa.concat_tables(intraday_tables)

    schema = unified_schema(daily.schema, intraday.schema)
    combined = pa.concat_tables([align(daily, schema), align(intraday, schema)])
    order = pa.compute.sort_indices(
        combined, sort_keys=[("interval", "ascending"), ("symbol", "ascending"), ("timestamp", "ascending")]
    )
    combined = combined.take(order)

    output_dir.mkdir(parents=True, exist_ok=False)
    out_parquet = output_dir / f"{dataset_version.replace('-', '_')}.parquet"
    parquet.write_table(combined, out_parquet)

    intraday_meta = json.loads((intraday_dir / "metadata.json").read_text(encoding="utf-8"))
    manifest = {
        "status": "PROTOTYPE_NOT_FOR_OFFICIAL_RELEASE",
        "dataset_version": dataset_version,
        "created_at": datetime.now(UTC).isoformat(),
        "code_version": code_version,
        "policy": "long-format union; filter on `interval` before modelling. 1d and 30m rows cover the same days.",
        "components": {
            "1d": {
                "source_dataset": daily_path.parent.name,
                "path": str(daily_path),
                "sha256": hashlib.sha256(daily_path.read_bytes()).hexdigest(),
                "status": "APPROVED",
            },
            "30m": {
                "source_dataset": "itick-30m-prototype",
                "path": str(intraday_dir),
                "raw_run": intraday_meta["raw_run"],
                "status": intraday_meta["status"],
                "source_gate": intraday_meta["source_gate"],
                "clean_start_date": intraday_meta["clean_start_date"],
            },
        },
        "rows_by_interval": {
            "1d": daily.num_rows,
            "30m": intraday.num_rows,
            "total": combined.num_rows,
        },
        "columns_null_for_1d_rows": list(INTRADAY_ONLY),
        "warnings": [
            "30m rows are prototype grade: SET holiday, bar-label and independent 30m reconciliation gates are all deferred.",
            "Do not use 30m close in place of official SET close.",
            "Never train on 1d and 30m rows together without filtering on `interval`.",
        ],
        "licence": "personal_use_only",
        "redistribution": "prohibited_without_written_permission",
    }
    write_new(output_dir / "manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2).encode() + b"\n")

    evidence = reconcile(rows_of(daily), rows_of(intraday))
    write_new(output_dir / "reconciliation_30m_vs_1d.json", json.dumps(evidence, ensure_ascii=False, indent=2).encode() + b"\n")

    checksums = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(output_dir.iterdir())}
    write_new(output_dir / "checksums.json", json.dumps(checksums, ensure_ascii=False, indent=2).encode() + b"\n")
    return {"manifest": manifest, "reconciliation": evidence}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--daily-parquet", type=Path, required=True)
    parser.add_argument("--intraday-dir", type=Path, default=Path("data/processed/itick"))
    parser.add_argument("--output-root", type=Path, default=Path("data/final_data"))
    parser.add_argument("--dataset-version", required=True)
    parser.add_argument("--code-version", required=True)
    args = parser.parse_args()
    result = combine(
        args.daily_parquet, args.intraday_dir, args.output_root / args.dataset_version,
        dataset_version=args.dataset_version, code_version=args.code_version,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
