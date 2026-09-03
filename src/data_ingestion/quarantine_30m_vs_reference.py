"""Cut a reference-consistent 30-minute release by removing disagreeing days.

Observed iTick values are never rewritten to match the daily master. A trade date
whose 30m rollup disagrees with the reference is dropped whole and recorded with
its evidence, which keeps the release honest about what iTick actually returned
while giving downstream a subset that agrees with the approved daily master.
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


SYMBOLS = ("KBANK", "ADVANC")
FIELDS = ("open", "high", "low", "close")
TOLERANCE = Decimal("0.000001")


def read_rows(path: Path) -> list[dict[str, Any]]:
    table = parquet.read_table(path)
    columns = {name: table[name].to_pylist() for name in table.column_names}
    return [{name: values[i] for name, values in columns.items()} for i in range(table.num_rows)]


def classify(daily_path: Path, source_dir: Path) -> tuple[dict, list[dict], list[dict]]:
    reference = {}
    for row in read_rows(daily_path):
        reference[(row["symbol"], row["trade_date"])] = row
    last_reference_date = max(key[1] for key in reference)

    grouped: dict[tuple[str, Any], list[dict[str, Any]]] = defaultdict(list)
    for symbol in SYMBOLS:
        for row in read_rows(source_dir / f"{symbol}.parquet"):
            grouped[(row["symbol"], row["trade_date"])].append(row)

    keep: dict[tuple[str, Any], bool] = {}
    quarantined, deferred = [], []
    for key, bars in grouped.items():
        bars.sort(key=lambda row: row["timestamp"])
        if key[1] > last_reference_date:
            # No approved daily bar exists yet, so agreement cannot be established.
            keep[key] = False
            deferred.append({
                "symbol": key[0], "trade_date": key[1].isoformat(), "bars": len(bars),
                "reason": "BEYOND_REFERENCE_WINDOW",
                "detail": f"reference master ends {last_reference_date.isoformat()}",
            })
            continue
        want = reference[key]
        rolled = {
            "open": bars[0]["open"], "high": max(b["high"] for b in bars),
            "low": min(b["low"] for b in bars), "close": bars[-1]["close"],
        }
        diffs = {
            field: {"itick_30m": str(rolled[field]), "v1_1_reference": str(want[field]),
                    "absolute_difference": str(abs(rolled[field] - want[field]))}
            for field in FIELDS if abs(rolled[field] - want[field]) > TOLERANCE
        }
        keep[key] = not diffs
        if diffs:
            quarantined.append({
                "symbol": key[0], "trade_date": key[1].isoformat(), "bars": len(bars),
                "reason": "ROLLUP_DISAGREES_WITH_V1_1",
                "fields": sorted(diffs), "evidence": diffs,
                "resolution": "drop_whole_day_no_value_rewritten",
            })
    quarantined.sort(key=lambda item: (item["trade_date"], item["symbol"]))
    deferred.sort(key=lambda item: (item["trade_date"], item["symbol"]))
    return keep, quarantined, deferred


def build(daily_path: Path, source_dir: Path, output_dir: Path, *, dataset_version: str) -> dict[str, Any]:
    keep, quarantined, deferred = classify(daily_path, source_dir)
    output_dir.mkdir(parents=True, exist_ok=False)

    kept_rows = {}
    for symbol in SYMBOLS:
        table = parquet.read_table(source_dir / f"{symbol}.parquet")
        mask = [
            keep.get((s, d), False)
            for s, d in zip(table["symbol"].to_pylist(), table["trade_date"].to_pylist(), strict=True)
        ]
        filtered = table.filter(pa.array(mask))
        parquet.write_table(filtered, output_dir / f"{symbol}.parquet")
        kept_rows[symbol] = filtered.num_rows

    def dump(name: str, payload: Any) -> None:
        (output_dir / name).write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    (output_dir / "quarantine_vs_reference.jsonl").write_text(
        "".join(json.dumps(item, ensure_ascii=False) + "\n" for item in quarantined + deferred),
        encoding="utf-8",
    )
    source_manifest = json.loads((source_dir / "manifest.json").read_text(encoding="utf-8"))
    manifest = {
        "status": "REFERENCE_CONSISTENT_PROTOTYPE",
        "dataset_version": dataset_version,
        "interval": "30m",
        "created_at": datetime.now(UTC).isoformat(),
        "derived_from": source_manifest["dataset_version"],
        "reference_dataset": "master-prices-v1-1",
        "policy": "Days whose 30m rollup disagrees with the reference are dropped whole. No observed value is ever rewritten.",
        "rows": {**kept_rows, "total": sum(kept_rows.values())},
        "dropped_symbol_days": {
            "disagreed_with_reference": len(quarantined),
            "beyond_reference_window": len(deferred),
        },
        "raw_run": source_manifest["raw_run"],
        "source_gate": source_manifest["source_gate"],
        "warnings": source_manifest["warnings"] + [
            "Agreement with the daily master is not independent 30m verification; the source gate stays deferred.",
            "Dropped days are gaps, not zeros. Do not forward-fill across them.",
        ],
        "licence": source_manifest["licence"],
        "redistribution": source_manifest["redistribution"],
    }
    dump("manifest.json", manifest)
    checksums = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(output_dir.iterdir())}
    dump("checksums.json", checksums)
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--daily-parquet", type=Path,
                        default=Path("data/final_data/master-prices-v1-1/master_prices_v1_1.parquet"))
    parser.add_argument("--source-dir", type=Path, default=Path("data/final_data/master-prices-30m-v1"))
    parser.add_argument("--output-root", type=Path, default=Path("data/final_data"))
    parser.add_argument("--dataset-version", default="master-prices-30m-v1-1")
    args = parser.parse_args()
    manifest = build(args.daily_parquet, args.source_dir, args.output_root / args.dataset_version,
                     dataset_version=args.dataset_version)
    print(json.dumps(manifest, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
