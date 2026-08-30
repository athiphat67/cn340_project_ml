"""F0 prerequisite, checksum, and version-boundary checks for Task 3 V2."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from .v2_00_config import load_config, repository_paths, utc_run_id
from .v2_utils import (
    atomic_write_json,
    code_version,
    create_exclusive_run_dir,
    created_at_utc,
    sha256_file,
)

EXPERIMENT_VERSION = "task3-30m-v2"
DATASET_VERSION = "master-prices-30m-v1-1"
LABEL_DATASET_VERSION = "master-prices-v1-1"

PINNED_DATASET_CHECKSUMS = {
    "ADVANC.parquet": "d9953a93385a27bfd0147483592c2b913fc5b0d2d6654afecf94cad1a6f0478c",
    "KBANK.parquet": "1919104c925a62550a7158f2ef5029e5d9412b65458e77ba6a1bb2b0eaffb486",
    "manifest.json": "e608d2c89c7313f703717f0532b5abd93b87fa53dcfa539d126e58699da6b0fb",
    "quarantine_vs_reference.jsonl": "7a5f6b4a07942f6b46f6a59b192afd07e53550f8642f2b3879a1ef087e9df582",
}
PINNED_LABEL_CHECKSUM = "afe92b55d9c5adb934b667fd0b3b2bc9c5cb0fce5a66e83e1dd0bc33dee24872"


class PrerequisiteError(RuntimeError):
    """Raised when pinned inputs cannot be trusted for F0."""


def verify_pinned_checksums(repo_root: Path) -> dict[str, Any]:
    """Verify the five pinned files by bytes only; no parquet values are read."""
    paths = repository_paths(repo_root)
    expected = {
        **PINNED_DATASET_CHECKSUMS,
        "master_prices_v1_1.parquet": PINNED_LABEL_CHECKSUM,
    }
    files = []
    for name, expected_sha256 in expected.items():
        path = (
            paths.label_path
            if name == "master_prices_v1_1.parquet"
            else paths.intraday_dir / name
        )
        if not path.is_file():
            files.append(
                {
                    "path": str(path),
                    "expected_sha256": expected_sha256,
                    "actual_sha256": None,
                    "verified": False,
                    "error": "missing_file",
                }
            )
            continue
        actual_sha256 = sha256_file(path)
        files.append(
            {
                "path": str(path),
                "expected_sha256": expected_sha256,
                "actual_sha256": actual_sha256,
                "verified": actual_sha256 == expected_sha256,
            }
        )
    return {
        "status": "PASS" if all(item["verified"] for item in files) else "FAIL",
        "files": files,
        "parquet_values_read": False,
    }


def _nested(mapping: dict[str, Any], *keys: str) -> Any:
    current: Any = mapping
    for key in keys:
        if not isinstance(current, dict):
            return None
        current = current.get(key)
    return current


def validate_contract(config: dict[str, Any]) -> dict[str, Any]:
    expected_30m_splits = {
        "train": {
            "start_date": "2025-04-28",
            "end_date_exclusive": "2026-02-11",
        },
        "valid": {
            "start_date": "2026-02-11",
            "end_date_exclusive": "2026-05-20",
        },
        "test": {
            "start_date": "2026-05-20",
            "end_date_exclusive": "2026-08-26",
        },
        "blind_test": {"start_date": "2026-09-26"},
    }
    checks = {
        "scheduled_time_is_15_45": _nested(config, "prediction", "scheduled_time")
        == "15:45:00",
        "deadline_is_exclusive_16_00": _nested(
            config, "prediction", "deadline_exclusive"
        )
        == "16:00:00",
        "timezone_is_asia_bangkok": _nested(config, "data", "timezone")
        == "Asia/Bangkok",
        "target_is_same_day_regression": (
            _nested(config, "prediction", "target_trade_date") == "same_day"
            and _nested(config, "targets", "task3", "type") == "regression"
        ),
        "universe_is_kbank_advanc": _nested(config, "data", "symbols")
        == ["KBANK", "ADVANC"],
        "evaluation_splits_30m_exact": _nested(
            config, "data", "evaluation_splits_30m"
        )
        == expected_30m_splits,
    }
    return {
        "status": "PASS" if all(checks.values()) else "FAIL",
        "checks": checks,
        "observed": {
            "scheduled_time": _nested(config, "prediction", "scheduled_time"),
            "deadline_exclusive": _nested(
                config, "prediction", "deadline_exclusive"
            ),
            "timezone": _nested(config, "data", "timezone"),
            "intervals": _nested(config, "data", "intervals"),
            "evaluation_splits_30m_present": "evaluation_splits_30m"
            in config.get("data", {}),
        },
    }


def _prerequisite(
    status: str, blocking_for_f1: bool, evidence: str, note: str
) -> dict[str, Any]:
    return {
        "status": status,
        "blocking_for_f1": blocking_for_f1,
        "evidence": evidence,
        "note": note,
    }


def inspect_version_boundary(repo_root: Path, config: dict[str, Any]) -> dict[str, Any]:
    """Record repository inconsistencies without changing shared/V1 files."""
    paths = repository_paths(repo_root)
    config_readme = repo_root / "configs" / "README.md"
    task3_readme = repo_root / "src" / "task3" / "README.md"
    v1_config = repo_root / "src" / "task3" / "p00_config.py"
    acceptance_manifest = paths.acceptance_dir / "manifest.json"
    cutoff_replay = paths.acceptance_dir / "cutoff_replay_30m.json"
    pit_report = paths.acceptance_dir / "point_in_time_acceptance_report.json"

    config_readme_text = config_readme.read_text(encoding="utf-8") if config_readme.is_file() else ""
    task3_readme_text = task3_readme.read_text(encoding="utf-8") if task3_readme.is_file() else ""
    v1_config_text = v1_config.read_text(encoding="utf-8") if v1_config.is_file() else ""
    acceptance_text = acceptance_manifest.read_text(encoding="utf-8") if acceptance_manifest.is_file() else ""
    cutoff_replay_text = cutoff_replay.read_text(encoding="utf-8") if cutoff_replay.is_file() else ""
    pit_report_text = pit_report.read_text(encoding="utf-8") if pit_report.is_file() else ""

    intervals = _nested(config, "data", "intervals") or []
    has_30m_splits = "evaluation_splits_30m" in config.get("data", {})
    p1_pass = set(intervals) == {"1d", "30m"} and has_30m_splits
    p2_legacy = "ไม่ควรนำมาใช้สร้าง master dataset ของ branch นี้" in config_readme_text
    p3_daily_only = "ยังไม่มี bar ของวันที่กำลังทำนายเลย" in task3_readme_text
    p4_v1_pointer = "master-prices-v1-splits" in v1_config_text
    v1_migrated = (repo_root / "src" / "task3" / "versions1" / "p00_config.py").is_file()
    p5_authoritative_cutoff = (
        '"cutoff": "15:45"' in cutoff_replay_text
        and '"cutoff": "15:45 Asia/Bangkok"' in pit_report_text
        and '"availability_rule"' in cutoff_replay_text
    )
    p6_migrated = (repo_root / "src" / "task3" / "versions1").is_dir() and v1_migrated

    return {
        "P1": _prerequisite(
            "PASS" if p1_pass else "BLOCKED",
            True,
            "configs/default.yaml",
            "V2 needs both 30m and 1d intervals plus evaluation_splits_30m; current config does not provide them."
            if not p1_pass
            else "30m and 1d contracts are present.",
        ),
        "P2": _prerequisite(
            "BLOCKED" if p2_legacy else "PASS",
            True,
            "configs/README.md",
            "Legacy text still says 30m should not be used for this branch."
            if p2_legacy
            else "No conflicting legacy 30m statement found.",
        ),
        "P3": _prerequisite(
            "BLOCKED" if not task3_readme.is_file() or p3_daily_only else "PASS",
            True,
            str(task3_readme),
            "Task 3 README is missing or contains the daily-only cutoff statement."
            if not task3_readme.is_file() or p3_daily_only
            else "Task 3 README does not contain the conflicting daily-only statement.",
        ),
        "P4": _prerequisite(
            "PASS" if v1_migrated and not p4_v1_pointer else "BLOCKED",
            True,
            "src/task3/versions1/p00_config.py",
            "V1 config migration is present and V2 uses independent paths."
            if v1_migrated and not p4_v1_pointer
            else "V1 config migration is not verifiable or the old V1 split path remains active.",
        ),
        "P5": _prerequisite(
            "PASS" if p5_authoritative_cutoff else "BLOCKED",
            True,
            f"{cutoff_replay} and {pit_report}",
            "The acceptance manifest has legacy wording, but authoritative replay/PIT evidence confirms 15:45; deviation recorded without editing immutable evidence."
            if p5_authoritative_cutoff
            else "Authoritative replay/PIT evidence does not confirm the 15:45 cutoff.",
        ),
        "P6": _prerequisite(
            "REVIEW_REQUIRED" if p6_migrated else "PASS",
            False,
            "src/task3/versions1/ and src/task3/versions2/",
            "V1 files appear moved into versions1; migration approval and relative-link review remain separate."
            if p6_migrated
            else "No V1-to-versions migration state detected.",
        ),
    }


def _header(
    repo_root: Path,
    config_sha256: str,
    run_id: str,
    phase: str,
    created_at: str,
    dataset_checksums: dict[str, str] | None = None,
) -> dict[str, Any]:
    return {
        "experiment_version": EXPERIMENT_VERSION,
        "run_id": run_id,
        "phase": phase,
        "dataset_version": DATASET_VERSION,
        "label_dataset_version": LABEL_DATASET_VERSION,
        "dataset_checksums": dataset_checksums or {},
        "code_version": code_version(repo_root),
        "config_sha256": config_sha256,
        "split_boundaries": {},
        "feature_registry_version": None,
        "model_params": {},
        "seed": 42,
        "created_at": created_at,
        "input_checksums": {},
        "output_checksums": {},
        "validation_values_accessed": False,
        "test_values_accessed": False,
    }


def run_f0(
    repo_root: Path,
    artifact_root: Path | None = None,
    run_id: str | None = None,
) -> dict[str, Any]:
    """Run F0 and write reports; known prerequisite deviations produce BLOCKED."""
    repo_root = Path(repo_root).resolve()
    paths = repository_paths(repo_root)
    checksum_report = verify_pinned_checksums(repo_root)
    if checksum_report["status"] != "PASS":
        raise PrerequisiteError(
            "Pinned checksum verification failed; F0 stopped before reading configuration evidence."
        )

    config = load_config(paths.config_path)
    config_sha256 = sha256_file(paths.config_path)
    contract = validate_contract(config)
    prerequisites = inspect_version_boundary(repo_root, config)
    blocking_prereqs_pass = all(
        item["status"] == "PASS"
        for key, item in prerequisites.items()
        if key != "P6" and item["blocking_for_f1"]
    )
    overall_status = (
        "PASS"
        if contract["status"] == "PASS" and blocking_prereqs_pass
        else "BLOCKED"
    )

    run_id = run_id or utc_run_id()
    artifact_root = Path(artifact_root) if artifact_root else paths.artifact_root
    run_dir = create_exclusive_run_dir(artifact_root, run_id)
    created_at = created_at_utc()
    dataset_payload = {
        **_header(
            repo_root,
            config_sha256,
            run_id,
            "f0_prerequisites",
            created_at,
            {
                item["path"].split("/")[-1]: item["actual_sha256"]
                for item in checksum_report["files"]
                if item["actual_sha256"] is not None
            },
        ),
        "checksum_status": checksum_report["status"],
        "parquet_values_read": checksum_report["parquet_values_read"],
        "files": checksum_report["files"],
    }
    prerequisite_payload = {
        **_header(
            repo_root,
            config_sha256,
            run_id,
            "f0_prerequisites",
            created_at,
            {
                item["path"].split("/")[-1]: item["actual_sha256"]
                for item in checksum_report["files"]
                if item["actual_sha256"] is not None
            },
        ),
        "overall_status": overall_status,
        "checksum_status": checksum_report["status"],
        "contract": contract,
        "prerequisites": prerequisites,
        "test_values_used": False,
        "test_features_materialized": False,
        "validation_values_accessed": False,
        "test_values_accessed": False,
        "scope_note": "F0 reads checksums and configuration/evidence metadata only; no OHLC/target values are read.",
    }
    atomic_write_json(run_dir / "dataset_checksums.json", dataset_payload)
    atomic_write_json(run_dir / "prerequisite_check.json", prerequisite_payload)
    return {
        "overall_status": overall_status,
        "checksum_status": checksum_report["status"],
        "validation_values_accessed": False,
        "test_values_accessed": False,
        "run_dir": str(run_dir),
        "artifacts": [
            str(run_dir / "dataset_checksums.json"),
            str(run_dir / "prerequisite_check.json"),
        ],
    }


def run_f1(
    repo_root: Path,
    artifact_root: Path | None = None,
    run_id: str | None = None,
) -> dict[str, Any]:
    """Freeze the forecasting contract and target definition without reading labels."""
    repo_root = Path(repo_root).resolve()
    paths = repository_paths(repo_root)
    checksum_report = verify_pinned_checksums(repo_root)
    if checksum_report["status"] != "PASS":
        raise PrerequisiteError("Pinned checksum verification failed; F1 stopped.")
    config = load_config(paths.config_path)
    contract_check = validate_contract(config)
    prerequisites = inspect_version_boundary(repo_root, config)
    if contract_check["status"] != "PASS" or any(
        item["status"] != "PASS"
        for key, item in prerequisites.items()
        if key != "P6" and item["blocking_for_f1"]
    ):
        raise PrerequisiteError("F0 prerequisites are not closed; F1 cannot freeze the contract.")

    config_sha256 = sha256_file(paths.config_path)
    run_id = run_id or utc_run_id()
    if artifact_root is None:
        artifact_root = (
            repo_root / "data" / "processed" / "task3_30m" / "f1_contract"
        )
    run_dir = create_exclusive_run_dir(Path(artifact_root), run_id)
    created_at = created_at_utc()
    dataset_checksums = {
        item["path"].split("/")[-1]: item["actual_sha256"]
        for item in checksum_report["files"]
        if item["actual_sha256"] is not None
    }
    header = _header(
        repo_root,
        config_sha256,
        run_id,
        "f1_contract",
        created_at,
        dataset_checksums,
    )
    contract_payload = {
        **header,
        "status": "PASS",
        "cutoff": "15:45:00 Asia/Bangkok",
        "deadline_exclusive": "16:00:00 Asia/Bangkok",
        "target_trade_date": "same_day",
        "universe": ["KBANK", "ADVANC"],
        "currency": "THB",
        "availability_rule": (
            "bar.is_complete AND bar.trade_date <= prediction_date AND "
            "(bar.trade_date < prediction_date OR bar.bar_end <= cutoff)"
        ),
        "feature_cutoff_source": "configs/default.yaml prediction.scheduled_time",
        "target_source": "master_prices_v1_1.parquet official raw close",
        "test_values_used": False,
        "validation_values_accessed": False,
        "test_values_accessed": False,
    }
    target_payload = {
        **header,
        "status": "PASS",
        "target": {
            "name": "official_close_t",
            "source_path": str(paths.label_path),
            "source_sha256": PINNED_LABEL_CHECKSUM,
            "field": "close",
            "price_basis": "raw_unadjusted",
            "unit": "THB",
            "join_key": ["symbol", "trade_date"],
            "join_validation": "one_to_one",
        },
        "anchor": {
            "name": "last_eligible_close_t",
            "formula": "close at max(bar_end) where is_complete and bar_end <= 15:45",
            "latest_admitted_bar_end": "15:30",
            "expected_label": "15:00",
            "hard_code_label": False,
            "assertion": "max eligible bar_end must equal 15:30 for every symbol-day",
        },
        "target_gap": {
            "formula": "official_close_t - last_eligible_close_t",
            "prediction_reconstruction": "predicted_close_t = last_eligible_close_t + predicted_gap_t",
            "primary_parameterization": True,
        },
        "same_day_intraday_close_is_not_target": True,
        "test_values_used": False,
        "validation_values_accessed": False,
        "test_values_accessed": False,
    }
    atomic_write_json(run_dir / "contract_confirmation.json", contract_payload)
    atomic_write_json(run_dir / "target_spec.json", target_payload)
    return {
        "overall_status": "PASS",
        "run_dir": str(run_dir),
        "artifacts": [
            str(run_dir / "contract_confirmation.json"),
            str(run_dir / "target_spec.json"),
        ],
        "validation_values_accessed": False,
        "test_values_accessed": False,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Run Task 3 V2 F0/F1 contract checks")
    parser.add_argument("--phase", choices=("f0", "f1"), default="f0")
    parser.add_argument(
        "--repo-root",
        type=Path,
        default=Path(__file__).resolve().parents[3],
    )
    parser.add_argument("--artifact-root", type=Path)
    parser.add_argument("--run-id")
    args = parser.parse_args()
    try:
        result = (
            run_f1(args.repo_root, args.artifact_root, args.run_id)
            if args.phase == "f1"
            else run_f0(args.repo_root, args.artifact_root, args.run_id)
        )
    except PrerequisiteError as exc:
        print(json.dumps({"status": "FAIL", "error": str(exc)}, ensure_ascii=False))
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["overall_status"] == "PASS" else 2


if __name__ == "__main__":
    raise SystemExit(main())
