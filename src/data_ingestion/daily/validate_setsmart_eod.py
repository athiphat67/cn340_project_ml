"""Validate one SETSMART EOD raw run without changing provider data.

This module covers Data Phase 3 (schema and data type check) and Data Phase 4
(data quality check) of the V1.1 plan. It re-reads every payload from disk so the
evidence is independent of whatever ``fetch_setsmart_eod`` observed at request time.
"""

from __future__ import annotations

import argparse
import json
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from ..common.artifact_io import write_new
from .fetch_setsmart_eod import sha256_hex


SOURCE_NAME = "setsmart_eod"
CANONICAL_FLAG = "N"
# The 22 fields of API Specification V1.0; every record must carry all of them.
RECORD_FIELDS = (
    "date",
    "symbol",
    "securityType",
    "adjustedPriceFlag",
    "prior",
    "open",
    "high",
    "low",
    "close",
    "average",
    "aomVolume",
    "aomValue",
    "trVolume",
    "trValue",
    "totalVolume",
    "totalValue",
    "pe",
    "pbv",
    "bvps",
    "dividendYield",
    "marketCap",
    "volumeTurnover",
)
PRICE_FIELDS = ("open", "high", "low", "close")
NON_NULL_FIELDS = (*PRICE_FIELDS, "totalVolume")
# Fields the provider may legitimately leave null; see DATA_DICTIONARY.md.
NULLABLE_FIELDS = (
    "prior",
    "average",
    "trVolume",
    "trValue",
    "pe",
    "pbv",
    "bvps",
    "dividendYield",
    "marketCap",
    "volumeTurnover",
)
# Fields that must be identical between adjustedPriceFlag N and Y while the two
# securities in scope have no split, par change or rights issue.
PARITY_FIELDS = (*PRICE_FIELDS, "totalVolume", "aomVolume")
# SET applies a 30% ceiling and floor to ordinary trading.
CEILING_RATIO = Decimal("0.30")


def json_bytes(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, indent=2).encode("utf-8") + b"\n"


def jsonl_bytes(values: list[dict[str, Any]]) -> bytes:
    return b"".join(
        json.dumps(value, ensure_ascii=False).encode("utf-8") + b"\n" for value in values
    )


def load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def parse_records(payload: bytes) -> list[dict[str, Any]]:
    """Parse a SETSMART payload without ever routing a price through ``float``."""
    return json.loads(payload.decode("utf-8"), parse_float=Decimal)


def display(value: Any) -> Any:
    return str(value) if isinstance(value, Decimal) else value


def row_issue(
    symbol_manifest: dict[str, Any],
    flag: str,
    trade_date: str | None,
    *,
    rule: str,
    severity: str,
    action: str,
    reason: str,
    evidence: dict[str, Any],
) -> dict[str, Any]:
    return {
        "symbol": symbol_manifest["symbol"],
        "source_symbol": symbol_manifest["source_symbol"],
        "source": SOURCE_NAME,
        "interval": symbol_manifest["interval"],
        "adjusted_price_flag": flag,
        "trade_date": trade_date,
        "rule": rule,
        "severity": severity,
        "action": action,
        "reason": reason,
        "evidence": {key: display(value) for key, value in evidence.items()},
    }


def validate_structure(
    symbol_manifest: dict[str, Any], flag: str, records: Any
) -> list[dict[str, Any]]:
    """Return blocking Data Phase 3 issues for one payload."""
    issues = []
    if not isinstance(records, list) or not records:
        return [
            row_issue(
                symbol_manifest,
                flag,
                None,
                rule="SCHEMA_INVALID",
                severity="FAIL",
                action="BLOCK_DATASET",
                reason="Payload is not a non-empty JSON array of EOD records.",
                evidence={"payload_type": type(records).__name__},
            )
        ]

    missing_fields: dict[str, list[str]] = {}
    for record in records:
        absent = [field for field in RECORD_FIELDS if field not in record]
        if absent:
            missing_fields[str(record.get("date"))] = absent
    if missing_fields:
        issues.append(
            row_issue(
                symbol_manifest,
                flag,
                None,
                rule="SCHEMA_DRIFT",
                severity="FAIL",
                action="BLOCK_DATASET",
                reason="One or more records omit a field required by API Specification V1.0.",
                evidence={"missing_fields": missing_fields},
            )
        )
        return issues

    bad_dates = [record["date"] for record in records if not is_iso_date(record["date"])]
    if bad_dates:
        issues.append(
            row_issue(
                symbol_manifest,
                flag,
                None,
                rule="DATE_FORMAT",
                severity="FAIL",
                action="BLOCK_DATASET",
                reason="Trade dates are not all ISO YYYY-MM-DD strings.",
                evidence={"examples": bad_dates[:5], "count": len(bad_dates)},
            )
        )

    wrong_symbols = sorted({record["symbol"] for record in records} - {symbol_manifest["source_symbol"]})
    if wrong_symbols:
        issues.append(
            row_issue(
                symbol_manifest,
                flag,
                None,
                rule="IDENTITY_MISMATCH",
                severity="FAIL",
                action="BLOCK_DATASET",
                reason="Payload contains records for a symbol other than the requested one.",
                evidence={"unexpected_symbols": wrong_symbols},
            )
        )

    wrong_types = sorted({record["securityType"] for record in records} - {"CS"})
    if wrong_types:
        issues.append(
            row_issue(
                symbol_manifest,
                flag,
                None,
                rule="SECURITY_TYPE",
                severity="FAIL",
                action="BLOCK_DATASET",
                reason="Only common shares (CS) are in scope for this contract.",
                evidence={"unexpected_security_types": wrong_types},
            )
        )

    wrong_flags = sorted({record["adjustedPriceFlag"] for record in records} - {flag})
    if wrong_flags:
        issues.append(
            row_issue(
                symbol_manifest,
                flag,
                None,
                rule="ADJUSTED_FLAG_MISMATCH",
                severity="FAIL",
                action="BLOCK_DATASET",
                reason="Records do not all carry the requested adjustedPriceFlag.",
                evidence={"unexpected_flags": wrong_flags},
            )
        )

    non_decimal = {
        field: type(record[field]).__name__
        for record in records
        for field in (*PRICE_FIELDS, "totalVolume")
        if record[field] is not None and not isinstance(record[field], (Decimal, int))
    }
    if non_decimal:
        issues.append(
            row_issue(
                symbol_manifest,
                flag,
                None,
                rule="PRECISION_LOSS",
                severity="FAIL",
                action="BLOCK_DATASET",
                reason="A price or volume was parsed as a binary float instead of a Decimal.",
                evidence={"fields": non_decimal},
            )
        )

    dates = [record["date"] for record in records]
    duplicates = len(dates) - len(set(dates))
    if duplicates:
        issues.append(
            row_issue(
                symbol_manifest,
                flag,
                None,
                rule="DUPLICATE_TRADE_DATE",
                severity="FAIL",
                action="BLOCK_DATASET",
                reason="Source-level primary key symbol + trade_date is not unique.",
                evidence={"duplicate_count": duplicates},
            )
        )
    if any(current <= previous for previous, current in zip(dates, dates[1:])):
        issues.append(
            row_issue(
                symbol_manifest,
                flag,
                None,
                rule="TRADE_DATE_ORDER",
                severity="FAIL",
                action="BLOCK_DATASET",
                reason="Trade dates are not strictly chronological.",
                evidence={"rows": len(dates)},
            )
        )
    return issues


def is_iso_date(value: Any) -> bool:
    if not isinstance(value, str):
        return False
    try:
        date.fromisoformat(value)
    except ValueError:
        return False
    return len(value) == 10


def validate_rows(
    symbol_manifest: dict[str, Any], flag: str, records: list[dict[str, Any]]
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Return Data Phase 4 anomalies and the rows that must not enter normalization."""
    anomalies: list[dict[str, Any]] = []
    quarantine: list[dict[str, Any]] = []

    def fail(record: dict[str, Any], rule: str, reason: str, evidence: dict[str, Any]) -> None:
        issue = row_issue(
            symbol_manifest,
            flag,
            record["date"],
            rule=rule,
            severity="FAIL",
            action="QUARANTINE",
            reason=reason,
            evidence=evidence,
        )
        anomalies.append(issue)
        quarantine.append(issue)

    def warn(record: dict[str, Any], rule: str, reason: str, evidence: dict[str, Any]) -> None:
        anomalies.append(
            row_issue(
                symbol_manifest,
                flag,
                record["date"],
                rule=rule,
                severity="WARN",
                action="REVIEW",
                reason=reason,
                evidence=evidence,
            )
        )

    previous: dict[str, Any] | None = None
    for record in records:
        ohlcv = {field: record[field] for field in NON_NULL_FIELDS}
        if any(value is None for value in ohlcv.values()):
            fail(
                record,
                "NULL_OHLCV",
                "A required OHLC or volume value is null.",
                ohlcv,
            )
            previous = record
            continue

        open_price, high, low, close = (record[field] for field in PRICE_FIELDS)
        if min(open_price, high, low, close) <= 0:
            fail(
                record,
                "NUMERIC_DOMAIN",
                "A price is zero or negative.",
                ohlcv,
            )
        elif high < max(open_price, close, low) or low > min(open_price, close, high):
            fail(
                record,
                "OHLC_RANGE",
                "Row violates low <= open,close <= high.",
                ohlcv,
            )

        total_volume = record["totalVolume"]
        aom_volume = record["aomVolume"] or Decimal(0)
        if total_volume < 0:
            fail(
                record,
                "NEGATIVE_VOLUME",
                "totalVolume is negative.",
                {"totalVolume": total_volume},
            )
        elif total_volume < aom_volume:
            fail(
                record,
                "VOLUME_DECOMPOSITION",
                "totalVolume is smaller than aomVolume, so the volume unit is inconsistent.",
                {"totalVolume": total_volume, "aomVolume": aom_volume},
            )

        # A SETSMART row exists only for an actual trading day, so zero volume is a
        # fact about the session rather than a provider defect. It is recorded, not
        # quarantined; see Data Phase 4 of MASTER_DATASET_V1_1_PLAN.md.
        if total_volume == 0:
            warn(
                record,
                "ZERO_VOLUME_TRADING_DAY",
                "Official trading day with no matched volume; retained as observed fact.",
                {"totalVolume": total_volume},
            )

        if previous is not None and previous["close"] is not None and previous["close"] > 0:
            move = abs(close / previous["close"] - 1)
            if move > CEILING_RATIO:
                warn(
                    record,
                    "PRICE_JUMP",
                    "Close moved more than the 30% SET ceiling against the previous session.",
                    {
                        "close": close,
                        "previous_close": previous["close"],
                        "absolute_move": move,
                    },
                )
            if record["prior"] is not None and record["prior"] != previous["close"]:
                warn(
                    record,
                    "PRIOR_DISCONTINUITY",
                    "Provider prior differs from the previous session close; expect a corporate action.",
                    {
                        "prior": record["prior"],
                        "previous_close": previous["close"],
                        "previous_trade_date": previous["date"],
                    },
                )

        bvps, pbv = record["bvps"], record["pbv"]
        if bvps is not None and pbv is not None and bvps > 0 and pbv > 0:
            implied = bvps * pbv
            # pbv is published to two decimals, so allow a 2% band before flagging.
            if abs(implied / close - 1) > Decimal("0.02"):
                warn(
                    record,
                    "PRICE_UNIT_SANITY",
                    "close differs from bvps x pbv by more than 2%; check the price unit.",
                    {"close": close, "bvps": bvps, "pbv": pbv, "implied_close": implied},
                )
        previous = record
    return anomalies, quarantine


def flag_parity(
    symbol_manifest: dict[str, Any], payloads: dict[str, list[dict[str, Any]]]
) -> dict[str, Any]:
    """Compare adjustedPriceFlag N against Y; any difference means a capital change."""
    if set(payloads) != {"N", "Y"}:
        return {
            "status": "UNAVAILABLE",
            "symbol": symbol_manifest["symbol"],
            "reason": "Both adjustedPriceFlag N and Y payloads are required for a parity check.",
            "flags_present": sorted(payloads),
        }
    unadjusted = {record["date"]: record for record in payloads["N"]}
    adjusted = {record["date"]: record for record in payloads["Y"]}
    only_unadjusted = sorted(set(unadjusted) - set(adjusted))
    only_adjusted = sorted(set(adjusted) - set(unadjusted))
    differences = []
    for trade_date in sorted(set(unadjusted) & set(adjusted)):
        mismatched = {
            field: {
                "unadjusted": display(unadjusted[trade_date][field]),
                "adjusted": display(adjusted[trade_date][field]),
            }
            for field in PARITY_FIELDS
            if unadjusted[trade_date][field] != adjusted[trade_date][field]
        }
        if mismatched:
            differences.append({"trade_date": trade_date, "fields": mismatched})
    status = "PASS" if not (differences or only_unadjusted or only_adjusted) else "FAIL"
    return {
        "status": status,
        "symbol": symbol_manifest["symbol"],
        "compared_fields": list(PARITY_FIELDS),
        "compared_rows": len(set(unadjusted) & set(adjusted)),
        "difference_rows": len(differences),
        "differences": differences,
        "dates_only_in_unadjusted": only_unadjusted,
        "dates_only_in_adjusted": only_adjusted,
        "interpretation": (
            "raw equals adjusted, so no split, par change or rights issue affects this window"
            if status == "PASS"
            else "a capital change exists; the V1.1 adjustment policy must be reviewed before release"
        ),
    }


def coverage_summary(
    symbol_manifest: dict[str, Any], records: list[dict[str, Any]], quarantined: int
) -> dict[str, Any]:
    dates = [record["date"] for record in records]
    return {
        "status": "PASS_WITH_WARNINGS" if quarantined else "PASS",
        "requested_start_date": symbol_manifest["requested_coverage"]["start_date"],
        "requested_end_date": symbol_manifest["requested_coverage"]["end_date"],
        "actual_start_date": min(dates) if dates else None,
        "actual_end_date": max(dates) if dates else None,
        "rows": len(records),
        "null_ohlc_rows": sum(
            any(record[field] is None for field in NON_NULL_FIELDS) for record in records
        ),
        "zero_volume_rows": sum(record["totalVolume"] == 0 for record in records),
        "duplicate_trade_dates": len(dates) - len(set(dates)),
        "quarantined_rows": quarantined,
        "calendar_source": "set_official_via_setsmart_returned_trade_dates",
        "null_field_counts": {
            field: sum(record[field] is None for record in records)
            for field in NULLABLE_FIELDS
        },
    }


def summary_statistics(records: list[dict[str, Any]]) -> dict[str, dict[str, str | None]]:
    statistics = {}
    for field in (*PRICE_FIELDS, "totalVolume"):
        values = [record[field] for record in records if record[field] is not None]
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
    """Validate a SETSMART ingestion run and write immutable Phase 3-4 evidence."""
    run_manifest = load_json(run_manifest_path)
    if run_manifest.get("source") != SOURCE_NAME:
        raise ValueError(f"Run manifest is not a {SOURCE_NAME} run")
    output_dir = output_root / validation_id
    output_dir.mkdir(parents=True, exist_ok=False)

    all_anomalies: list[dict[str, Any]] = []
    all_quarantine: list[dict[str, Any]] = []
    symbol_summaries: list[dict[str, Any]] = []
    coverage_matrix: dict[str, Any] = {}
    dataset_statistics: dict[str, Any] = {}
    parity_reports: dict[str, Any] = {}
    trading_calendar: dict[str, list[str]] = {}
    blocked_symbols: list[str] = []
    total_rows = 0

    for symbol_manifest in run_manifest["symbols"]:
        symbol = symbol_manifest["symbol"]
        payloads: dict[str, list[dict[str, Any]]] = {}
        symbol_blocked = False
        for request in symbol_manifest["requests"]:
            flag = request["adjusted_price_flag"]
            raw_path = Path(request["raw_file"])
            payload = raw_path.read_bytes()
            actual_checksum = sha256_hex(payload)
            if actual_checksum != request["raw_sha256"]:
                all_anomalies.append(
                    row_issue(
                        symbol_manifest,
                        flag,
                        None,
                        rule="CHECKSUM_MISMATCH",
                        severity="FAIL",
                        action="BLOCK_DATASET",
                        reason="Raw payload checksum differs from the immutable ingestion manifest.",
                        evidence={
                            "expected_sha256": request["raw_sha256"],
                            "actual_sha256": actual_checksum,
                            "raw_file": str(raw_path),
                        },
                    )
                )
                symbol_blocked = True
                continue
            records = parse_records(payload)
            structure_issues = validate_structure(symbol_manifest, flag, records)
            if structure_issues:
                all_anomalies.extend(structure_issues)
                symbol_blocked = True
                continue
            payloads[flag] = records
            if flag == CANONICAL_FLAG:
                anomalies, quarantine = validate_rows(symbol_manifest, flag, records)
                all_anomalies.extend(anomalies)
                all_quarantine.extend(quarantine)
                total_rows += len(records)
                coverage_matrix[symbol] = coverage_summary(
                    symbol_manifest, records, len(quarantine)
                )
                dataset_statistics[symbol] = summary_statistics(records)
                trading_calendar[symbol] = [record["date"] for record in records]

        parity = flag_parity(symbol_manifest, payloads)
        parity_reports[symbol] = parity
        if parity["status"] == "FAIL":
            all_anomalies.append(
                row_issue(
                    symbol_manifest,
                    "N|Y",
                    None,
                    rule="ADJUSTED_PRICE_PARITY",
                    severity="FAIL",
                    action="BLOCK_DATASET",
                    reason="Unadjusted and adjusted prices differ, so a capital change exists.",
                    evidence={"difference_rows": parity["difference_rows"]},
                )
            )
            symbol_blocked = True

        if symbol_blocked:
            blocked_symbols.append(symbol)
            coverage_matrix.setdefault(symbol, {"status": "FAIL"})
            dataset_statistics.setdefault(symbol, None)
        symbol_summaries.append(
            {
                "symbol": symbol,
                "rows": len(payloads.get(CANONICAL_FLAG, [])),
                "anomalies": sum(item["symbol"] == symbol for item in all_anomalies),
                "quarantined_rows": sum(item["symbol"] == symbol for item in all_quarantine),
                "adjusted_price_parity": parity["status"],
                "status": "FAIL"
                if symbol_blocked
                else ("PASS_WITH_WARNINGS" if all_anomalies else "PASS"),
            }
        )

    calendars = {symbol: dates for symbol, dates in trading_calendar.items()}
    shared_calendar = sorted(set().union(*calendars.values())) if calendars else []
    calendar_aligned = all(dates == shared_calendar for dates in calendars.values())
    if calendars and not calendar_aligned:
        all_anomalies.append(
            {
                "symbol": None,
                "source": SOURCE_NAME,
                "rule": "CALENDAR_MISALIGNED",
                "severity": "FAIL",
                "action": "BLOCK_DATASET",
                "reason": "SET runs one calendar, so every in-scope symbol must return the same trade dates.",
                "evidence": {
                    symbol: len(dates) for symbol, dates in calendars.items()
                },
            }
        )
        blocked_symbols.extend(symbol for symbol in calendars if symbol not in blocked_symbols)

    status = (
        "FAIL"
        if blocked_symbols
        else ("PASS_WITH_WARNINGS" if all_anomalies else "PASS")
    )
    report = {
        "status": status,
        "phase": "Data Phase 3-4 - SETSMART schema, datatype and quality check",
        "validation_id": validation_id,
        "validated_at": datetime.now(UTC).isoformat(),
        "input_run_id": run_manifest["run_id"],
        "input_manifest": str(run_manifest_path),
        "source": SOURCE_NAME,
        "interval": run_manifest["interval"],
        "canonical_adjusted_price_flag": CANONICAL_FLAG,
        "symbols": symbol_summaries,
        "summary": {
            "total_rows": total_rows,
            "anomalies": len(all_anomalies),
            "quarantined_rows": len(all_quarantine),
            "warning_rows": sum(item["severity"] == "WARN" for item in all_anomalies),
            "blocked_symbols": sorted(set(blocked_symbols)),
            "calendar_aligned_across_symbols": calendar_aligned,
            "trading_days": len(shared_calendar),
        },
        "policy": {
            "raw_mutated": False,
            "decimal_parsing_enforced": True,
            "zero_volume_action": "retain_as_observed_no_trade_fact",
            "quarantined_rows_must_not_enter_normalization": True,
        },
    }
    write_new(output_dir / "anomaly_ledger.jsonl", jsonl_bytes(all_anomalies))
    write_new(output_dir / "quarantine.jsonl", jsonl_bytes(all_quarantine))
    write_new(output_dir / "coverage_matrix.json", json_bytes(coverage_matrix))
    write_new(output_dir / "summary_statistics.json", json_bytes(dataset_statistics))
    write_new(output_dir / "flag_parity_report.json", json_bytes(parity_reports))
    write_new(
        output_dir / "trading_calendar.json",
        json_bytes(
            {
                "calendar_source": "set_official_via_setsmart_returned_trade_dates",
                "aligned_across_symbols": calendar_aligned,
                "trading_days": len(shared_calendar),
                "start_date": shared_calendar[0] if shared_calendar else None,
                "end_date": shared_calendar[-1] if shared_calendar else None,
                "dates": shared_calendar,
            }
        ),
    )
    write_new(output_dir / "validation_report.json", json_bytes(report))
    return output_dir, report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-manifest", type=Path, required=True)
    parser.add_argument(
        "--output-root",
        type=Path,
        default=Path("data/raw/validation"),
        help="Ignored private validation-artifact root.",
    )
    parser.add_argument("--validation-id", help="Immutable id; defaults to UTC timestamp.")
    args = parser.parse_args()

    validation_id = args.validation_id or datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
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
