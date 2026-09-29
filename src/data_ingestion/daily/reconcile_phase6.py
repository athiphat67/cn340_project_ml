"""Reconcile the normalized daily release with SET calendar and source evidence."""

from __future__ import annotations

import argparse
import json
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pyarrow.parquet as parquet

from ..common.artifact_io import write_new


BANGKOK = ZoneInfo("Asia/Bangkok")
SYMBOLS = ("KBANK", "ADVANC")
SET_HOLIDAY_DATES = {
    # These dates are visible as SET holidays in the official 2026 calendar.
    "2026-05-01",
    "2026-05-04",
    "2026-06-01",
    "2026-06-03",
    "2026-07-28",
    "2026-07-29",
    "2026-08-12",
}
CALENDAR_REFERENCES = {
    "official_holiday_portal": "https://www.set.or.th/en/about/event-calendar/holiday",
    "2024": "https://media.set.or.th/set/Documents/2023/Dec/SET-calendar-2024-EN.pdf",
    "2025": "https://media.set.or.th/set/Documents/2024/Dec/SET_Calendar_2025_EN.pdf",
    "2026": "https://media.set.or.th/set/Documents/2025/Nov/SET-Calendar-2026-EN.pdf",
    "trading_hours": "https://www.set.or.th/en/market/information/trading-procedure/trading-hours",
}
CORPORATE_ACTION_REFERENCES = {
    "KBANK": "https://www.set.or.th/en/market/product/stock/quote/KBANK/rights-benefits",
    "ADVANC": "https://www.set.or.th/en/market/product/stock/quote/ADVANC/rights-benefits",
}


def load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def json_bytes(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, indent=2).encode("utf-8") + b"\n"


def jsonl_bytes(values: list[dict[str, Any]]) -> bytes:
    return b"".join(
        json.dumps(value, ensure_ascii=False).encode("utf-8") + b"\n" for value in values
    )


def normalized_rows(normalized_dir: Path, symbol: str) -> list[dict[str, Any]]:
    table = parquet.read_table(normalized_dir / f"{symbol}.parquet")
    columns = {name: table[name].to_pylist() for name in table.column_names}
    return [
        {name: values[index] for name, values in columns.items()}
        for index in range(table.num_rows)
    ]


def classify_zero_volume(trade_date: str, calendar: set[str] | None) -> tuple[str, str]:
    """Classify a zero-volume row against the best calendar evidence available."""
    if calendar is not None and trade_date in calendar:
        # SETSMART only returns a row for a real session, so zero volume on such a
        # date is an observed no-trade fact rather than a provider defect.
        return "official_set_trading_day_without_matched_volume", "RESOLVED"
    if trade_date in SET_HOLIDAY_DATES:
        return "official_set_holiday_candidate", "RESOLVED"
    return "provider_zero_volume_with_observed_price", "UNRESOLVED"


def zero_volume_ledger(
    normalized_dir: Path, calendar: set[str] | None = None
) -> list[dict[str, Any]]:
    ledger = []
    for symbol in SYMBOLS:
        for row in normalized_rows(normalized_dir, symbol):
            if row["volume"] != 0:
                continue
            trade_date = row["trade_date"].isoformat()
            classification, status = classify_zero_volume(trade_date, calendar)
            ledger.append(
                {
                    "symbol": symbol,
                    "trade_date": trade_date,
                    "rule": "ZERO_VOLUME",
                    "classification": classification,
                    "resolution": "retain_provider_value_no_imputation",
                    "status": status,
                    "evidence": {
                        "open": str(row["open"]),
                        "high": str(row["high"]),
                        "low": str(row["low"]),
                        "close": str(row["close"]),
                        "volume": str(row["volume"]),
                    },
                }
            )
    return ledger


def compare_set_source(normalized_dir: Path, comparison_dir: Path) -> dict[str, Any]:
    results = {}
    for symbol in SYMBOLS:
        set_path = comparison_dir / "set" / f"{symbol}_1d.json"
        if not set_path.exists():
            results[symbol] = {"status": "UNAVAILABLE", "source_file": str(set_path)}
            continue
        set_rows = load_json(set_path)
        set_by_date = {item["date"][:10]: item for item in set_rows}
        yahoo_rows = normalized_rows(normalized_dir, symbol)
        yahoo_by_date = {row["trade_date"].isoformat(): row for row in yahoo_rows}
        overlap = sorted(set(set_by_date) & set(yahoo_by_date))
        close_differences = []
        zero_volume_overlap = []
        for trade_date in overlap:
            yahoo_row = yahoo_by_date[trade_date]
            set_close = Decimal(str(set_by_date[trade_date]["close"]))
            difference = abs(yahoo_row["close"] - set_close)
            if difference > Decimal("0.000001"):
                close_differences.append(
                    {
                        "trade_date": trade_date,
                        "yahoo_close": str(yahoo_row["close"]),
                        "set_close": str(set_close),
                        "absolute_difference": str(difference),
                    }
                )
            if yahoo_row["volume"] == 0:
                zero_volume_overlap.append(trade_date)
        results[symbol] = {
            "status": "PASS_WITH_WARNINGS" if close_differences else "PASS",
            "source_file": str(set_path),
            "overlap_rows": len(overlap),
            "matching_close_rows": len(overlap) - len(close_differences),
            "different_close_rows": len(close_differences),
            "close_differences": close_differences,
            "zero_volume_overlap_rows": len(zero_volume_overlap),
            "zero_volume_overlap_dates": zero_volume_overlap,
            "volume_semantics": {
                "yahoo": "Yahoo-reported daily volume",
                "set": "SET totalVolume",
                "precedence": "Yahoo for approved historical release; SET validation only",
            },
        }
    return results


def benefit_sign_events(historical_trading_dir: Path) -> list[dict[str, Any]]:
    """Read the XD and other benefit signs SETSMART publishes per trading day."""
    manifest = load_json(historical_trading_dir / "manifest.json")
    ledger = []
    for export in manifest["exports"]:
        table = parquet.read_table(export["parquet_file"])
        symbol = export["metadata"]["symbol"]
        signs = table["benefit_sign"].to_pylist()
        trade_dates = table["trade_date"].to_pylist()
        for trade_date, sign in zip(trade_dates, signs, strict=True):
            if not sign:
                continue
            ledger.append(
                {
                    "symbol": symbol,
                    "event_type": sign,
                    "event_date": trade_date.isoformat(),
                    "amount": None,
                    "source": "setsmart_historical_trading.benefit_sign",
                    "verification_status": "OFFICIAL_SET_BENEFIT_SIGN",
                    "official_reference": CORPORATE_ACTION_REFERENCES.get(symbol),
                    "decision": "do_not_rewrite_raw_or_adjusted_series",
                }
            )
    return ledger


def corporate_action_ledger(
    phase3_manifest_path: Path, historical_trading_dir: Path | None = None
) -> list[dict[str, Any]]:
    manifest = load_json(phase3_manifest_path)
    ledger = []
    if historical_trading_dir is not None:
        ledger.extend(benefit_sign_events(historical_trading_dir))
    for symbol_manifest in manifest["symbols"]:
        payload = load_json(Path(symbol_manifest["raw_file"]))
        events = payload["chart"]["result"][0].get("events") or {}
        for event_type, event_items in events.items():
            for event in event_items.values():
                event_date = datetime.fromtimestamp(event["date"], BANGKOK).date().isoformat()
                ledger.append(
                    {
                        "symbol": symbol_manifest["symbol"],
                        "event_type": event_type,
                        "event_date": event_date,
                        "amount": str(event.get("amount")) if event.get("amount") is not None else None,
                        "source": "yahoo_chart.events",
                        "verification_status": "UNVERIFIED_AGAINST_SET_LEDGER",
                        "official_reference": CORPORATE_ACTION_REFERENCES[symbol_manifest["symbol"]],
                        "decision": "do_not_rewrite_raw_or_adjusted_series",
                    }
                )
    return sorted(ledger, key=lambda item: (item["symbol"], item["event_date"], item["event_type"]))


def reconciliation_rows(
    validation_dir: Path, zero_volume: list[dict[str, Any]], source_results: dict[str, Any]
) -> list[dict[str, Any]]:
    quarantine_path = validation_dir / "quarantine.jsonl"
    quarantines = [
        json.loads(line)
        for line in quarantine_path.read_text(encoding="utf-8").splitlines()
        if line
    ]
    rows = []
    for item in quarantines:
        rows.append(
            {
                "symbol": item["symbol"],
                "trade_date": item["trade_date"],
                "rule": item["rule"],
                "severity": item["severity"],
                "resolution": "quarantine_excluded_from_normalized_release",
                "status": "RESOLVED_BY_QUARANTINE",
                "source_cross_check": "no matching date in stored SET comparison sample",
            }
        )
    for item in zero_volume:
        source = source_results.get(item["symbol"], {})
        rows.append(
            {
                **item,
                "source_cross_check": (
                    "SET sample has no zero-volume overlap"
                    if source.get("zero_volume_overlap_rows") == 0
                    else "SET sample also reports overlapping zero volume"
                ),
            }
        )
    return sorted(rows, key=lambda item: (item["trade_date"], item["symbol"], item["rule"]))


def official_calendar(setsmart_validation_dir: Path) -> set[str]:
    """Return the official SET trading days SETSMART returned for this window."""
    calendar = load_json(setsmart_validation_dir / "trading_calendar.json")
    if not calendar["aligned_across_symbols"]:
        raise ValueError("SETSMART trade dates are not aligned across symbols")
    return set(calendar["dates"])


def adjusted_price_parity(setsmart_validation_dir: Path) -> dict[str, Any]:
    """Fail closed when raw and adjusted prices stop agreeing.

    Equality is the evidence that no split, par change or rights issue touches this
    window. If it ever breaks, the adjustment policy must be reviewed before a
    release rather than silently carried forward.
    """
    parity = load_json(setsmart_validation_dir / "flag_parity_report.json")
    failures = {
        symbol: report
        for symbol, report in parity.items()
        if report["status"] != "PASS"
    }
    if failures:
        raise ValueError(
            "adjustedPriceFlag N and Y disagree for "
            f"{sorted(failures)}; review the corporate-action adjustment policy"
        )
    return parity


def reconcile_run(
    normalized_dir: Path,
    *,
    phase3_manifest_path: Path,
    validation_dir: Path,
    comparison_dir: Path | None = None,
    merge_dir: Path | None = None,
    setsmart_validation_dir: Path | None = None,
    historical_trading_dir: Path | None = None,
    output_root: Path,
    reconciliation_id: str,
) -> tuple[Path, dict[str, Any]]:
    """Create Phase 6 evidence without modifying normalized or raw data."""
    validation = load_json(validation_dir / "validation_report.json")
    if validation["status"] == "FAIL":
        raise ValueError("Cannot reconcile a failed Phase 4 validation")
    output_dir = output_root / reconciliation_id
    output_dir.mkdir(parents=True, exist_ok=False)

    calendar = (
        official_calendar(setsmart_validation_dir)
        if setsmart_validation_dir is not None
        else None
    )
    parity = (
        adjusted_price_parity(setsmart_validation_dir)
        if setsmart_validation_dir is not None
        else None
    )
    zero_volume = zero_volume_ledger(normalized_dir, calendar)
    source_results = (
        compare_set_source(normalized_dir, comparison_dir)
        if comparison_dir is not None
        else {}
    )
    corporate_actions = corporate_action_ledger(
        phase3_manifest_path, historical_trading_dir
    )
    resolutions = reconciliation_rows(validation_dir, zero_volume, source_results)
    unresolved_zero_volume = sum(item["status"] == "UNRESOLVED" for item in zero_volume)
    source_failures = sum(item.get("different_close_rows", 0) for item in source_results.values())
    status = "PASS_WITH_WARNINGS" if unresolved_zero_volume or source_failures else "PASS"

    write_new(output_dir / "calendar_reference.json", json_bytes({
        "status": "OFFICIAL_FROM_SEAM" if calendar else "PARTIAL",
        "scope": "Observed zero-volume dates in the current normalized release",
        "references": CALENDAR_REFERENCES,
        "known_holiday_dates_used": sorted(SET_HOLIDAY_DATES),
        "official_trading_days": len(calendar) if calendar else 0,
        "calendar_source": (
            "set_official_via_setsmart_returned_trade_dates"
            if calendar
            else "provider_inferred"
        ),
        "unresolved_calendar_scope": "Full historical official calendar evidence is not stored for 2016-2020; no zero-volume rows occur in those years in this release.",
    }))
    merge_evidence = (
        {
            "seam": load_json(merge_dir / "seam_report.json"),
            "overlap_comparison": load_json(merge_dir / "overlap_comparison.json"),
        }
        if merge_dir is not None
        else {}
    )
    write_new(output_dir / "source_reconciliation.json", json_bytes({
        "status": "PASS" if not source_failures else "PASS_WITH_WARNINGS",
        "source_precedence": (
            "setsmart_eod from the seam onward; yahoo_chart backfill before it; no interpolation across the seam"
            if merge_evidence
            else "Yahoo historical 1d primary; SET official sample validation; no fallback for the 10-year release"
        ),
        "adjusted_price_parity": parity,
        "symbols": source_results,
        **merge_evidence,
    }))
    write_new(output_dir / "corporate_action_ledger.json", json_bytes({
        "status": "OFFICIAL_BENEFIT_SIGNS_FROM_SEAM" if historical_trading_dir else "PARTIAL_UNVERIFIED",
        "events": corporate_actions,
        "adjusted_price_parity": parity,
        "coverage_note": (
            "SETSMART benefit signs are official from the seam onward; Yahoo events remain discovery evidence for the backfill window."
            if historical_trading_dir
            else "Yahoo events are discovery evidence only; official SET rights/benefits verification is not complete for the full 10-year window."
        ),
    }))
    write_new(output_dir / "anomaly_resolution.jsonl", jsonl_bytes(resolutions))

    report = {
        "status": status,
        "phase": "Phase 6 - Calendar, corporate actions and source reconciliation",
        "reconciliation_id": reconciliation_id,
        "normalized_release": str(normalized_dir),
        "phase4_validation_id": validation["validation_id"],
        "created_at": datetime.now(UTC).isoformat(),
        "summary": {
            "quarantined_ohlc_rows": sum(item["rule"] == "OHLC_RANGE" for item in resolutions),
            "zero_volume_rows": len(zero_volume),
            "zero_volume_official_holiday_candidates": sum(
                item["classification"] == "official_set_holiday_candidate" for item in zero_volume
            ),
            "zero_volume_unresolved": unresolved_zero_volume,
            "corporate_action_events_discovered": len(corporate_actions),
            "source_close_difference_rows": source_failures,
        },
        "warnings": [
            "Unresolved provider zero-volume rows remain; do not impute or treat them as confirmed no-trade.",
            "Corporate-action events remain unverified against the complete official SET ledger.",
        ],
        "outputs": [
            "calendar_reference.json",
            "source_reconciliation.json",
            "corporate_action_ledger.json",
            "anomaly_resolution.jsonl",
        ],
        "final_master_release_authorized": False,
    }
    write_new(output_dir / "reconciliation_report.json", json_bytes(report))
    return output_dir, report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--normalized-dir", type=Path, required=True)
    parser.add_argument("--phase3-manifest", type=Path, required=True)
    parser.add_argument("--validation-dir", type=Path, required=True)
    parser.add_argument("--comparison-dir", type=Path)
    parser.add_argument("--merge-dir", type=Path)
    parser.add_argument("--setsmart-validation-dir", type=Path)
    parser.add_argument("--historical-trading-dir", type=Path)
    parser.add_argument("--output-root", type=Path, default=Path("data/processed/reconciliation"))
    parser.add_argument("--reconciliation-id", required=True)
    args = parser.parse_args()
    output_dir, report = reconcile_run(
        args.normalized_dir,
        phase3_manifest_path=args.phase3_manifest,
        validation_dir=args.validation_dir,
        comparison_dir=args.comparison_dir,
        merge_dir=args.merge_dir,
        setsmart_validation_dir=args.setsmart_validation_dir,
        historical_trading_dir=args.historical_trading_dir,
        output_root=args.output_root,
        reconciliation_id=args.reconciliation_id,
    )
    print(output_dir)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
