"""Cut a clean 30-minute SET index release in the master-prices-30m-v1-1 layout.

The stock release drops trade dates whose 30m rollup disagrees with the approved
daily master. No daily index master exists in this repository, so that gate has no
counterpart here and is not faked: index rows are never dropped for value
disagreement, and no observed value is ever rewritten. What can be checked is
reported instead -- whether the index bar grid matches the price release bar grid
on the same trade dates, and which reference prediction dates the index covers.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from collections import defaultdict
from datetime import UTC, date, datetime, time
from pathlib import Path
from typing import Any

import pyarrow.parquet as parquet

from .normalize_itick_30m import normalize_run


REFERENCE_SYMBOLS = ("KBANK", "ADVANC")
CUTOFF = time(15, 45)
ANCHOR_BAR_END = "15:30"


def _rows(path: Path) -> list[dict[str, Any]]:
    table = parquet.read_table(path)
    columns = {name: table[name].to_pylist() for name in table.column_names}
    return [{name: values[i] for name, values in columns.items()} for i in range(table.num_rows)]


def _bar_grid(rows: list[dict[str, Any]]) -> dict[date, tuple[str, ...]]:
    """Bar-end clock times per trade date, restricted to the pre-cutoff window."""
    grid: dict[date, list[str]] = defaultdict(list)
    for row in rows:
        if row["bar_end"].timetz().replace(tzinfo=None) <= CUTOFF:
            grid[row["trade_date"]].append(row["bar_end"].strftime("%H:%M"))
    return {day: tuple(sorted(times)) for day, times in grid.items()}


def reference_grid(reference_dir: Path) -> tuple[dict[date, tuple[str, ...]], set[date]]:
    """Union bar grid of the price release; a date counts when any symbol has it."""
    union: dict[date, set[str]] = defaultdict(set)
    for symbol in REFERENCE_SYMBOLS:
        for day, times in _bar_grid(_rows(reference_dir / f"{symbol}.parquet")).items():
            union[day].update(times)
    grid = {day: tuple(sorted(times)) for day, times in union.items()}
    return grid, set(grid)


def compare(index_rows: list[dict[str, Any]], ref_grid: dict[date, tuple[str, ...]],
            symbol: str) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    index_grid = _bar_grid(index_rows)
    ref_dates, index_dates = set(ref_grid), set(index_grid)
    findings: list[dict[str, Any]] = []

    for day in sorted(ref_dates - index_dates):
        findings.append({"symbol": symbol, "trade_date": day.isoformat(),
                         "reason": "REFERENCE_DATE_NOT_COVERED_BY_INDEX",
                         "resolution": "gap_not_filled"})
    for day in sorted(index_dates - ref_dates):
        findings.append({"symbol": symbol, "trade_date": day.isoformat(),
                         "bars": len(index_grid[day]),
                         "reason": "INDEX_DATE_BEYOND_REFERENCE_DATES",
                         "resolution": "kept_as_causal_context_not_a_sample"})
    identical = superset = missing_bars = anchor_present = 0
    for day in sorted(ref_dates & index_dates):
        index_bars, reference_bars = set(index_grid[day]), set(ref_grid[day])
        anchor_present += ANCHOR_BAR_END in index_bars
        if index_bars == reference_bars:
            identical += 1
            continue
        absent = reference_bars - index_bars
        if absent:
            missing_bars += 1
        else:
            superset += 1
        findings.append({
            "symbol": symbol, "trade_date": day.isoformat(),
            "reason": ("INDEX_MISSING_REFERENCE_BARS" if absent
                       else "INDEX_GRID_IS_SUPERSET_OF_REFERENCE"),
            "evidence": {"index_only": sorted(index_bars - reference_bars),
                         "reference_only": sorted(absent),
                         "index_bar_ends": list(index_grid[day]),
                         "reference_bar_ends": list(ref_grid[day])},
            "resolution": "reported_not_dropped_no_value_rewritten"})

    covered = len(ref_dates & index_dates)
    summary = {
        "rows": len(index_rows),
        "trade_dates": len(index_dates),
        "reference_dates_covered": covered,
        "reference_dates_missing": len(ref_dates - index_dates),
        "dates_beyond_reference": len(index_dates - ref_dates),
        # A superset grid is benign: the index keeps a lunch-boundary bar that thin
        # single stocks often lack. Only a missing bar can break a joined feature.
        "pre_cutoff_grid_identical_days": identical,
        "pre_cutoff_grid_superset_days": superset,
        "pre_cutoff_grid_missing_bar_days": missing_bars,
        "anchor_bar_15_30_present_days": anchor_present,
        "anchor_bar_15_30_coverage": round(anchor_present / covered, 6) if covered else None,
        "zero_volume_rows": sum(int(row["volume"] == 0) for row in index_rows),
    }
    return summary, findings


def build(raw_run: Path, processed_root: Path, reference_dir: Path, output_dir: Path,
          *, dataset_version: str) -> dict[str, Any]:
    processed_dir, report = normalize_run(raw_run, processed_root)
    output_dir.mkdir(parents=True, exist_ok=False)

    ref_grid, ref_dates = reference_grid(reference_dir)
    symbols = sorted(report["symbols"])
    summaries, findings, kept_rows = {}, [], {}
    for symbol in symbols:
        source = processed_dir / f"{symbol}.parquet"
        rows = _rows(source)
        summary, symbol_findings = compare(rows, ref_grid, symbol)
        parquet.write_table(parquet.read_table(source), output_dir / f"{symbol}.parquet",
                            compression="zstd")
        summaries[symbol] = summary
        findings.extend(symbol_findings)
        kept_rows[symbol] = summary["rows"]

    findings.sort(key=lambda item: (item["trade_date"], item["symbol"], item["reason"]))
    (output_dir / "coverage_vs_reference.jsonl").write_text(
        "".join(json.dumps(item, ensure_ascii=False) + "\n" for item in findings), encoding="utf-8")

    reference_manifest = json.loads((reference_dir / "manifest.json").read_text(encoding="utf-8"))
    manifest = {
        "status": "PROTOTYPE_NO_VALUE_REFERENCE_AVAILABLE",
        "dataset_version": dataset_version,
        "interval": "30m",
        "created_at": datetime.now(UTC).isoformat(),
        "source": "itick",
        "instrument_type": "index",
        "reference_dataset": reference_manifest["dataset_version"],
        "policy": (
            "No daily index master exists in this repository, so the rollup-agreement gate "
            "used by the price release has no counterpart and is not simulated. Rows are "
            "never dropped for value disagreement and no observed value is ever rewritten. "
            "Bar-grid alignment against the reference release is reported instead."
        ),
        "rows": {**kept_rows, "total": sum(kept_rows.values())},
        "coverage_vs_reference": summaries,
        "raw_run": str(raw_run),
        "retrieved_at": report["retrieved_at"],
        "canonical_timezone": report["canonical_timezone"],
        "clean_start_date": report["clean_start_date"],
        "source_gate": "prototype_only_30m_deferred",
        "warnings": [
            "SET holiday, bar-label and independent 30m reconciliation gates are deferred.",
            "Agreement with the price release bar grid is not independent index verification; "
            "the source gate stays deferred.",
            "volume and turnover_value are structurally 0 for an index. They carry no "
            "information and must never be used as features.",
            "Bar 16:30 closes after the 15:45 cutoff and must never be used as a feature.",
            "Dates the index does not cover are gaps, not zeros. Do not forward-fill across them.",
            "The quarantine reason PRE_2025_04_28_VOLUME_ANOMALY is inherited from the stock "
            "normalizer. For an index it means only 'before the clean-start window'.",
            "Sample selection of the reference release was decided with post-cutoff bars (R2). "
            "Aligning to its dates inherits that bias and does not add a new one.",
        ],
        "licence": "personal_use_only",
        "redistribution": "prohibited_without_written_permission",
    }
    (output_dir / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    checksums = {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                 for p in sorted(output_dir.iterdir())}
    (output_dir / "checksums.json").write_text(
        json.dumps(checksums, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw-run", type=Path, required=True)
    parser.add_argument("--processed-root", type=Path, default=Path("data/processed/itick_index"))
    parser.add_argument("--reference-dir", type=Path,
                        default=Path("data/final_data/master-prices-30m-v1-1"))
    parser.add_argument("--output-root", type=Path, default=Path("data/final_data"))
    parser.add_argument("--dataset-version", default="master-index-30m-v1")
    args = parser.parse_args()
    manifest = build(args.raw_run, args.processed_root, args.reference_dir,
                     args.output_root / args.dataset_version,
                     dataset_version=args.dataset_version)
    print(json.dumps(manifest, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
