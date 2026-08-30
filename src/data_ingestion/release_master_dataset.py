"""Create Phase 9 reproducibility evidence for the draft master dataset."""

from __future__ import annotations

import argparse
import hashlib
import json
import platform
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pyarrow.parquet as parquet

from .build_master_dataset import (
    FORBIDDEN_FIELDS,
    MASTER_FILENAME,
    REQUIRED_FIELDS,
    SYMBOLS,
    build_master_dataset,
)
from .data_paths import PROCESSED_REPORTS
from .fetch_and_compare import write_new


SECRET_PATTERN = re.compile(
    r"(?i)(api[_-]?key|password|secret|access[_-]?token)\s*[:=]\s*[^<\s]+"
)


def load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def json_bytes(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, indent=2).encode("utf-8") + b"\n"


def file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def checksums(paths: list[Path]) -> dict[str, str]:
    return {str(path): file_sha256(path) for path in paths}


def secret_scan(paths: list[Path]) -> dict[str, Any]:
    findings = []
    for path in paths:
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        for line_number, line in enumerate(text.splitlines(), start=1):
            if SECRET_PATTERN.search(line):
                findings.append({"file": str(path), "line": line_number})
    return {"status": "PASS" if not findings else "FAIL", "findings": findings}


def load_smoke_test(path: Path) -> dict[str, Any]:
    table = parquet.read_table(path)
    missing = [name for name in REQUIRED_FIELDS if name not in table.column_names]
    forbidden = [name for name in FORBIDDEN_FIELDS if name in table.column_names]
    symbol_counts = {
        symbol: table["symbol"].to_pylist().count(symbol) for symbol in SYMBOLS
    }
    checks = {
        "rows_load": table.num_rows > 0,
        "required_columns": not missing,
        "both_symbols": all(symbol_counts.values()),
        "no_downstream_columns": not forbidden,
    }
    return {
        "status": "PASS" if all(checks.values()) else "FAIL",
        "rows": table.num_rows,
        "symbol_counts": symbol_counts,
        "checks": checks,
        "missing_columns": missing,
        "forbidden_columns": forbidden,
    }


def create_reproducibility_release(
    normalized_dir: Path,
    *,
    reconciliation_dir: Path,
    canonical_master_dir: Path,
    acceptance_dir: Path,
    config_paths: list[Path],
    output_root: Path,
    release_id: str,
    code_version: str,
) -> tuple[Path, dict[str, Any]]:
    """Rebuild the master draft and record deterministic release evidence."""
    canonical_manifest = load_json(
        canonical_master_dir / "master_prices_v1_draft.manifest.json"
    )
    acceptance = load_json(acceptance_dir / "point_in_time_acceptance_report.json")
    if canonical_manifest["validation_status"] != "PASS" or acceptance["status"] == "FAIL":
        raise ValueError("Phase 9 requires passing Phase 7 and Phase 8 evidence")

    output_dir = output_root / release_id
    output_dir.mkdir(parents=True, exist_ok=False)
    rebuilt_dir, rebuilt_manifest = build_master_dataset(
        normalized_dir,
        reconciliation_dir=reconciliation_dir,
        output_root=output_dir / "rebuild",
        dataset_version="master-rebuild",
    )

    canonical_path = canonical_master_dir / MASTER_FILENAME
    rebuilt_path = rebuilt_dir / MASTER_FILENAME
    canonical_table = parquet.read_table(canonical_path)
    rebuilt_table = parquet.read_table(rebuilt_path)
    reproducibility_checks = {
        "parquet_sha256_matches": file_sha256(canonical_path) == file_sha256(rebuilt_path),
        "schema_matches": canonical_table.schema == rebuilt_table.schema,
        "row_count_matches": canonical_table.num_rows == rebuilt_table.num_rows,
        "symbol_counts_match": {
            symbol: canonical_table["symbol"].to_pylist().count(symbol)
            for symbol in SYMBOLS
        }
        == {
            symbol: rebuilt_table["symbol"].to_pylist().count(symbol)
            for symbol in SYMBOLS
        },
    }
    reproducibility_status = (
        "PASS" if all(reproducibility_checks.values()) else "FAIL"
    )
    reproducibility_report = {
        "status": reproducibility_status,
        "canonical_rows": canonical_table.num_rows,
        "rebuilt_rows": rebuilt_table.num_rows,
        "canonical_sha256": file_sha256(canonical_path),
        "rebuilt_sha256": file_sha256(rebuilt_path),
        "checks": reproducibility_checks,
    }
    write_new(
        output_dir / "reproducibility_report.json",
        json_bytes(reproducibility_report),
    )

    smoke = load_smoke_test(rebuilt_path)
    write_new(output_dir / "load_smoke_test.json", json_bytes(smoke))

    input_paths = [
        normalized_dir / "transformation_manifest.json",
        normalized_dir / "KBANK.parquet",
        normalized_dir / "ADVANC.parquet",
        reconciliation_dir / "reconciliation_report.json",
        reconciliation_dir / "source_reconciliation.json",
        canonical_master_dir / "master_prices_v1_draft.manifest.json",
        canonical_path,
        acceptance_dir / "point_in_time_acceptance_report.json",
        *config_paths,
    ]
    checksum_report = {
        "inputs": checksums(input_paths),
        "outputs": {
            str(rebuilt_path): file_sha256(rebuilt_path),
            str(output_dir / "reproducibility_report.json"): file_sha256(
                output_dir / "reproducibility_report.json"
            ),
            str(output_dir / "load_smoke_test.json"): file_sha256(
                output_dir / "load_smoke_test.json"
            ),
        },
    }
    write_new(output_dir / "checksums.json", json_bytes(checksum_report))

    scan = secret_scan(
        [
            normalized_dir / "transformation_manifest.json",
            reconciliation_dir / "reconciliation_report.json",
            canonical_master_dir / "master_prices_v1_draft.manifest.json",
            acceptance_dir / "point_in_time_acceptance_report.json",
            *config_paths,
        ]
    )
    reproduction_instructions = {
        "python": "3.11",
        "install": "python -m pip install -r requirements.txt",
        "build_command": (
            "python -m src.data_ingestion.build_master_dataset "
            f"--normalized-dir {normalized_dir} "
            f"--reconciliation-dir {reconciliation_dir} "
            "--dataset-version <new-immutable-version>"
        ),
        "verify": "python -m unittest discover -s tests -v",
        "expected_rows": canonical_table.num_rows,
        "expected_sha256": file_sha256(canonical_path),
        "config_files": [str(path) for path in config_paths],
    }
    write_new(
        output_dir / "reproduction_instructions.json",
        json_bytes(reproduction_instructions),
    )
    write_new(
        output_dir / "release_changelog.json",
        json_bytes(
            {
                "release_id": release_id,
                "change_type": "initial_model_ready_draft",
                "summary": "Phase 7 master draft accepted by Phase 8 and rebuilt deterministically in Phase 9.",
                "data_mutation": "none",
            }
        ),
    )

    release_checks = {
        "deterministic_rebuild": reproducibility_status == "PASS",
        "task_load_smoke_test": smoke["status"] == "PASS",
        "secret_scan": scan["status"] == "PASS",
        "point_in_time_acceptance": acceptance["status"] != "FAIL",
        "checksums_recorded": True,
        "config_and_code_version_recorded": bool(config_paths and code_version),
    }
    status = "PASS_WITH_WARNINGS" if all(release_checks.values()) else "FAIL"
    coverage = load_json(
        canonical_master_dir / "master_prices_v1_draft.coverage.json"
    )
    manifest = {
        "status": status,
        "phase": "Phase 9 - Draft version and reproducibility",
        "release_id": release_id,
        "dataset_version": canonical_manifest["dataset_version"],
        "release_kind": "model_ready_draft",
        "created_at": datetime.now(UTC).isoformat(),
        "python_version": platform.python_version(),
        "code_version": code_version,
        "code_version_status": (
            "UNCOMMITTED" if "uncommitted" in code_version else "RECORDED"
        ),
        "config_checksums": checksums(config_paths),
        "source_precedence": canonical_manifest["source_precedence"],
        "coverage": coverage,
        "canonical_sha256": file_sha256(canonical_path),
        "rebuilt_sha256": rebuilt_manifest["output_sha256"],
        "checks": release_checks,
        "storage_policy": "private coursework repository; generated data remains ignored",
        "redistribution_policy": "do not publish or redistribute vendor data",
        "warnings": [
            "Corporate-action verification remains incomplete.",
            "This is a draft release and is not approved as final.",
        ],
        "release_approved": False,
        "final_release_authorized": False,
        "outputs": [
            "reproducibility_report.json",
            "checksums.json",
            "load_smoke_test.json",
            "reproduction_instructions.json",
            "release_changelog.json",
            "rebuild/master-rebuild/master_prices_v1_draft.parquet",
        ],
    }
    write_new(output_dir / "release_manifest.json", json_bytes(manifest))
    return output_dir, manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--normalized-dir", type=Path, required=True)
    parser.add_argument("--reconciliation-dir", type=Path, required=True)
    parser.add_argument("--canonical-master-dir", type=Path, required=True)
    parser.add_argument("--acceptance-dir", type=Path, required=True)
    parser.add_argument("--config", action="append", type=Path, required=True)
    parser.add_argument("--output-root", type=Path, default=PROCESSED_REPORTS)
    parser.add_argument("--release-id", required=True)
    parser.add_argument("--code-version", required=True)
    args = parser.parse_args()
    output_dir, manifest = create_reproducibility_release(
        args.normalized_dir,
        reconciliation_dir=args.reconciliation_dir,
        canonical_master_dir=args.canonical_master_dir,
        acceptance_dir=args.acceptance_dir,
        config_paths=args.config,
        output_root=args.output_root,
        release_id=args.release_id,
        code_version=args.code_version,
    )
    print(output_dir)
    print(json.dumps(manifest, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
