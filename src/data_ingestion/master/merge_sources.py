"""Merge normalized price sources into one canonical record per primary key.

Data Phase 8 of the V1.1 plan. The first matching ``data.source_precedence`` rule
wins, the SET trading calendar published by SETSMART is authoritative from the seam
onward, and nothing is ever interpolated across the seam.
"""

from __future__ import annotations

import argparse
import io
import json
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as parquet
import yaml

from ..common.artifact_io import write_new
from ..daily.normalize_setsmart_eod import statistics_schema
from ..daily.normalize_yahoo_daily import parquet_schema


SETSMART_SOURCE = "setsmart_eod"
YAHOO_SOURCE = "yahoo_chart"
# A Yahoo row on a date the official SET calendar does not contain is a provider
# artifact, not a session. V1 kept those rows and mislabelled eight trading days.
NON_TRADING_DAY = "NON_TRADING_DAY_PER_SET_CALENDAR"
SUPERSEDED = "SUPERSEDED_BY_HIGHER_PRECEDENCE_SOURCE"
OUTSIDE_WINDOW = "OUTSIDE_OBSERVATION_WINDOW"
NO_PRECEDENCE_RULE = "NO_SOURCE_PRECEDENCE_RULE"


def json_bytes(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, indent=2).encode("utf-8") + b"\n"


def jsonl_bytes(values: list[dict[str, Any]]) -> bytes:
    return b"".join(
        json.dumps(value, ensure_ascii=False).encode("utf-8") + b"\n" for value in values
    )


def load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def parse_date(value: Any, *, field: str) -> date:
    try:
        return date.fromisoformat(str(value))
    except ValueError as error:
        raise ValueError(f"{field} must be an ISO date: {value!r}") from error


def load_merge_config(config_path: Path) -> dict[str, Any]:
    """Read the symbols, observation window and source precedence from the contract."""
    config = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    data = config.get("data") or {}
    coverage = data.get("historical_coverage") or {}
    precedence = data.get("source_precedence") or []
    if not precedence:
        raise ValueError("data.source_precedence must be declared for a merged release")
    rules = []
    for rule in precedence:
        rules.append(
            {
                "source": rule["source"],
                "start_date": parse_date(rule["start_date"], field="start_date"),
                "end_date_exclusive": (
                    parse_date(rule["end_date_exclusive"], field="end_date_exclusive")
                    if rule.get("end_date_exclusive")
                    else None
                ),
            }
        )
    return {
        "contract_version": str((config.get("contract") or {}).get("version")),
        "symbols": list(data.get("symbols") or []),
        "window_start": parse_date(coverage["start_date"], field="start_date"),
        "window_end": parse_date(coverage["end_date"], field="end_date"),
        "precedence": rules,
        "config_file": str(config_path),
    }


def resolve_source(trade_date: date, rules: list[dict[str, Any]]) -> str | None:
    """Return the source that owns a trade date, or None when no rule matches."""
    for rule in rules:
        if trade_date < rule["start_date"]:
            continue
        if rule["end_date_exclusive"] and trade_date >= rule["end_date_exclusive"]:
            continue
        return rule["source"]
    return None


def seam_date(rules: list[dict[str, Any]]) -> date:
    return min(rule["start_date"] for rule in rules if rule["source"] == SETSMART_SOURCE)


def read_rows(path: Path) -> list[dict[str, Any]]:
    return parquet.read_table(path).to_pylist()


def exclusion(
    row: dict[str, Any], *, reason_code: str, detail: str
) -> dict[str, Any]:
    return {
        "symbol": row["symbol"],
        "interval": row["interval"],
        "trade_date": row["trade_date"].isoformat(),
        "source": row["source"],
        "source_symbol": row["source_symbol"],
        "reason_code": reason_code,
        "action": "EXCLUDE_FROM_MERGED_RELEASE",
        "detail": detail,
        "raw_record_id": row["raw_record_id"],
    }


def compare_overlap(
    setsmart_by_date: dict[date, dict[str, Any]],
    yahoo_by_date: dict[date, dict[str, Any]],
) -> dict[str, Any]:
    """Record what the discarded lower-precedence source said, as release evidence."""
    shared = sorted(set(setsmart_by_date) & set(yahoo_by_date))
    absent = sorted(set(setsmart_by_date) - set(yahoo_by_date))
    zero_volume = [day for day in shared if yahoo_by_date[day]["volume"] == 0]
    differences = []
    for day in shared:
        canonical = setsmart_by_date[day]
        superseded = yahoo_by_date[day]
        mismatched = {
            field: {
                "setsmart_eod": str(canonical[field]),
                "yahoo_chart": str(superseded[field]),
            }
            for field in ("open", "high", "low", "close")
            if canonical[field] != superseded[field]
        }
        if mismatched:
            differences.append(
                {
                    "trade_date": day.isoformat(),
                    "yahoo_volume": str(superseded["volume"]),
                    "yahoo_row_usable_in_v1": superseded["volume"] != 0,
                    "fields": mismatched,
                }
            )
    usable_differences = [item for item in differences if item["yahoo_row_usable_in_v1"]]
    return {
        "overlap_rows": len(shared),
        "setsmart_rows": len(setsmart_by_date),
        "yahoo_rows": len(yahoo_by_date),
        "yahoo_absent_dates": [day.isoformat() for day in absent],
        "yahoo_absent_date_count": len(absent),
        "yahoo_zero_volume_date_count": len(zero_volume),
        # V1 dropped zero-volume rows, so these are the days V1 could not deliver.
        "dates_v1_could_not_deliver": len(absent) + len(zero_volume),
        "price_difference_rows": len(differences),
        "price_difference_rows_usable_in_v1": len(usable_differences),
        "price_differences": differences,
    }


def merged_statistics(
    statistics_path: Path, accepted_dates: set[date]
) -> list[dict[str, Any]]:
    if not statistics_path.exists():
        return []
    return [
        row
        for row in read_rows(statistics_path)
        if row["trade_date"] in accepted_dates
    ]


def write_parquet(path: Path, rows: list[dict[str, Any]], schema: pa.Schema) -> None:
    table = pa.Table.from_pylist(rows, schema=schema)
    buffer = io.BytesIO()
    parquet.write_table(table, buffer, compression="zstd")
    write_new(path, buffer.getvalue())


def merge_symbol(
    symbol: str,
    *,
    sources: dict[str, list[dict[str, Any]]],
    rules: list[dict[str, Any]],
    window_start: date,
    window_end: date,
    calendar: set[date],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]]:
    """Return accepted rows, exclusions and the overlap evidence for one symbol."""
    seam = seam_date(rules)
    by_source: dict[str, dict[date, dict[str, Any]]] = {}
    exclusions: list[dict[str, Any]] = []
    for source, rows in sources.items():
        kept: dict[date, dict[str, Any]] = {}
        for row in rows:
            trade_date = row["trade_date"]
            if not window_start <= trade_date <= window_end:
                exclusions.append(
                    exclusion(
                        row,
                        reason_code=OUTSIDE_WINDOW,
                        detail=(
                            f"trade_date is outside the approved window "
                            f"{window_start.isoformat()}..{window_end.isoformat()}"
                        ),
                    )
                )
                continue
            kept[trade_date] = row
        by_source[source] = kept

    setsmart_rows = by_source.get(SETSMART_SOURCE, {})
    yahoo_rows = by_source.get(YAHOO_SOURCE, {})
    accepted: list[dict[str, Any]] = []
    for source, rows in by_source.items():
        for trade_date, row in sorted(rows.items()):
            owner = resolve_source(trade_date, rules)
            if owner is None:
                exclusions.append(
                    exclusion(
                        row,
                        reason_code=NO_PRECEDENCE_RULE,
                        detail="No source_precedence rule covers this trade date.",
                    )
                )
                continue
            if owner != source:
                # The calendar is authoritative from the seam onward, so a
                # lower-precedence row on a date SET never traded is not a session.
                reason = (
                    NON_TRADING_DAY
                    if trade_date >= seam and trade_date not in calendar
                    else SUPERSEDED
                )
                detail = (
                    "Date is not in the official SET trading calendar published by SETSMART."
                    if reason == NON_TRADING_DAY
                    else f"{owner} owns this trade date under data.source_precedence."
                )
                exclusions.append(exclusion(row, reason_code=reason, detail=detail))
                continue
            accepted.append(row)

    accepted.sort(key=lambda row: row["trade_date"])
    comparison = compare_overlap(setsmart_rows, yahoo_rows)
    comparison["symbol"] = symbol
    comparison["seam"] = seam.isoformat()
    return accepted, exclusions, comparison


def validate_merged(rows: list[dict[str, Any]], symbol: str, seam: date) -> dict[str, Any]:
    trade_dates = [row["trade_date"] for row in rows]
    wrong_precedence = [
        row["trade_date"].isoformat()
        for row in rows
        if (row["trade_date"] >= seam) != (row["source"] == SETSMART_SOURCE)
    ]
    checks = {
        "single_symbol": {row["symbol"] for row in rows} == {symbol},
        "trade_date_sorted": trade_dates == sorted(trade_dates),
        "trade_date_unique": len(trade_dates) == len(set(trade_dates)),
        "source_precedence_respected": not wrong_precedence,
        "no_null_required_fields": all(
            row[field] is not None
            for row in rows
            for field in ("open", "high", "low", "close", "volume", "raw_record_id")
        ),
    }
    return {
        "status": "PASS" if all(checks.values()) else "FAIL",
        "symbol": symbol,
        "rows": len(rows),
        "checks": checks,
        "precedence_violations": wrong_precedence,
    }


def merge_sources(
    *,
    setsmart_dir: Path,
    yahoo_dir: Path,
    config_path: Path,
    output_root: Path,
    merge_id: str,
) -> tuple[Path, dict[str, Any]]:
    """Write one merged canonical release from the approved normalized sources."""
    config = load_merge_config(config_path)
    setsmart_manifest = load_json(setsmart_dir / "transformation_manifest.json")
    yahoo_manifest = load_json(yahoo_dir / "transformation_manifest.json")
    for manifest in (setsmart_manifest, yahoo_manifest):
        if manifest["status"] == "FAIL":
            raise ValueError("Cannot merge a normalized release with status FAIL")
    if setsmart_manifest["source"] != SETSMART_SOURCE:
        raise ValueError("--setsmart-dir does not hold a setsmart_eod normalization")
    if yahoo_manifest["source"] != YAHOO_SOURCE:
        raise ValueError("--yahoo-dir does not hold a yahoo_chart normalization")

    rules = config["precedence"]
    seam = seam_date(rules)
    window_start, window_end = config["window_start"], config["window_end"]
    output_dir = output_root / merge_id
    output_dir.mkdir(parents=True, exist_ok=False)

    # SET runs one calendar, so the authoritative trading days are the union of the
    # dates SETSMART returned; a date missing for one symbol but not the other would
    # already have failed the Phase 3-4 calendar alignment check.
    calendar: set[date] = set()
    for symbol in config["symbols"]:
        calendar.update(
            row["trade_date"]
            for row in read_rows(setsmart_dir / f"{symbol}.parquet")
            if window_start <= row["trade_date"] <= window_end
        )

    all_exclusions: list[dict[str, Any]] = []
    comparisons: dict[str, Any] = {}
    post_validation: list[dict[str, Any]] = []
    lineage: list[dict[str, Any]] = []
    cleaning: list[dict[str, Any]] = []
    symbol_counts: dict[str, int] = {}
    outputs: list[str] = []
    total_input = 0

    for symbol in config["symbols"]:
        sources = {
            SETSMART_SOURCE: read_rows(setsmart_dir / f"{symbol}.parquet"),
            YAHOO_SOURCE: read_rows(yahoo_dir / f"{symbol}.parquet"),
        }
        total_input += sum(len(rows) for rows in sources.values())
        accepted, exclusions, comparison = merge_symbol(
            symbol,
            sources=sources,
            rules=rules,
            window_start=window_start,
            window_end=window_end,
            calendar=calendar,
        )
        all_exclusions.extend(exclusions)
        comparisons[symbol] = comparison
        symbol_counts[symbol] = len(accepted)
        post_validation.append(validate_merged(accepted, symbol, seam))

        canonical_name = f"{symbol}.parquet"
        write_parquet(output_dir / canonical_name, accepted, parquet_schema())
        outputs.append(canonical_name)

        accepted_dates = {row["trade_date"] for row in accepted}
        statistics = merged_statistics(
            setsmart_dir / f"{symbol}_statistics.parquet", accepted_dates
        )
        statistics.sort(key=lambda row: row["trade_date"])
        statistics_name = f"{symbol}_statistics.parquet"
        write_parquet(output_dir / statistics_name, statistics, statistics_schema())
        outputs.append(statistics_name)

        cleaning.append(
            {
                "symbol": symbol,
                "input_rows": sum(len(rows) for rows in sources.values()),
                "output_rows": len(accepted),
                "excluded_rows": len(exclusions),
                "statistics_rows": len(statistics),
                "rows_by_source": {
                    source: sum(row["source"] == source for row in accepted)
                    for source in (YAHOO_SOURCE, SETSMART_SOURCE)
                },
                "imputation": "none",
                "forward_fill": "none",
                "interpolation_across_seam": "none",
                "output_file": canonical_name,
                "statistics_file": statistics_name,
            }
        )
        for row in accepted:
            lineage.append(
                {
                    "normalized_file": canonical_name,
                    "symbol": symbol,
                    "trade_date": row["trade_date"].isoformat(),
                    "source": row["source"],
                    "raw_record_id": row["raw_record_id"],
                    "raw_file": row["raw_file"],
                    "raw_sha256": row["raw_sha256"],
                }
            )

    all_exclusions.sort(
        key=lambda item: (item["symbol"], item["trade_date"], item["reason_code"])
    )
    symbols_balanced = len(set(symbol_counts.values())) == 1
    post_validation_status = (
        "PASS"
        if all(item["status"] == "PASS" for item in post_validation) and symbols_balanced
        else "FAIL"
    )
    write_new(
        output_dir / "post_validation_report.json",
        json_bytes(
            {
                "status": post_validation_status,
                "symbol_row_counts_equal": symbols_balanced,
                "symbol_counts": symbol_counts,
                "checks": post_validation,
            }
        ),
    )
    if post_validation_status == "FAIL":
        raise ValueError("Merged release failed post-merge validation")

    reason_counts: dict[str, int] = {}
    for item in all_exclusions:
        reason_counts[item["reason_code"]] = reason_counts.get(item["reason_code"], 0) + 1
    write_new(output_dir / "exclusions.jsonl", jsonl_bytes(all_exclusions))
    write_new(output_dir / "lineage.jsonl", jsonl_bytes(lineage))
    write_new(output_dir / "overlap_comparison.json", json_bytes(comparisons))
    write_new(
        output_dir / "seam_report.json",
        json_bytes(
            {
                "seam": seam.isoformat(),
                "observation_window": {
                    "start_date": window_start.isoformat(),
                    "end_date": window_end.isoformat(),
                },
                "source_precedence": [
                    {
                        "source": rule["source"],
                        "start_date": rule["start_date"].isoformat(),
                        "end_date_exclusive": (
                            rule["end_date_exclusive"].isoformat()
                            if rule["end_date_exclusive"]
                            else None
                        ),
                    }
                    for rule in rules
                ],
                "calendar_source": {
                    "on_or_after_seam": "set_official_via_setsmart_returned_trade_dates",
                    "before_seam": "provider_inferred",
                },
                "trading_days_on_or_after_seam": len(calendar),
                "interpolation_across_seam": "prohibited and not performed",
                "symbol_counts": symbol_counts,
                "exclusion_reason_counts": reason_counts,
            }
        ),
    )
    write_new(
        output_dir / "cleaning_report.json",
        json_bytes(
            {
                "input_rows": total_input,
                "output_rows": sum(symbol_counts.values()),
                "excluded_rows": len(all_exclusions),
                "imputation": "none",
                "forward_fill": "none",
                "rows_are_features_or_targets": False,
                "symbols": cleaning,
            }
        ),
    )

    manifest = {
        "status": "PASS",
        "phase": "Data Phase 8 - Merge and integrate price sources",
        "normalization_id": merge_id,
        "merge_id": merge_id,
        "contract_version": config["contract_version"],
        "source": "merged",
        "interval": "1d",
        "created_at": datetime.now(UTC).isoformat(),
        "input_normalizations": {
            SETSMART_SOURCE: setsmart_manifest["normalization_id"],
            YAHOO_SOURCE: yahoo_manifest["normalization_id"],
        },
        "input_directories": {
            SETSMART_SOURCE: str(setsmart_dir),
            YAHOO_SOURCE: str(yahoo_dir),
        },
        "config_file": config["config_file"],
        "seam": seam.isoformat(),
        "observation_window": {
            "start_date": window_start.isoformat(),
            "end_date": window_end.isoformat(),
        },
        "canonical_price_basis": "raw",
        "raw_mutated": False,
        "target_or_feature_columns_created": False,
        "post_validation_status": post_validation_status,
        "licence": "personal_use_only",
        "summary": {
            "input_rows": total_input,
            "output_rows": sum(symbol_counts.values()),
            "excluded_rows": len(all_exclusions),
            "exclusion_reason_counts": reason_counts,
            "symbol_counts": symbol_counts,
            "symbol_row_counts_equal": symbols_balanced,
        },
        "outputs": [
            *sorted(outputs),
            "cleaning_report.json",
            "exclusions.jsonl",
            "lineage.jsonl",
            "overlap_comparison.json",
            "post_validation_report.json",
            "seam_report.json",
        ],
    }
    write_new(output_dir / "transformation_manifest.json", json_bytes(manifest))
    return output_dir, manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--setsmart-dir", type=Path, required=True)
    parser.add_argument("--yahoo-dir", type=Path, required=True)
    parser.add_argument("--config", type=Path, default=Path("configs/default.yaml"))
    parser.add_argument("--output-root", type=Path, default=Path("data/processed/merged"))
    parser.add_argument("--merge-id", required=True)
    args = parser.parse_args()
    output_dir, manifest = merge_sources(
        setsmart_dir=args.setsmart_dir,
        yahoo_dir=args.yahoo_dir,
        config_path=args.config,
        output_root=args.output_root,
        merge_id=args.merge_id,
    )
    print(output_dir)
    print(json.dumps(manifest, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
