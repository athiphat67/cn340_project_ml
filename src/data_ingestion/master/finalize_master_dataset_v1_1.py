"""Finalize the SETSMART-authoritative Master Dataset V1.1 release.

Data Phase 10 of the V1.1 plan. V1's finalizer stays untouched because V1.1 adds
gates it never had: source precedence across the seam, official calendar continuity,
the Task 1 label gate, the supplementary statistics table and the V1 comparison.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import platform
import re
import subprocess
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as parquet
import yaml

from .build_master_dataset import (
    FORBIDDEN_FIELDS,
    MASTER_FILENAME,
    REQUIRED_FIELDS,
    SYMBOLS,
    json_bytes,
    load_json,
    load_jsonl,
)
from ..common.artifact_io import write_new
from .merge_sources import SETSMART_SOURCE, YAHOO_SOURCE


FINAL_PREFIX = "master_prices_v1_1"
FINAL_FILENAME = f"{FINAL_PREFIX}.parquet"
STATISTICS_FILENAME = f"{FINAL_PREFIX}_statistics.parquet"
REPORT_FILENAME = "FINAL_REPORT_V1_1.md"
DIFF_FILENAME = "v1_vs_v1_1_diff.json"
LICENCE = "personal_use_only"
BLIND_TEST_START = date(2026, 9, 26)
COMPARED_VALUE_FIELDS = ("open", "high", "low", "close", "volume")
# Official SET equity tick sizes by price band; the upper bound is exclusive.
SET_TICK_SIZES = (
    (Decimal("2"), Decimal("0.01")),
    (Decimal("5"), Decimal("0.02")),
    (Decimal("10"), Decimal("0.05")),
    (Decimal("25"), Decimal("0.10")),
    (Decimal("100"), Decimal("0.25")),
    (Decimal("200"), Decimal("0.50")),
    (Decimal("400"), Decimal("1.00")),
    (None, Decimal("2.00")),
)


@dataclass(frozen=True)
class ReleaseNames:
    """Artifact names derived from an immutable master-dataset version."""

    version: str
    prefix: str
    dataset: str
    statistics: str
    report: str
    diff: str


def release_names(dataset_version: str) -> ReleaseNames:
    """Return stable artifact names without hard-coding V1.1 into new releases."""
    match = re.fullmatch(r"master-prices-v(\d+)-(\d+)", dataset_version)
    if match is None:
        raise ValueError(
            "dataset_version must match master-prices-v<major>-<minor>"
        )
    major, minor = match.groups()
    prefix = f"master_prices_v{major}_{minor}"
    if (major, minor) == ("1", "1"):
        diff = DIFF_FILENAME
    else:
        previous_minor = int(minor) - 1
        previous = f"v{major}_{previous_minor}" if previous_minor >= 0 else "baseline"
        diff = f"{previous}_vs_v{major}_{minor}_diff.json"
    return ReleaseNames(
        version=dataset_version,
        prefix=prefix,
        dataset=f"{prefix}.parquet",
        statistics=f"{prefix}_statistics.parquet",
        report=f"FINAL_REPORT_V{major}_{minor}.md",
        diff=diff,
    )


def default_supersedes(dataset_version: str) -> str:
    """Return the immediately preceding immutable release identifier."""
    if dataset_version == "master-prices-v1-1":
        return "master-prices-v1"
    names = release_names(dataset_version)
    major, minor = (int(value) for value in names.version.rsplit("v", 1)[1].split("-"))
    if minor == 0:
        raise ValueError("A v<major>-0 release requires an explicit --supersedes value")
    return f"master-prices-v{major}-{minor - 1}"


def file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def set_tick_size(price: Decimal) -> Decimal:
    for upper_bound, tick in SET_TICK_SIZES:
        if upper_bound is None or price < upper_bound:
            return tick
    raise ValueError(f"No SET tick size covers price {price}")


def tick_index(price: Decimal) -> Decimal:
    """Return raw_close / official tick size without rounding the price."""
    return price / set_tick_size(price)


def dataset_is_untracked(output_root: Path) -> bool:
    """Confirm git does not track generated data, so the licence is not breached."""
    try:
        tracked = subprocess.run(
            ["git", "ls-files", "--", str(output_root)],
            capture_output=True,
            text=True,
            check=True,
        )
    except (OSError, subprocess.CalledProcessError):
        return False
    return not tracked.stdout.strip()


def acceptance_gates(
    table: pa.Table,
    *,
    expected_rows: int,
    seam: date,
    window_end: date,
    calendar: set[date],
    reproducibility: dict[str, Any],
    parquet_sha256: str,
    licence_untracked: bool,
) -> dict[str, Any]:
    """Run the fourteen V1.1 acceptance gates against the serialized final table."""
    rows = table.to_pylist()
    symbol_counts = {
        symbol: sum(row["symbol"] == symbol for row in rows) for symbol in SYMBOLS
    }
    keys = [(row["symbol"], row["interval"], row["trade_date"]) for row in rows]
    declared_non_null = [
        name for name in table.column_names if not table.schema.field(name).nullable
    ]
    null_counts = {
        name: table[name].null_count
        for name in declared_non_null
        if table[name].null_count
    }

    ohlc_violations = [
        row["trade_date"].isoformat()
        for row in rows
        if row["low"] > min(row["open"], row["close"])
        or row["high"] < max(row["open"], row["close"])
    ]
    non_positive = [
        row["trade_date"].isoformat()
        for row in rows
        if min(row["open"], row["high"], row["low"], row["close"]) <= 0
    ]
    wrong_source = [
        f"{row['symbol']}:{row['trade_date'].isoformat()}:{row['source']}"
        for row in rows
        if row["trade_date"] >= seam and row["source"] != SETSMART_SOURCE
    ]
    late_backfill = [
        f"{row['symbol']}:{row['trade_date'].isoformat()}"
        for row in rows
        if row["source"] == YAHOO_SOURCE and row["trade_date"] >= seam
    ]
    seam_breaks = []
    for symbol in SYMBOLS:
        symbol_rows = sorted(
            (row for row in rows if row["symbol"] == symbol),
            key=lambda row: row["trade_date"],
        )
        latest_backfill = max(
            (row["trade_date"] for row in symbol_rows if row["source"] == YAHOO_SOURCE),
            default=None,
        )
        earliest_canonical = min(
            (
                row["trade_date"]
                for row in symbol_rows
                if row["source"] == SETSMART_SOURCE
            ),
            default=None,
        )
        if latest_backfill is None or earliest_canonical is None:
            seam_breaks.append(f"{symbol}: one side of the seam is empty")
        elif not latest_backfill < seam <= earliest_canonical:
            seam_breaks.append(
                f"{symbol}: {latest_backfill.isoformat()} -> {earliest_canonical.isoformat()}"
            )

    expected_sessions = {day for day in calendar if seam <= day <= window_end}
    missing_sessions = {
        symbol: sorted(
            day.isoformat()
            for day in expected_sessions
            - {
                row["trade_date"]
                for row in rows
                if row["symbol"] == symbol and row["trade_date"] >= seam
            }
        )
        for symbol in SYMBOLS
    }
    missing_session_count = sum(len(days) for days in missing_sessions.values())

    stale_retrieval = [
        f"{row['symbol']}:{row['trade_date'].isoformat()}"
        for row in rows
        if row["retrieved_at"].date() <= row["trade_date"]
    ]
    after_window = [
        row["trade_date"].isoformat() for row in rows if row["trade_date"] > window_end
    ]
    blind_test_rows = [
        row["trade_date"].isoformat()
        for row in rows
        if row["trade_date"] >= BLIND_TEST_START
    ]

    non_integer_ticks = []
    label_counts = {"even": 0, "odd": 0}
    for row in rows:
        index = tick_index(row["close"])
        if index != index.to_integral_value():
            non_integer_ticks.append(
                f"{row['symbol']}:{row['trade_date'].isoformat()}:{row['close']}"
            )
            continue
        label_counts["even" if int(index) % 2 == 0 else "odd"] += 1

    gates = {
        "1_row_count": len(rows) == expected_rows,
        "2_symbol_counts_equal": len(set(symbol_counts.values())) == 1,
        "3_primary_key_unique": len(keys) == len(set(keys)),
        "4_declared_non_null": not null_counts,
        "5_ohlc_logic": not ohlc_violations,
        "6_positive_prices": not non_positive,
        "7_source_precedence": not wrong_source,
        "8_seam_contiguous": not late_backfill and not seam_breaks,
        "9_calendar_continuity": missing_session_count == 0,
        "10_point_in_time": not stale_retrieval and not after_window,
        "11_no_blind_test_leakage": not blind_test_rows,
        "12_task1_label": not non_integer_ticks and all(label_counts.values()),
        "13_deterministic_checksum": (
            reproducibility["status"] == "PASS"
            and reproducibility["canonical_sha256"] == reproducibility["rebuilt_sha256"]
        ),
        "14_licence_recorded_and_untracked": licence_untracked,
    }
    return {
        "status": "PASS" if all(gates.values()) else "FAIL",
        "gates": gates,
        "expected_rows": expected_rows,
        "rows": len(rows),
        "symbol_counts": symbol_counts,
        "duplicate_primary_keys": len(keys) - len(set(keys)),
        "declared_non_null_columns": declared_non_null,
        "null_counts": null_counts,
        "ohlc_violations": ohlc_violations,
        "non_positive_price_rows": non_positive,
        "source_precedence_violations": wrong_source,
        "seam": seam.isoformat(),
        "seam_breaks": seam_breaks,
        "backfill_rows_after_seam": late_backfill,
        "expected_sessions_on_or_after_seam": len(expected_sessions),
        "missing_sessions": missing_sessions,
        "stale_retrieval_rows": stale_retrieval,
        "rows_after_observation_window": after_window,
        "blind_test_rows": blind_test_rows,
        "non_integer_tick_rows": non_integer_ticks,
        "task1_label_counts": label_counts,
        "final_sha256": parquet_sha256,
        "forbidden_columns": [
            name
            for name in (*FORBIDDEN_FIELDS, "adjusted_close")
            if name in table.column_names
        ],
        "missing_required_columns": [
            name for name in REQUIRED_FIELDS if name not in table.column_names
        ],
    }


def compare_with_baseline(baseline_path: Path, table: pa.Table) -> dict[str, Any]:
    """Explain every row V1.1 adds, drops or changes against the approved V1."""
    baseline = {
        (row["symbol"], row["trade_date"]): row
        for row in parquet.read_table(baseline_path).to_pylist()
    }
    current = {(row["symbol"], row["trade_date"]): row for row in table.to_pylist()}

    added = sorted(set(current) - set(baseline))
    removed = sorted(set(baseline) - set(current))
    changed = []
    for key in sorted(set(baseline) & set(current)):
        before, after = baseline[key], current[key]
        fields = {
            field: {"v1": str(before[field]), "v1_1": str(after[field])}
            for field in COMPARED_VALUE_FIELDS
            if before[field] != after[field]
        }
        if fields or before["source"] != after["source"]:
            changed.append(
                {
                    "symbol": key[0],
                    "trade_date": key[1].isoformat(),
                    "source": {"v1": before["source"], "v1_1": after["source"]},
                    "fields": fields,
                    "task1_label_changed": (
                        int(tick_index(before["close"])) % 2
                        != int(tick_index(after["close"])) % 2
                        if fields.get("close")
                        else False
                    ),
                }
            )
    value_changed = [item for item in changed if item["fields"]]
    label_changed = [item for item in changed if item["task1_label_changed"]]
    return {
        "baseline": str(baseline_path),
        "baseline_rows": len(baseline),
        "current_rows": len(current),
        "added_rows": len(added),
        "removed_rows": len(removed),
        "rows_with_changed_values": len(value_changed),
        "rows_with_changed_task1_label": len(label_changed),
        "added": [
            {"symbol": symbol, "trade_date": day.isoformat()} for symbol, day in added
        ],
        "removed": [
            {
                "symbol": symbol,
                "trade_date": day.isoformat(),
                "reason": "not an official SET trading day, or outside the observation window",
            }
            for symbol, day in removed
        ],
        "changed": changed,
        "task1_label_changes": label_changed,
    }


def split_sizes(table: pa.Table, config: dict[str, Any]) -> dict[str, Any]:
    """Report split sizes so V1 and V1.1 metrics are never compared blind."""
    splits = ((config.get("data") or {}).get("evaluation_splits") or {})
    rows = table.to_pylist()
    sizes: dict[str, Any] = {}
    for name, bounds in splits.items():
        start = date.fromisoformat(bounds["start_date"])
        end = (
            date.fromisoformat(bounds["end_date_exclusive"])
            if bounds.get("end_date_exclusive")
            else None
        )
        selected = [
            row
            for row in rows
            if row["trade_date"] >= start and (end is None or row["trade_date"] < end)
        ]
        sizes[name] = {
            "start_date": bounds["start_date"],
            "end_date_exclusive": bounds.get("end_date_exclusive"),
            "rows": len(selected),
            "symbol_counts": {
                symbol: sum(row["symbol"] == symbol for row in selected)
                for symbol in SYMBOLS
            },
        }
    return sizes


def report_markdown(
    *,
    manifest: dict[str, Any],
    coverage: dict[str, Any],
    quality: dict[str, Any],
    diff: dict[str, Any],
    splits: dict[str, Any],
    names: ReleaseNames | None = None,
) -> bytes:
    names = names or release_names(str(manifest["dataset_version"]))
    display_version = names.version.removeprefix("master-prices-").upper().replace("-", ".")
    lines = [
        f"# Master Dataset {display_version} — Final Report",
        "",
        f"- Dataset version: `{manifest['dataset_version']}`",
        f"- Dataset: `{names.dataset}` (`{manifest['output_sha256']}`)",
        f"- Supplementary table: `{names.statistics}`",
        f"- Approved by {manifest['approved_by']} at {manifest['approved_at']}",
        f"- Licence: **{manifest['licence']}** — do not publish or redistribute vendor data",
        "",
        "## Coverage",
        "",
        "| Symbol | Rows | Start | End | Backfill | Authoritative | Continuity |",
        "|---|---|---|---|---|---|---|",
    ]
    for symbol, item in coverage.items():
        lines.append(
            f"| {symbol} | {item['rows']} | {item['start_date']} | {item['end_date']} "
            f"| {item['rows_by_source'][YAHOO_SOURCE]} | {item['rows_by_source'][SETSMART_SOURCE]} "
            f"| {item['continuity_guarantee']} |"
        )
    lines += [
        "",
        "## Acceptance gates",
        "",
        "| Gate | Result |",
        "|---|---|",
    ]
    for gate, passed in quality["gates"].items():
        lines.append(f"| {gate} | {'PASS' if passed else 'FAIL'} |")
    lines += [
        "",
        f"## What changed against {manifest['supersedes']}",
        "",
        f"- Rows added: **{diff['added_rows']}**",
        f"- Rows removed: **{diff['removed_rows']}**",
        f"- Rows with changed values: **{diff['rows_with_changed_values']}**",
        f"- Rows whose Task 1 label changed: **{diff['rows_with_changed_task1_label']}**",
        "",
        "Task 1, 2 and 3 must recompute every target from this release. Metrics from",
        "different dataset releases are not directly comparable when split sizes differ.",
        "",
        "## Split sizes",
        "",
        "| Split | Rows | KBANK | ADVANC |",
        "|---|---|---|---|",
    ]
    for name, item in splits.items():
        lines.append(
            f"| {name} | {item['rows']} | {item['symbol_counts']['KBANK']} "
            f"| {item['symbol_counts']['ADVANC']} |"
        )
    lines += [
        "",
        "## Accepted limitations",
        "",
        *[f"- {item}" for item in manifest["accepted_limitations"]],
        "",
    ]
    return ("\n".join(lines) + "\n").encode("utf-8")


def finalize_master_dataset_v1_1(
    draft_dir: Path,
    *,
    acceptance_dir: Path,
    release_evidence_dir: Path,
    merge_dir: Path,
    setsmart_validation_dir: Path,
    baseline_path: Path,
    config_paths: list[Path],
    output_root: Path,
    dataset_version: str,
    expected_rows: int,
    approved_by: str,
    approved_at: str,
    code_version: str,
    supersedes: str | None = None,
) -> tuple[Path, dict[str, Any]]:
    """Create one immutable versioned release from passing Phase 7-9 evidence."""
    names = release_names(dataset_version)
    if supersedes is None:
        supersedes = default_supersedes(dataset_version)
    draft_manifest = load_json(draft_dir / "master_prices_v1_draft.manifest.json")
    draft_quality = load_json(draft_dir / "master_prices_v1_draft.quality.json")
    acceptance = load_json(acceptance_dir / "point_in_time_acceptance_report.json")
    leakage = load_json(acceptance_dir / "leakage_risk_checklist.json")
    release_manifest = load_json(release_evidence_dir / "release_manifest.json")
    reproducibility = load_json(release_evidence_dir / "reproducibility_report.json")
    merge_manifest = load_json(merge_dir / "transformation_manifest.json")
    seam_report = load_json(merge_dir / "seam_report.json")
    overlap = load_json(merge_dir / "overlap_comparison.json")
    calendar_evidence = load_json(setsmart_validation_dir / "trading_calendar.json")

    if draft_manifest["validation_status"] != "PASS" or draft_quality["status"] != "PASS":
        raise ValueError(f"Final {dataset_version} requires passing draft validation evidence")
    if (
        acceptance["status"] == "FAIL"
        or not all(acceptance["checks"].values())
        or leakage["status"] != "PASS"
    ):
        raise ValueError(f"Final {dataset_version} requires passing acceptance evidence")
    if (
        release_manifest["status"] == "FAIL"
        or not all(release_manifest["checks"].values())
        or reproducibility["status"] != "PASS"
    ):
        raise ValueError(f"Final {dataset_version} requires passing reproducibility evidence")
    if merge_manifest["post_validation_status"] != "PASS":
        raise ValueError(f"Final {dataset_version} requires a merged release that passed Phase 8")
    if not (approved_by and approved_at and code_version and config_paths):
        raise ValueError("Approval, code version and config paths are required")

    draft_path = draft_dir / MASTER_FILENAME
    if reproducibility["canonical_sha256"] != file_sha256(draft_path):
        raise ValueError("Reproducibility evidence does not match the draft Parquet")

    draft_table = parquet.read_table(draft_path)
    final_table = draft_table.select(
        [name for name in draft_table.column_names if name != "adjusted_close"]
    )
    buffer = io.BytesIO()
    parquet.write_table(final_table, buffer, compression="zstd")
    parquet_bytes = buffer.getvalue()
    parquet_sha256 = hashlib.sha256(parquet_bytes).hexdigest()

    statistics_tables = [
        parquet.read_table(merge_dir / f"{symbol}_statistics.parquet")
        for symbol in SYMBOLS
    ]
    statistics_table = pa.concat_tables(statistics_tables).sort_by(
        [("symbol", "ascending"), ("trade_date", "ascending")]
    )
    statistics_buffer = io.BytesIO()
    parquet.write_table(statistics_table, statistics_buffer, compression="zstd")
    statistics_bytes = statistics_buffer.getvalue()

    seam = date.fromisoformat(seam_report["seam"])
    window_end = date.fromisoformat(seam_report["observation_window"]["end_date"])
    calendar = {date.fromisoformat(day) for day in calendar_evidence["dates"]}
    quality = acceptance_gates(
        final_table,
        expected_rows=expected_rows,
        seam=seam,
        window_end=window_end,
        calendar=calendar,
        reproducibility=reproducibility,
        parquet_sha256=parquet_sha256,
        licence_untracked=dataset_is_untracked(output_root),
    )
    if quality["status"] != "PASS":
        raise ValueError(
            f"Final {dataset_version} failed acceptance gates: "
            f"{[name for name, ok in quality['gates'].items() if not ok]}"
        )

    diff = compare_with_baseline(baseline_path, final_table)
    config = yaml.safe_load(config_paths[0].read_text(encoding="utf-8"))
    splits = split_sizes(final_table, config)

    output_dir = output_root / dataset_version
    output_dir.mkdir(parents=True, exist_ok=False)
    rows = final_table.to_pylist()
    coverage = {}
    lineage = {}
    for symbol in SYMBOLS:
        symbol_rows = [row for row in rows if row["symbol"] == symbol]
        coverage[symbol] = {
            "rows": len(symbol_rows),
            "start_date": min(row["trade_date"] for row in symbol_rows).isoformat(),
            "end_date": max(row["trade_date"] for row in symbol_rows).isoformat(),
            "rows_by_source": {
                source: sum(row["source"] == source for row in symbol_rows)
                for source in (YAHOO_SOURCE, SETSMART_SOURCE)
            },
            # Every official SET session from the seam onward is present, which V1
            # could not claim because it inferred the calendar from provider volume.
            "continuity_guarantee": True,
            "continuity_scope": f"{seam.isoformat()} onward",
            "calendar_source": {
                "on_or_after_seam": "set_official_via_setsmart_returned_trade_dates",
                "before_seam": "provider_inferred",
            },
            "overlap_evidence": overlap[symbol],
        }
        lineage[symbol] = {
            "source": sorted({row["source"] for row in symbol_rows}),
            "raw_files": sorted({row["raw_file"] for row in symbol_rows}),
            "raw_sha256": sorted({row["raw_sha256"] for row in symbol_rows}),
            "raw_record_ids": len({row["raw_record_id"] for row in symbol_rows}),
        }

    approval = {
        "status": "APPROVED",
        "dataset_version": dataset_version,
        "approved_by": approved_by,
        "approved_at": approved_at,
        "decision": (
            f"Release {dataset_version} with setsmart_eod authoritative from the seam and yahoo_chart "
            "backfill before it."
        ),
        "accepted_exceptions": [
            "The trading calendar before the seam stays provider-inferred; no official source covers it.",
            "adjusted_close is omitted from the main table; raw equals adjusted across this window.",
            "Supplementary SETSMART statistics live in a second table and are not model-ready targets.",
            f"Defer 30m data from {dataset_version}.",
        ],
    }
    reproduction = {
        "python": "3.11",
        "python_used_for_release": platform.python_version(),
        "install": "python -m pip install -r requirements.txt",
        "pipeline": [
            "python -m src.data_ingestion.daily.parse_setsmart_historical_trading --input <exports>",
            "python -m src.data_ingestion.daily.validate_setsmart_eod --run-manifest <setsmart-run-manifest>",
            "python -m src.data_ingestion.daily.normalize_setsmart_eod --run-manifest <setsmart-run-manifest> --validation-dir <validation>",
            "python -m src.data_ingestion.master.merge_sources --setsmart-dir <setsmart-normalized> --yahoo-dir <yahoo-normalized>",
            "python -m src.data_ingestion.daily.reconcile_phase6 --normalized-dir <merged> --merge-dir <merged> --setsmart-validation-dir <validation> --historical-trading-dir <historical-trading>",
            "python -m src.data_ingestion.master.build_master_dataset --normalized-dir <merged> --reconciliation-dir <reconciliation>",
            "python -m src.data_ingestion.master.point_in_time_acceptance --master-dir <draft> --replay-cutoff <cutoff>",
            "python -m src.data_ingestion.master.release_master_dataset --normalized-dir <merged> --canonical-master-dir <draft>",
            "python -m src.data_ingestion.master.finalize_master_dataset_v1_1 --draft-dir <draft> --merge-dir <merged>",
        ],
        "verify": "python -m unittest discover -s tests -v",
        "expected_rows": final_table.num_rows,
        "expected_sha256": parquet_sha256,
        "config_files": [str(path) for path in config_paths],
    }
    manifest = {
        "status": "PASS",
        "phase": "Data Phase 10 - Approved SETSMART-authoritative master dataset",
        "dataset_version": dataset_version,
        "contract_version": merge_manifest["contract_version"],
        "release_kind": "model_ready_final",
        "created_at": datetime.now(UTC).isoformat(),
        "approved_by": approved_by,
        "approved_at": approved_at,
        "python_version": platform.python_version(),
        "code_version": code_version,
        "supersedes": supersedes,
        "source_precedence": seam_report["source_precedence"],
        "seam": seam_report["seam"],
        "observation_window": seam_report["observation_window"],
        "canonical_price_basis": "raw_unadjusted",
        "adjusted_price_policy": (
            "adjustedPriceFlag N equals Y across the whole window, so raw prices need no adjustment"
        ),
        "calendar_policy": {
            "on_or_after_seam": "set_official_via_setsmart_returned_trade_dates",
            "before_seam": "provider_inferred",
        },
        "date_gap_policy": "no gap on or after the seam; no imputation or forward-fill anywhere",
        "zero_volume_policy": "retained as an observed no-trade fact; none occur in this release",
        "target_feature_or_split_columns_created": False,
        "licence": LICENCE,
        "redistribution": "prohibited_without_written_permission",
        "summary": {
            "output_rows": final_table.num_rows,
            "symbol_counts": quality["symbol_counts"],
            "rows_by_source": {
                source: sum(row["source"] == source for row in rows)
                for source in (YAHOO_SOURCE, SETSMART_SOURCE)
            },
            "statistics_rows": statistics_table.num_rows,
            "task1_label_counts": quality["task1_label_counts"],
            "split_sizes": splits,
        },
        "output_sha256": parquet_sha256,
        "statistics_sha256": hashlib.sha256(statistics_bytes).hexdigest(),
        "validation_status": quality["status"],
        "release_approved": True,
        "final_release_authorized": True,
        "accepted_limitations": [
            "Daily 1d only; 30m is deferred.",
            "The pre-seam calendar is provider-inferred and cannot be verified against an official source.",
            "retrieved_at is an audit timestamp, not proof of historical availability.",
            "Metrics from different dataset releases are not directly comparable when split sizes differ.",
            "SETSMART data is licensed for personal use; do not publish or redistribute it.",
        ],
        "outputs": [
            names.dataset,
            names.statistics,
            f"{names.prefix}.manifest.json",
            f"{names.prefix}.quality.json",
            f"{names.prefix}.coverage.json",
            f"{names.prefix}.lineage.json",
            f"{names.prefix}.exclusions.jsonl",
            f"{names.prefix}.checksums.json",
            f"{names.prefix}.reproduction.json",
            f"{names.prefix}.approval.json",
            names.diff,
            names.report,
        ],
    }

    write_new(output_dir / names.dataset, parquet_bytes)
    write_new(output_dir / names.statistics, statistics_bytes)
    write_new(output_dir / f"{names.prefix}.manifest.json", json_bytes(manifest))
    write_new(output_dir / f"{names.prefix}.quality.json", json_bytes(quality))
    write_new(output_dir / f"{names.prefix}.coverage.json", json_bytes(coverage))
    write_new(output_dir / f"{names.prefix}.lineage.json", json_bytes(lineage))
    write_new(
        output_dir / f"{names.prefix}.exclusions.jsonl",
        (merge_dir / "exclusions.jsonl").read_bytes(),
    )
    write_new(output_dir / f"{names.prefix}.approval.json", json_bytes(approval))
    write_new(output_dir / f"{names.prefix}.reproduction.json", json_bytes(reproduction))
    write_new(output_dir / names.diff, json_bytes(diff))
    write_new(
        output_dir / names.report,
        report_markdown(
            manifest=manifest,
            coverage=coverage,
            quality=quality,
            diff=diff,
            splits=splits,
            names=names,
        ),
    )

    input_paths = [
        draft_path,
        draft_dir / "master_prices_v1_draft.manifest.json",
        merge_dir / "transformation_manifest.json",
        merge_dir / "seam_report.json",
        merge_dir / "overlap_comparison.json",
        setsmart_validation_dir / "validation_report.json",
        setsmart_validation_dir / "flag_parity_report.json",
        acceptance_dir / "point_in_time_acceptance_report.json",
        release_evidence_dir / "release_manifest.json",
        release_evidence_dir / "reproducibility_report.json",
        baseline_path,
        *config_paths,
    ]
    checksums = {
        "scope": "Inputs and non-cyclic final payloads; manifest/report/checksum self-hashes are excluded.",
        "inputs": {str(path): file_sha256(path) for path in input_paths},
        "outputs": {
            path.name: file_sha256(path)
            for path in sorted(output_dir.iterdir())
            if path.name
            not in {
                f"{names.prefix}.manifest.json",
                f"{names.prefix}.checksums.json",
                names.report,
            }
        },
    }
    write_new(output_dir / f"{names.prefix}.checksums.json", json_bytes(checksums))
    return output_dir, manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--draft-dir", type=Path, required=True)
    parser.add_argument("--acceptance-dir", type=Path, required=True)
    parser.add_argument("--release-evidence-dir", type=Path, required=True)
    parser.add_argument("--merge-dir", type=Path, required=True)
    parser.add_argument("--setsmart-validation-dir", type=Path, required=True)
    parser.add_argument(
        "--baseline",
        type=Path,
        default=Path("data/final_data/master-prices-v1/master_prices_v1.parquet"),
    )
    parser.add_argument("--config", action="append", type=Path, required=True)
    parser.add_argument("--output-root", type=Path, default=Path("data/final_data"))
    parser.add_argument("--dataset-version", default="master-prices-v1-1")
    parser.add_argument("--expected-rows", type=int, required=True)
    parser.add_argument("--approved-by", required=True)
    parser.add_argument("--approved-at", required=True)
    parser.add_argument("--code-version", required=True)
    parser.add_argument("--supersedes")
    args = parser.parse_args()
    output_dir, manifest = finalize_master_dataset_v1_1(
        args.draft_dir,
        acceptance_dir=args.acceptance_dir,
        release_evidence_dir=args.release_evidence_dir,
        merge_dir=args.merge_dir,
        setsmart_validation_dir=args.setsmart_validation_dir,
        baseline_path=args.baseline,
        config_paths=args.config,
        output_root=args.output_root,
        dataset_version=args.dataset_version,
        expected_rows=args.expected_rows,
        approved_by=args.approved_by,
        approved_at=args.approved_at,
        code_version=args.code_version,
        supersedes=args.supersedes,
    )
    print(output_dir)
    print(json.dumps(manifest, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
