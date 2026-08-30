"""Audit a Yahoo daily refresh without mutating raw data or an existing release."""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from .data_paths import PROCESSED_REPORTS
from .fetch_and_compare import write_new
from .validate_yahoo_daily import REQUIRED_FIELDS, yahoo_rows


METADATA_FIELDS = (
    "symbol",
    "exchangeName",
    "instrumentType",
    "currency",
    "exchangeTimezoneName",
    "dataGranularity",
)


def load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def json_bytes(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, indent=2).encode("utf-8") + b"\n"


def jsonl_bytes(values: list[dict[str, Any]]) -> bytes:
    return b"".join(
        json.dumps(value, ensure_ascii=False).encode("utf-8") + b"\n"
        for value in values
    )


def sha256_hex(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def payload_schema(payload: bytes) -> dict[str, Any]:
    parsed = json.loads(payload.decode("utf-8"))
    result = parsed["chart"]["result"][0]
    metadata = result["meta"]
    quote = result["indicators"]["quote"][0]
    return {
        "metadata": {field: metadata.get(field) for field in METADATA_FIELDS},
        "quote_fields": sorted(quote),
        "adjusted_close_present": bool(
            result["indicators"].get("adjclose")
            and "adjclose" in result["indicators"]["adjclose"][0]
        ),
    }


def display_value(value: Decimal | int | None) -> str | None:
    return None if value is None else str(value)


def release_is_reproducible(report: dict[str, Any]) -> bool:
    checks = report.get("checks", {})
    return (
        report.get("status") == "PASS"
        and bool(checks)
        and all(value is True for value in checks.values())
        and report.get("canonical_sha256") == report.get("rebuilt_sha256")
    )


def monitor_refresh(
    run_manifest_path: Path,
    *,
    prior_snapshot_dir: Path,
    release_dir: Path,
    validation_report_path: Path,
    reconciliation_report_path: Path,
    output_root: Path,
    monitor_id: str,
    expected_latest_trade_date: date,
    as_of: datetime,
) -> tuple[Path, dict[str, Any]]:
    """Compare immutable refresh evidence and write a Phase 10 monitoring record."""
    run_manifest = load_json(run_manifest_path)
    validation = load_json(validation_report_path)
    reconciliation = load_json(reconciliation_report_path)
    release_manifest = load_json(release_dir / "release_manifest.json")
    reproducibility = load_json(release_dir / "reproducibility_report.json")

    output_dir = output_root / monitor_id
    output_dir.mkdir(parents=True, exist_ok=False)

    revisions: list[dict[str, Any]] = []
    schema_drifts: list[dict[str, Any]] = []
    symbol_reports: dict[str, Any] = {}
    freshness_symbols: dict[str, Any] = {}
    raw_checksums_match = True
    duplicate_free = True

    for symbol_manifest in run_manifest["symbols"]:
        symbol = symbol_manifest["symbol"]
        current_path = Path(symbol_manifest["raw_file"])
        prior_path = prior_snapshot_dir / f"{symbol}_1d.json"
        current_payload = current_path.read_bytes()
        prior_payload = prior_path.read_bytes()

        actual_sha256 = sha256_hex(current_payload)
        checksum_matches = actual_sha256 == symbol_manifest["raw_sha256"]
        raw_checksums_match = raw_checksums_match and checksum_matches

        current_rows = yahoo_rows(current_payload)
        prior_rows = yahoo_rows(prior_payload)
        duplicate_timestamps = len(current_rows) - len(
            {row["timestamp"] for row in current_rows}
        )
        duplicate_trade_dates = len(current_rows) - len(
            {row["trade_date"] for row in current_rows}
        )
        current_duplicate_count = max(duplicate_timestamps, duplicate_trade_dates)
        duplicate_free = duplicate_free and current_duplicate_count == 0

        coverage = symbol_manifest["requested_coverage"]
        start_date = coverage["start_date"]
        end_date = coverage["end_date"]
        prior_rows_in_coverage = [
            row for row in prior_rows if start_date <= row["trade_date"] <= end_date
        ]
        current_by_date = {row["trade_date"]: row for row in current_rows}
        prior_by_date = {row["trade_date"]: row for row in prior_rows_in_coverage}
        overlap_dates = sorted(current_by_date.keys() & prior_by_date.keys())
        current_only_dates = sorted(current_by_date.keys() - prior_by_date.keys())
        missing_current_dates = sorted(prior_by_date.keys() - current_by_date.keys())
        prior_latest_date = max(prior_by_date) if prior_by_date else None
        appended_dates = [
            trade_date
            for trade_date in current_only_dates
            if prior_latest_date is None or trade_date > prior_latest_date
        ]
        backfilled_dates = [
            trade_date
            for trade_date in current_only_dates
            if trade_date not in appended_dates
        ]

        symbol_revisions = []
        for trade_date in overlap_dates:
            previous = prior_by_date[trade_date]
            current = current_by_date[trade_date]
            changed_fields = [
                field for field in REQUIRED_FIELDS if previous[field] != current[field]
            ]
            if changed_fields:
                revision = {
                    "symbol": symbol,
                    "trade_date": trade_date,
                    "change_type": "PROVIDER_REVISION",
                    "changed_fields": changed_fields,
                    "previous": {
                        field: display_value(previous[field]) for field in changed_fields
                    },
                    "current": {
                        field: display_value(current[field]) for field in changed_fields
                    },
                    "action": "CREATE_NEW_DATASET_VERSION_DO_NOT_OVERWRITE",
                }
                symbol_revisions.append(revision)
                revisions.append(revision)

        current_schema = payload_schema(current_payload)
        prior_schema = payload_schema(prior_payload)
        expected_metadata = {
            "symbol": symbol_manifest["source_symbol"],
            "exchangeName": "SET",
            "instrumentType": "EQUITY",
            "currency": "THB",
            "exchangeTimezoneName": "Asia/Bangkok",
            "dataGranularity": "1d",
        }
        if current_schema != prior_schema:
            schema_drifts.append(
                {
                    "symbol": symbol,
                    "rule": "PRIOR_SCHEMA_OR_METADATA_CHANGED",
                    "previous": prior_schema,
                    "current": current_schema,
                }
            )
        contract_mismatches = {
            field: {
                "expected": expected,
                "actual": current_schema["metadata"].get(field),
            }
            for field, expected in expected_metadata.items()
            if current_schema["metadata"].get(field) != expected
        }
        missing_quote_fields = sorted(
            set(REQUIRED_FIELDS) - set(current_schema["quote_fields"])
        )
        if contract_mismatches or missing_quote_fields:
            schema_drifts.append(
                {
                    "symbol": symbol,
                    "rule": "APPROVED_CONTRACT_SCHEMA_DRIFT",
                    "metadata_mismatches": contract_mismatches,
                    "missing_quote_fields": missing_quote_fields,
                }
            )

        actual_latest_date = max(current_by_date) if current_by_date else None
        lag_days = (
            max(
                0,
                (expected_latest_trade_date - date.fromisoformat(actual_latest_date)).days,
            )
            if actual_latest_date
            else None
        )
        freshness_symbols[symbol] = {
            "expected_latest_trade_date": expected_latest_trade_date.isoformat(),
            "actual_latest_trade_date": actual_latest_date,
            "calendar_day_lag": lag_days,
            "status": "PASS" if lag_days == 0 else "FAIL",
        }
        symbol_reports[symbol] = {
            "current_rows": len(current_rows),
            "prior_rows_in_coverage": len(prior_rows_in_coverage),
            "overlap_rows": len(overlap_dates),
            "duplicate_rows": current_duplicate_count,
            "duplicate_timestamps": duplicate_timestamps,
            "duplicate_trade_dates": duplicate_trade_dates,
            "appended_rows": len(appended_dates),
            "backfilled_rows": len(backfilled_dates),
            "missing_from_current_rows": len(missing_current_dates),
            "revised_rows": len(symbol_revisions),
            "current_raw_sha256": actual_sha256,
            "manifest_raw_sha256": symbol_manifest["raw_sha256"],
            "raw_checksum_matches": checksum_matches,
            "prior_snapshot_sha256": sha256_hex(prior_payload),
        }

    schema_stable = not schema_drifts
    freshness_sla_met = all(
        item["status"] == "PASS" for item in freshness_symbols.values()
    )
    previous_release_reproducible = release_is_reproducible(reproducibility)
    validation_current = (
        validation.get("status") != "FAIL"
        and validation.get("input_run_id") == run_manifest.get("run_id")
    )
    reconciliation_current = reconciliation.get("status") != "FAIL"
    if reconciliation.get("phase4_validation_id") is not None:
        reconciliation_current = reconciliation_current and (
            reconciliation["phase4_validation_id"] == validation.get("validation_id")
        )

    checks = {
        "raw_history_immutable": raw_checksums_match,
        "duplicate_free": duplicate_free,
        "schema_stable": schema_stable,
        "freshness_sla_met": freshness_sla_met,
        "validation_current_and_non_blocking": validation_current,
        "reconciliation_current_and_non_blocking": reconciliation_current,
        "previous_release_reproducible": previous_release_reproducible,
    }
    blocking_failures = [name for name, passed in checks.items() if not passed]
    totals = {
        field: sum(report[field] for report in symbol_reports.values())
        for field in (
            "current_rows",
            "prior_rows_in_coverage",
            "overlap_rows",
            "duplicate_rows",
            "appended_rows",
            "backfilled_rows",
            "missing_from_current_rows",
            "revised_rows",
        )
    }
    new_dataset_version_required = any(
        totals[field] > 0
        for field in (
            "appended_rows",
            "backfilled_rows",
            "missing_from_current_rows",
            "revised_rows",
        )
    ) or not schema_stable
    warnings = []
    if totals["revised_rows"]:
        warnings.append(
            "Provider revisions were detected; preserve the prior release and create a new dataset version."
        )
    if validation.get("status") == "PASS_WITH_WARNINGS":
        warnings.append("Phase 4 validation remains PASS_WITH_WARNINGS.")
    if reconciliation.get("status") == "PASS_WITH_WARNINGS":
        warnings.append("Phase 6 reconciliation remains PASS_WITH_WARNINGS.")
    if release_manifest.get("status") == "PASS_WITH_WARNINGS":
        warnings.append("The monitored Phase 9 release remains PASS_WITH_WARNINGS.")
    if not release_manifest.get("release_approved", False):
        warnings.append("The monitored release is not approved as final.")

    status = (
        "FAIL"
        if blocking_failures
        else ("PASS_WITH_WARNINGS" if warnings else "PASS")
    )
    refresh_report = {
        "status": status,
        "phase": "Phase 10 - Refresh monitoring and change control",
        "monitor_id": monitor_id,
        "as_of": as_of.isoformat(),
        "input_run_id": run_manifest["run_id"],
        "prior_snapshot_dir": str(prior_snapshot_dir),
        "monitored_release_id": release_manifest.get("release_id"),
        "monitored_dataset_version": release_manifest.get("dataset_version"),
        "refresh_schedule": "daily_after_18:00_Asia/Bangkok_on_expected_trading_days",
        "freshness_sla": "latest_expected_trade_date_available_same_day",
        "evidence_inputs": {
            str(run_manifest_path): sha256_hex(run_manifest_path.read_bytes()),
            str(validation_report_path): sha256_hex(
                validation_report_path.read_bytes()
            ),
            str(reconciliation_report_path): sha256_hex(
                reconciliation_report_path.read_bytes()
            ),
            str(release_dir / "release_manifest.json"): sha256_hex(
                (release_dir / "release_manifest.json").read_bytes()
            ),
            str(release_dir / "reproducibility_report.json"): sha256_hex(
                (release_dir / "reproducibility_report.json").read_bytes()
            ),
        },
        "symbols": symbol_reports,
        "summary": totals,
        "checks": checks,
        "blocking_failures": blocking_failures,
        "warnings": warnings,
        "new_dataset_version_required": new_dataset_version_required,
        "raw_mutated": False,
        "release_mutated": False,
    }
    freshness_report = {
        "status": "PASS" if freshness_sla_met else "FAIL",
        "as_of": as_of.isoformat(),
        "sla": refresh_report["freshness_sla"],
        "symbols": freshness_symbols,
    }
    schema_report = {
        "status": "PASS" if schema_stable else "FAIL",
        "approved_required_fields": list(REQUIRED_FIELDS),
        "metadata_fields_compared": list(METADATA_FIELDS),
        "drifts": schema_drifts,
    }
    incidents = [
        {
            "monitor_id": monitor_id,
            "severity": "BLOCKING",
            "check": failure,
            "status": "OPEN",
        }
        for failure in blocking_failures
    ]
    approval_record = {
        "status": "REQUIRED_PENDING" if not schema_stable else "NOT_REQUIRED",
        "contract_change_detected": not schema_stable,
        "approval_required": not schema_stable,
        "reason": (
            "Schema or metadata changed from the approved contract."
            if not schema_stable
            else (
                "No source, schema, interval, cutoff, calendar, or adjustment-policy "
                "change detected."
            )
        ),
    }

    write_new(output_dir / "refresh_report.json", json_bytes(refresh_report))
    write_new(output_dir / "data_freshness_report.json", json_bytes(freshness_report))
    write_new(output_dir / "revision_backfill_log.jsonl", jsonl_bytes(revisions))
    write_new(output_dir / "schema_drift_report.json", json_bytes(schema_report))
    write_new(output_dir / "incident_log.jsonl", jsonl_bytes(incidents))
    write_new(
        output_dir / "change_approval_record.json", json_bytes(approval_record)
    )
    manifest = {
        **refresh_report,
        "outputs": [
            "refresh_report.json",
            "data_freshness_report.json",
            "revision_backfill_log.jsonl",
            "schema_drift_report.json",
            "incident_log.jsonl",
            "change_approval_record.json",
        ],
    }
    write_new(output_dir / "refresh_manifest.json", json_bytes(manifest))
    return output_dir, manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-manifest", type=Path, required=True)
    parser.add_argument("--prior-snapshot-dir", type=Path, required=True)
    parser.add_argument("--release-dir", type=Path, required=True)
    parser.add_argument("--validation-report", type=Path, required=True)
    parser.add_argument("--reconciliation-report", type=Path, required=True)
    parser.add_argument(
        "--output-root", type=Path, default=PROCESSED_REPORTS
    )
    parser.add_argument("--monitor-id", required=True)
    parser.add_argument(
        "--expected-latest-trade-date", type=date.fromisoformat, required=True
    )
    parser.add_argument("--as-of", type=datetime.fromisoformat, required=True)
    args = parser.parse_args()
    output_dir, manifest = monitor_refresh(
        args.run_manifest,
        prior_snapshot_dir=args.prior_snapshot_dir,
        release_dir=args.release_dir,
        validation_report_path=args.validation_report,
        reconciliation_report_path=args.reconciliation_report,
        output_root=args.output_root,
        monitor_id=args.monitor_id,
        expected_latest_trade_date=args.expected_latest_trade_date,
        as_of=args.as_of,
    )
    print(output_dir)
    print(json.dumps(manifest, ensure_ascii=False, indent=2))
    return 0 if manifest["status"] != "FAIL" else 1


if __name__ == "__main__":
    raise SystemExit(main())
