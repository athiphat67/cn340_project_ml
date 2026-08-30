"""Finalize the approved exclusion-based Master Dataset V1 release."""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import platform
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as parquet

from .build_master_dataset import (
    FORBIDDEN_FIELDS,
    MASTER_FILENAME,
    REQUIRED_FIELDS,
    SYMBOLS,
    json_bytes,
    load_json,
    load_jsonl,
)
from .data_paths import PROCESSED_MASTER
from .fetch_and_compare import write_new


FINAL_FILENAME = "master_prices_v1.parquet"
FINAL_PREFIX = "master_prices_v1"
FINAL_FORBIDDEN_FIELDS = (*FORBIDDEN_FIELDS, "adjusted_close")


def file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def validate_final(table: pa.Table) -> dict[str, Any]:
    missing_columns = [name for name in REQUIRED_FIELDS if name not in table.column_names]
    forbidden_columns = [
        name for name in FINAL_FORBIDDEN_FIELDS if name in table.column_names
    ]
    rows = table.to_pylist()
    keys = [(row["symbol"], row["interval"], row["trade_date"]) for row in rows]
    sorted_keys = sorted(keys, key=lambda key: (key[0], key[1], key[2]))
    required_nulls = {
        name: table[name].null_count
        for name in REQUIRED_FIELDS
        if name in table.column_names and table[name].null_count
    }
    checks = {
        "required_columns": not missing_columns,
        "allowed_symbols": set(table["symbol"].to_pylist()) == set(SYMBOLS),
        "daily_interval_only": set(table["interval"].to_pylist()) == {"1d"},
        "primary_key_unique": len(keys) == len(set(keys)),
        "deterministic_order": keys == sorted_keys,
        "required_fields_non_null": not required_nulls,
        "complete_rows_only": all(table["is_complete"].to_pylist()),
        "positive_volume_only": all(value > 0 for value in table["volume"].to_pylist()),
        "lineage_present": all(
            table[name].null_count == 0
            for name in ("raw_record_id", "raw_file", "raw_sha256")
        ),
        "no_downstream_columns": not any(
            name in table.column_names for name in FORBIDDEN_FIELDS
        ),
        "adjusted_close_removed": "adjusted_close" not in table.column_names,
        "no_forbidden_columns": not forbidden_columns,
    }
    return {
        "status": "PASS" if all(checks.values()) else "FAIL",
        "checks": checks,
        "missing_columns": missing_columns,
        "forbidden_columns": forbidden_columns,
        "required_nulls": required_nulls,
        "duplicate_primary_keys": len(keys) - len(set(keys)),
    }


def report_markdown(
    *,
    manifest: dict[str, Any],
    coverage: dict[str, Any],
    parquet_sha256: str,
    approved_by: str,
    approved_at: str,
) -> bytes:
    summary = manifest["summary"]
    lines = [
        "# Final Report — Master Dataset V1",
        "",
        f"สถานะ: **{manifest['status']} / APPROVED FINAL**",
        "",
        "## สิ่งที่ส่งมอบ",
        "",
        f"- Dataset: `{FINAL_FILENAME}`",
        f"- Version: `{manifest['dataset_version']}`",
        f"- จำนวนข้อมูล: {summary['output_rows']:,} แถว",
        f"- Symbols: KBANK {coverage['KBANK']['rows']:,} แถว; ADVANC {coverage['ADVANC']['rows']:,} แถว",
        f"- Coverage: {coverage['KBANK']['start_date']} ถึง {coverage['KBANK']['end_date']}",
        "- Grain: daily (`1d`), long format, raw unadjusted OHLCV",
        f"- Parquet SHA-256: `{parquet_sha256}`",
        "",
        "## การตัดข้อมูลและคุณภาพ",
        "",
        f"- Raw input เดิม: {summary['raw_input_rows']:,} แถว",
        f"- ตัด OHLC ผิดกฎจาก upstream quarantine: {summary['upstream_quarantined_ohlc_rows']:,} แถว",
        f"- ตัด zero-volume: {summary['excluded_zero_volume_rows']:,} แถว",
        f"- คงเหลือใน V1: {summary['output_rows']:,} แถว",
        "- ไม่มี imputation, forward-fill, feature, target หรือ split label",
        "- ตัด `adjusted_close` ออกจาก V1 เพราะ corporate-action verification ยังไม่ครบ",
        "- Schema, primary key, ordering, required fields, completeness, positive volume, lineage และ leakage checks ผ่าน",
        "",
        "## ข้อจำกัดที่ยอมรับ",
        "",
        "ข้อมูลมีช่องว่างตามรายการ exclusion และไม่รับประกันว่ามีแถวครบทุกวันซื้อขาย โดย V1 เลือกตัดแถวที่คุณภาพไม่ผ่านแทนการเติมหรือแก้ราคา ข้อมูลนี้ใช้ Yahoo historical daily เป็น primary source และใช้ SET ตรวจสอบเฉพาะช่วงซ้อนทับ 117 แถวต่อ symbol จึงเหมาะกับ coursework/private model development ไม่ใช่ production market feed",
        "",
        "- `30m` ยังไม่รวมใน V1",
        "- `retrieved_at` เป็นเวลา backfill/audit ไม่ใช่หลักฐานว่า historical row พร้อมใช้ ณ เวลานั้น",
        "- ห้ามเผยแพร่หรือ redistribute vendor data นอก private coursework repository",
        "- Downstream prediction เวลา 15:45 ต้องใช้เฉพาะ daily rows ที่ `trade_date` ก่อนวันทำนาย",
        "",
        "## การอนุมัติ",
        "",
        f"ผู้อนุมัติ: `{approved_by}`  ",
        f"วันที่อนุมัติ: `{approved_at}`  ",
        "นโยบายที่อนุมัติ: exclusion-based raw-price release และไม่นำ adjusted price ที่ยังไม่ verified เข้า V1",
        "",
        "## การตรวจย้อนหลัง",
        "",
        f"ใช้ `{FINAL_PREFIX}.manifest.json`, `{FINAL_PREFIX}.quality.json`, `{FINAL_PREFIX}.coverage.json`, `{FINAL_PREFIX}.lineage.json`, `{FINAL_PREFIX}.exclusions.jsonl`, `{FINAL_PREFIX}.checksums.json` และ `{FINAL_PREFIX}.reproduction.json` เพื่อตรวจ release นี้",
        "",
    ]
    return "\n".join(lines).encode("utf-8")


def finalize_master_dataset(
    draft_dir: Path,
    *,
    acceptance_dir: Path,
    release_evidence_dir: Path,
    config_paths: list[Path],
    output_root: Path,
    dataset_version: str,
    approved_by: str,
    approved_at: str,
    code_version: str,
) -> tuple[Path, dict[str, Any]]:
    """Create one immutable final release from passing Phase 7–9 evidence."""
    draft_manifest = load_json(draft_dir / "master_prices_v1_draft.manifest.json")
    draft_quality = load_json(draft_dir / "master_prices_v1_draft.quality.json")
    coverage = load_json(draft_dir / "master_prices_v1_draft.coverage.json")
    lineage = load_json(draft_dir / "master_prices_v1_draft.lineage.json")
    exclusions = load_jsonl(draft_dir / "exclusions.jsonl")
    acceptance = load_json(acceptance_dir / "point_in_time_acceptance_report.json")
    field_matrix = load_json(acceptance_dir / "fields_at_cutoff_matrix.json")
    leakage = load_json(acceptance_dir / "leakage_risk_checklist.json")
    release_manifest = load_json(release_evidence_dir / "release_manifest.json")
    reproducibility = load_json(release_evidence_dir / "reproducibility_report.json")

    if draft_manifest["validation_status"] != "PASS" or draft_quality["status"] != "PASS":
        raise ValueError("Final V1 requires passing draft validation evidence")
    if (
        acceptance["status"] == "FAIL"
        or not all(acceptance["checks"].values())
        or leakage["status"] != "PASS"
        or not all(leakage["checks"].values())
    ):
        raise ValueError("Final V1 requires passing acceptance evidence")
    if field_matrix["adjusted_close"]["status"] != "NOT_APPROVED":
        raise ValueError("Final V1 expects adjusted_close to remain unapproved")
    if (
        release_manifest["status"] == "FAIL"
        or not all(release_manifest["checks"].values())
        or reproducibility["status"] != "PASS"
        or not all(reproducibility["checks"].values())
    ):
        raise ValueError("Final V1 requires passing reproducibility evidence")
    if not approved_by or not approved_at or not code_version or not config_paths:
        raise ValueError("Approval, code version and config paths are required")

    draft_path = draft_dir / MASTER_FILENAME
    draft_sha256 = file_sha256(draft_path)
    if draft_manifest["output_sha256"] != draft_sha256:
        raise ValueError("Draft Parquet checksum does not match its manifest")
    if reproducibility["canonical_sha256"] != draft_sha256:
        raise ValueError("Reproducibility evidence does not match the draft Parquet")

    draft_table = parquet.read_table(draft_path)
    if "adjusted_close" not in draft_table.column_names:
        raise ValueError("Draft schema does not contain adjusted_close to remove")
    final_columns = [
        name for name in draft_table.column_names if name != "adjusted_close"
    ]
    final_table = draft_table.select(final_columns)
    quality = validate_final(final_table)
    if quality["status"] != "PASS":
        raise ValueError("Final dataset failed validation")
    if final_table.num_rows != draft_manifest["summary"]["output_rows"]:
        raise ValueError("Final row count differs from the accepted draft")
    if acceptance["summary"]["master_rows"] != final_table.num_rows:
        raise ValueError("Acceptance evidence row count differs from the final dataset")

    buffer = io.BytesIO()
    parquet.write_table(final_table, buffer, compression="zstd")
    parquet_bytes = buffer.getvalue()
    parquet_sha256 = hashlib.sha256(parquet_bytes).hexdigest()
    output_dir = output_root / dataset_version
    output_dir.mkdir(parents=True, exist_ok=False)

    symbol_counts = {
        symbol: final_table["symbol"].to_pylist().count(symbol) for symbol in SYMBOLS
    }
    final_coverage = {
        symbol: {
            **coverage[symbol],
            "rows": symbol_counts[symbol],
            "known_excluded_rows": coverage[symbol]["excluded_zero_volume_rows"],
            "continuity_guarantee": False,
        }
        for symbol in SYMBOLS
    }
    summary = {
        "raw_input_rows": (
            draft_manifest["summary"]["input_rows"]
            + draft_manifest["summary"]["upstream_quarantined_ohlc_rows"]
        ),
        "normalized_input_rows": draft_manifest["summary"]["input_rows"],
        "upstream_quarantined_ohlc_rows": draft_manifest["summary"][
            "upstream_quarantined_ohlc_rows"
        ],
        "excluded_zero_volume_rows": len(exclusions),
        "output_rows": final_table.num_rows,
        "symbol_counts": symbol_counts,
    }
    quality = {
        **quality,
        "summary": summary,
        "source_draft_validation_status": draft_quality["status"],
        "point_in_time_acceptance_status": acceptance["status"],
        "leakage_checklist_status": leakage["status"],
        "deterministic_draft_rebuild_status": reproducibility["status"],
        "row_accounting_balanced": (
            summary["raw_input_rows"]
            == summary["upstream_quarantined_ohlc_rows"]
            + summary["excluded_zero_volume_rows"]
            + summary["output_rows"]
        ),
    }
    if not quality["row_accounting_balanced"]:
        raise ValueError("Final row accounting does not balance")

    approval = {
        "status": "APPROVED",
        "dataset_version": dataset_version,
        "approved_by": approved_by,
        "approved_at": approved_at,
        "decision": "Release V1 using exclusions and raw unadjusted prices.",
        "accepted_exceptions": [
            f"Exclude {summary['upstream_quarantined_ohlc_rows']} upstream OHLC-invalid rows.",
            f"Exclude {summary['excluded_zero_volume_rows']} zero-volume rows and retain the exclusion ledger.",
            "Omit adjusted_close because corporate-action verification is incomplete.",
            "Accept documented date gaps; do not impute or forward-fill.",
            "Defer 30m data from V1.",
        ],
    }
    reproduction = {
        "python": "3.11",
        "python_used_for_release": platform.python_version(),
        "install": "python -m pip install -r requirements.txt",
        "draft_build_command": (
            "python -m src.data_ingestion.build_master_dataset "
            "--normalized-dir data/processed/daily/20260825T125500000000Z "
            "--reconciliation-dir data/processed/reports/reconciliation-20260825T130000000000Z "
            "--dataset-version <new-immutable-draft-version>"
        ),
        "finalize_command": (
            "python -m src.data_ingestion.finalize_master_dataset "
            f"--draft-dir {draft_dir} --acceptance-dir {acceptance_dir} "
            f"--release-evidence-dir {release_evidence_dir} "
            + " ".join(f"--config {path}" for path in config_paths)
            + " --output-root <empty-output-root> --dataset-version master-prices-v1 "
            f"--approved-by {approved_by} --approved-at {approved_at} "
            f"--code-version {code_version}"
        ),
        "verify": "python -m unittest discover -s tests -v",
        "expected_rows": final_table.num_rows,
        "expected_sha256": parquet_sha256,
        "config_files": [str(path) for path in config_paths],
    }
    manifest = {
        "status": "PASS",
        "phase": "Final V1 - Approved exclusion-based master dataset",
        "dataset_version": dataset_version,
        "release_kind": "model_ready_final",
        "created_at": datetime.now(UTC).isoformat(),
        "approved_by": approved_by,
        "approved_at": approved_at,
        "python_version": platform.python_version(),
        "code_version": code_version,
        "source_dataset_version": draft_manifest["dataset_version"],
        "source_precedence": draft_manifest["source_precedence"],
        "canonical_price_basis": "raw_unadjusted",
        "adjusted_close_policy": "omitted from final V1",
        "zero_volume_policy": "excluded with retained reason ledger",
        "date_gap_policy": "accepted and documented; no imputation or forward-fill",
        "target_feature_or_split_columns_created": False,
        "summary": summary,
        "output_sha256": parquet_sha256,
        "validation_status": quality["status"],
        "release_approved": True,
        "final_release_authorized": True,
        "accepted_limitations": [
            "Daily 1d only; 30m is deferred.",
            "Date continuity is not guaranteed after documented exclusions.",
            "retrieved_at is an audit timestamp, not historical availability proof.",
            "Private coursework use; do not redistribute vendor data.",
        ],
        "outputs": [
            FINAL_FILENAME,
            f"{FINAL_PREFIX}.manifest.json",
            f"{FINAL_PREFIX}.quality.json",
            f"{FINAL_PREFIX}.coverage.json",
            f"{FINAL_PREFIX}.lineage.json",
            f"{FINAL_PREFIX}.exclusions.jsonl",
            f"{FINAL_PREFIX}.checksums.json",
            f"{FINAL_PREFIX}.reproduction.json",
            f"{FINAL_PREFIX}.approval.json",
            "FINAL_REPORT_V1.md",
        ],
    }

    write_new(output_dir / FINAL_FILENAME, parquet_bytes)
    write_new(output_dir / f"{FINAL_PREFIX}.manifest.json", json_bytes(manifest))
    write_new(output_dir / f"{FINAL_PREFIX}.quality.json", json_bytes(quality))
    write_new(output_dir / f"{FINAL_PREFIX}.coverage.json", json_bytes(final_coverage))
    write_new(output_dir / f"{FINAL_PREFIX}.lineage.json", json_bytes(lineage))
    write_new(
        output_dir / f"{FINAL_PREFIX}.exclusions.jsonl",
        (draft_dir / "exclusions.jsonl").read_bytes(),
    )
    write_new(output_dir / f"{FINAL_PREFIX}.approval.json", json_bytes(approval))
    write_new(
        output_dir / f"{FINAL_PREFIX}.reproduction.json", json_bytes(reproduction)
    )

    input_paths = [
        draft_path,
        draft_dir / "master_prices_v1_draft.manifest.json",
        draft_dir / "master_prices_v1_draft.quality.json",
        draft_dir / "exclusions.jsonl",
        acceptance_dir / "point_in_time_acceptance_report.json",
        acceptance_dir / "leakage_risk_checklist.json",
        release_evidence_dir / "release_manifest.json",
        release_evidence_dir / "reproducibility_report.json",
        *config_paths,
    ]
    checksums = {
        "scope": "Inputs and non-cyclic final payloads; manifest/report/checksum file self-hashes are intentionally excluded.",
        "inputs": {str(path): file_sha256(path) for path in input_paths},
        "outputs": {
            path.name: file_sha256(path)
            for path in sorted(output_dir.iterdir())
            if path.name
            not in {
                f"{FINAL_PREFIX}.manifest.json",
                f"{FINAL_PREFIX}.checksums.json",
                "FINAL_REPORT_V1.md",
            }
        },
    }
    write_new(output_dir / f"{FINAL_PREFIX}.checksums.json", json_bytes(checksums))
    write_new(
        output_dir / "FINAL_REPORT_V1.md",
        report_markdown(
            manifest=manifest,
            coverage=final_coverage,
            parquet_sha256=parquet_sha256,
            approved_by=approved_by,
            approved_at=approved_at,
        ),
    )
    return output_dir, manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--draft-dir", type=Path, required=True)
    parser.add_argument("--acceptance-dir", type=Path, required=True)
    parser.add_argument("--release-evidence-dir", type=Path, required=True)
    parser.add_argument("--config", action="append", type=Path, required=True)
    parser.add_argument("--output-root", type=Path, default=PROCESSED_MASTER)
    parser.add_argument("--dataset-version", default="master-prices-v1")
    parser.add_argument("--approved-by", required=True)
    parser.add_argument("--approved-at", required=True)
    parser.add_argument("--code-version", required=True)
    args = parser.parse_args()
    output_dir, manifest = finalize_master_dataset(
        args.draft_dir,
        acceptance_dir=args.acceptance_dir,
        release_evidence_dir=args.release_evidence_dir,
        config_paths=args.config,
        output_root=args.output_root,
        dataset_version=args.dataset_version,
        approved_by=args.approved_by,
        approved_at=args.approved_at,
        code_version=args.code_version,
    )
    print(output_dir)
    print(json.dumps(manifest, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
