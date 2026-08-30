"""Validate one Phase 3 Yahoo daily raw run without changing provider data."""

from __future__ import annotations

import argparse
import json
from datetime import UTC, date, datetime, time as datetime_time
from decimal import Decimal
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from .data_paths import PROCESSED_REPORTS
from .fetch_and_compare import write_new
from .fetch_yahoo_daily import sha256_hex


BANGKOK = ZoneInfo("Asia/Bangkok")
REQUIRED_FIELDS = ("open", "high", "low", "close", "volume")


def json_bytes(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, indent=2).encode("utf-8") + b"\n"


def jsonl_bytes(values: list[dict[str, Any]]) -> bytes:
    return b"".join(
        json.dumps(value, ensure_ascii=False).encode("utf-8") + b"\n" for value in values
    )


def display_number(value: Decimal | None) -> str | None:
    return str(value) if value is not None else None


def row_issue(
    manifest: dict[str, Any],
    row: dict[str, Any],
    *,
    rule: str,
    severity: str,
    action: str,
    reason: str,
) -> dict[str, Any]:
    return {
        "symbol": manifest["symbol"],
        "source_symbol": manifest["source_symbol"],
        "source": manifest["source"],
        "interval": manifest["interval"],
        "timestamp": row["timestamp"],
        "trade_date": row["trade_date"],
        "rule": rule,
        "severity": severity,
        "action": action,
        "reason": reason,
        "evidence": {field: display_number(row[field]) for field in REQUIRED_FIELDS},
    }


def dataset_issue(
    manifest: dict[str, Any], *, rule: str, reason: str, evidence: dict[str, Any]
) -> dict[str, Any]:
    return {
        "symbol": manifest["symbol"],
        "source_symbol": manifest["source_symbol"],
        "source": manifest["source"],
        "interval": manifest["interval"],
        "timestamp": None,
        "trade_date": None,
        "rule": rule,
        "severity": "FAIL",
        "action": "BLOCK_DATASET",
        "reason": reason,
        "evidence": evidence,
    }


def validate_structure(
    manifest: dict[str, Any], payload: bytes
) -> tuple[list[dict[str, Any]], int]:
    """Return blocking source-level issues and the observed timestamp count."""
    try:
        parsed = json.loads(payload.decode("utf-8"), parse_float=Decimal)
        chart = parsed["chart"]
        if chart.get("error"):
            raise ValueError(f"Yahoo response error: {chart['error']}")
        results = chart.get("result") or []
        if len(results) != 1:
            raise ValueError("Expected exactly one Yahoo chart result")
        result = results[0]
        metadata = result["meta"]
        timestamps = result.get("timestamp") or []
        quote = result["indicators"]["quote"][0]
    except (KeyError, IndexError, TypeError, ValueError, json.JSONDecodeError) as error:
        return [
            dataset_issue(
                manifest,
                rule="SCHEMA_INVALID",
                reason="Raw response does not match the required Yahoo chart schema.",
                evidence={"error": f"{type(error).__name__}: {error}"},
            )
        ], 0

    issues = []
    identity_expected = {
        "manifest_status": "ok",
        "source": "yahoo_chart",
        "market": "SET",
        "currency": "THB",
        "timezone": "Asia/Bangkok",
        "interval": "1d",
        "metadata_symbol": manifest["source_symbol"],
        "metadata_currency": "THB",
        "metadata_timezone": "Asia/Bangkok",
        "metadata_granularity": "1d",
    }
    identity_actual = {
        "manifest_status": manifest.get("status"),
        "source": manifest.get("source"),
        "market": manifest.get("market"),
        "currency": manifest.get("currency"),
        "timezone": manifest.get("timezone"),
        "interval": manifest.get("interval"),
        "metadata_symbol": metadata.get("symbol"),
        "metadata_currency": metadata.get("currency"),
        "metadata_timezone": metadata.get("exchangeTimezoneName"),
        "metadata_granularity": metadata.get("dataGranularity"),
    }
    identity_mismatches = {
        field: {"expected": expected, "actual": identity_actual[field]}
        for field, expected in identity_expected.items()
        if identity_actual[field] != expected
    }
    if identity_mismatches:
        issues.append(
            dataset_issue(
                manifest,
                rule="IDENTITY_MISMATCH",
                reason="Provider metadata or ingestion identity differs from the approved contract.",
                evidence=identity_mismatches,
            )
        )

    missing_fields = [field for field in REQUIRED_FIELDS if field not in quote]
    array_lengths = {
        field: len(quote.get(field) or []) for field in REQUIRED_FIELDS if field in quote
    }
    bad_lengths = {
        field: length for field, length in array_lengths.items() if length != len(timestamps)
    }
    if missing_fields or bad_lengths or not timestamps:
        issues.append(
            dataset_issue(
                manifest,
                rule="SCHEMA_DRIFT",
                reason="Required OHLCV arrays are missing, empty, or misaligned.",
                evidence={
                    "missing_fields": missing_fields,
                    "timestamp_count": len(timestamps),
                    "array_lengths": array_lengths,
                },
            )
        )

    duplicate_count = len(timestamps) - len(set(timestamps))
    if duplicate_count:
        issues.append(
            dataset_issue(
                manifest,
                rule="DUPLICATE_TIMESTAMP",
                reason="Source-level daily primary key contains duplicate timestamps.",
                evidence={"duplicate_count": duplicate_count},
            )
        )
    if any(current <= previous for previous, current in zip(timestamps, timestamps[1:])):
        issues.append(
            dataset_issue(
                manifest,
                rule="TIMESTAMP_ORDER",
                reason="Daily timestamps are not strictly chronological.",
                evidence={"timestamp_count": len(timestamps)},
            )
        )
    return issues, len(timestamps)


def yahoo_rows(payload: bytes) -> list[dict[str, Any]]:
    parsed = json.loads(payload.decode("utf-8"), parse_float=Decimal)
    result = parsed["chart"]["result"][0]
    timestamps = result.get("timestamp") or []
    quote = result["indicators"]["quote"][0]
    rows = []
    for index, timestamp in enumerate(timestamps):
        rows.append(
            {
                "timestamp": timestamp,
                "trade_date": datetime.fromtimestamp(timestamp, BANGKOK).date().isoformat(),
                **{field: quote[field][index] for field in REQUIRED_FIELDS},
            }
        )
    return rows


def is_incomplete_daily_row(manifest: dict[str, Any], row: dict[str, Any]) -> bool:
    retrieved_at = datetime.fromisoformat(manifest["retrieved_at"]).astimezone(BANGKOK)
    trade_date = date.fromisoformat(row["trade_date"])
    return trade_date > retrieved_at.date() or (
        trade_date == retrieved_at.date()
        and retrieved_at.time() < datetime_time(hour=16, minute=40)
    )


def validate_rows(
    manifest: dict[str, Any], rows: list[dict[str, Any]]
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    anomalies = []
    quarantine = []
    for row in rows:
        if is_incomplete_daily_row(manifest, row):
            issue = row_issue(
                manifest,
                row,
                rule="INCOMPLETE_CURRENT_BAR",
                severity="FAIL",
                action="QUARANTINE",
                reason="Current daily row was retrieved before the latest possible SET close.",
            )
            anomalies.append(issue)
            quarantine.append({**issue, "row": issue["evidence"]})
            continue
        values = [row[field] for field in REQUIRED_FIELDS]
        if any(value is None for value in values):
            issue = row_issue(
                manifest,
                row,
                rule="NULL_OHLCV",
                severity="FAIL",
                action="QUARANTINE",
                reason="Complete daily row contains a null OHLCV value.",
            )
            anomalies.append(issue)
            quarantine.append({**issue, "row": issue["evidence"]})
            continue

        open_price, high, low, close, volume = values
        numeric_failure = (
            open_price <= 0
            or high <= 0
            or low <= 0
            or close <= 0
            or volume < 0
        )
        range_failure = high < max(open_price, close, low) or low > min(
            open_price, close, high
        )
        if numeric_failure or range_failure:
            issue = row_issue(
                manifest,
                row,
                rule="OHLC_RANGE" if range_failure else "NUMERIC_DOMAIN",
                severity="FAIL",
                action="QUARANTINE",
                reason="OHLCV row violates the approved numeric invariants.",
            )
            anomalies.append(issue)
            quarantine.append({**issue, "row": issue["evidence"]})

        if volume == 0:
            anomalies.append(
                row_issue(
                    manifest,
                    row,
                    rule="ZERO_VOLUME",
                    severity="WARN",
                    action="REVIEW",
                    reason="Zero volume is retained and requires calendar/no-trade reconciliation.",
                )
            )
    return anomalies, quarantine


def coverage_summary(
    manifest: dict[str, Any], rows: list[dict[str, Any]], quarantine_count: int
) -> dict[str, Any]:
    trade_dates = [row["trade_date"] for row in rows]
    return {
        "status": "PASS_WITH_WARNINGS" if quarantine_count else "PASS",
        "requested_start_date": manifest["requested_coverage"]["start_date"],
        "requested_end_date": manifest["requested_coverage"]["end_date"],
        "actual_start_date": min(trade_dates) if trade_dates else None,
        "actual_end_date": max(trade_dates) if trade_dates else None,
        "rows": len(rows),
        "null_ohlcv_rows": sum(
            any(row[field] is None for field in REQUIRED_FIELDS) for row in rows
        ),
        "zero_volume_rows": sum(row["volume"] == 0 for row in rows),
        "duplicate_timestamps": len(rows) - len({row["timestamp"] for row in rows}),
        "quarantined_rows": quarantine_count,
        "incomplete_rows": sum(is_incomplete_daily_row(manifest, row) for row in rows),
        "completeness_basis": "historical_date_or_retrieved_at_or_after_16:40_Asia/Bangkok",
        "calendar_reconciliation": "pending_phase6_set_calendar",
    }


def summary_statistics(rows: list[dict[str, Any]]) -> dict[str, dict[str, str | None]]:
    statistics = {}
    for field in REQUIRED_FIELDS:
        values = [Decimal(row[field]) for row in rows if row[field] is not None]
        statistics[field] = {
            "minimum": str(min(values)) if values else None,
            "maximum": str(max(values)) if values else None,
            "mean": str(sum(values) / len(values)) if values else None,
        }
    return statistics


def validate_run(
    run_manifest_path: Path,
    *,
    output_root: Path,
    validation_id: str,
) -> tuple[Path, dict[str, Any]]:
    """Validate a Phase 3 run and write immutable Phase 4 evidence artifacts."""
    output_dir = output_root / validation_id
    output_dir.mkdir(parents=True, exist_ok=False)
    run_manifest = json.loads(run_manifest_path.read_text(encoding="utf-8"))
    all_anomalies: list[dict[str, Any]] = []
    all_quarantine: list[dict[str, Any]] = []
    symbol_summaries = []
    total_rows = 0
    blocked_symbols = []
    coverage_matrix: dict[str, Any] = {}
    dataset_statistics: dict[str, Any] = {}

    for manifest in run_manifest["symbols"]:
        raw_path = Path(manifest["raw_file"])
        payload = raw_path.read_bytes()
        actual_checksum = sha256_hex(payload)
        if actual_checksum != manifest["raw_sha256"]:
            all_anomalies.append(
                dataset_issue(
                    manifest,
                    rule="CHECKSUM_MISMATCH",
                    reason="Raw payload checksum differs from the immutable ingestion manifest.",
                    evidence={
                        "expected_sha256": manifest["raw_sha256"],
                        "actual_sha256": actual_checksum,
                        "raw_file": str(raw_path),
                    },
                )
            )
            blocked_symbols.append(manifest["symbol"])
            symbol_summaries.append(
                {
                    "symbol": manifest["symbol"],
                    "rows": 0,
                    "anomalies": 1,
                    "quarantined_rows": 0,
                    "status": "FAIL",
                }
            )
            coverage_matrix[manifest["symbol"]] = {
                "status": "FAIL",
                "reason": "CHECKSUM_MISMATCH",
            }
            dataset_statistics[manifest["symbol"]] = None
            continue
        structure_issues, observed_rows = validate_structure(manifest, payload)
        if structure_issues:
            all_anomalies.extend(structure_issues)
            blocked_symbols.append(manifest["symbol"])
            symbol_summaries.append(
                {
                    "symbol": manifest["symbol"],
                    "rows": observed_rows,
                    "anomalies": len(structure_issues),
                    "quarantined_rows": 0,
                    "status": "FAIL",
                }
            )
            coverage_matrix[manifest["symbol"]] = {
                "status": "FAIL",
                "reason": "STRUCTURAL_VALIDATION_FAILED",
                "observed_rows": observed_rows,
            }
            dataset_statistics[manifest["symbol"]] = None
            total_rows += observed_rows
            continue
        rows = yahoo_rows(payload)
        anomalies, quarantine = validate_rows(manifest, rows)
        all_anomalies.extend(anomalies)
        all_quarantine.extend(quarantine)
        total_rows += len(rows)
        coverage_matrix[manifest["symbol"]] = coverage_summary(
            manifest, rows, len(quarantine)
        )
        dataset_statistics[manifest["symbol"]] = summary_statistics(rows)
        symbol_summaries.append(
            {
                "symbol": manifest["symbol"],
                "rows": len(rows),
                "anomalies": len(anomalies),
                "quarantined_rows": len(quarantine),
                "status": "PASS_WITH_WARNINGS" if anomalies else "PASS",
            }
        )

    warning_rows = {
        (item["symbol"], item["trade_date"])
        for item in all_anomalies
        if item["severity"] == "WARN"
    }
    status = "FAIL" if blocked_symbols else (
        "PASS_WITH_WARNINGS" if all_anomalies else "PASS"
    )
    report = {
        "status": status,
        "phase": "Phase 4 - Raw validation",
        "validation_id": validation_id,
        "validated_at": datetime.now(UTC).isoformat(),
        "input_run_id": run_manifest["run_id"],
        "input_manifest": str(run_manifest_path),
        "source": run_manifest["source"],
        "interval": run_manifest["interval"],
        "symbols": symbol_summaries,
        "summary": {
            "total_rows": total_rows,
            "anomalies": len(all_anomalies),
            "quarantined_rows": len(all_quarantine),
            "warning_rows": len(warning_rows),
            "blocked_symbols": blocked_symbols,
        },
        "policy": {
            "raw_mutated": False,
            "quarantined_rows_must_not_enter_normalization": True,
            "zero_volume_action": "retain_for_phase6_reconciliation",
            "tick_size_check": "deferred_pending_official_time-aware_rule",
        },
    }
    write_new(output_dir / "anomaly_ledger.jsonl", jsonl_bytes(all_anomalies))
    write_new(output_dir / "quarantine.jsonl", jsonl_bytes(all_quarantine))
    write_new(output_dir / "coverage_matrix.json", json_bytes(coverage_matrix))
    write_new(output_dir / "summary_statistics.json", json_bytes(dataset_statistics))
    write_new(output_dir / "validation_report.json", json_bytes(report))
    return output_dir, report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-manifest", type=Path, required=True)
    parser.add_argument(
        "--output-root",
        type=Path,
        default=PROCESSED_REPORTS,
        help="Ignored private validation-artifact root.",
    )
    parser.add_argument("--validation-id", help="Immutable id; defaults to UTC timestamp.")
    args = parser.parse_args()

    now = datetime.now(UTC)
    validation_id = args.validation_id or f"validation-{now.strftime('%Y%m%dT%H%M%S%fZ')}"
    output_dir, report = validate_run(
        args.run_manifest,
        output_root=args.output_root,
        validation_id=validation_id,
    )
    print(output_dir)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["status"] != "FAIL" else 1


if __name__ == "__main__":
    raise SystemExit(main())
