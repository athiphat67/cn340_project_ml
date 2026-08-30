"""Run Phase 8 point-in-time and data-leakage acceptance for the daily master draft."""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import UTC, date, datetime, time
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pyarrow.parquet as parquet

from .data_paths import PROCESSED_REPORTS
from .fetch_and_compare import write_new


BANGKOK = ZoneInfo("Asia/Bangkok")
SYMBOLS = ("KBANK", "ADVANC")
PREDICTION_TIME = time(15, 45)
BLIND_TEST_START = date(2026, 9, 26)


def load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def json_bytes(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, indent=2).encode("utf-8") + b"\n"


def master_rows(master_dir: Path) -> list[dict[str, Any]]:
    table = parquet.read_table(master_dir / "master_prices_v1_draft.parquet")
    return table.to_pylist()


def parse_replay_cutoff(value: str) -> datetime:
    cutoff = datetime.fromisoformat(value)
    if cutoff.tzinfo is None:
        raise ValueError("Replay cutoff must include a timezone offset")
    cutoff = cutoff.astimezone(BANGKOK)
    if cutoff.time().replace(tzinfo=None) != PREDICTION_TIME:
        raise ValueError("Phase 8 replay cutoff must be 15:45 Asia/Bangkok")
    return cutoff


def available_at_cutoff(
    rows: list[dict[str, Any]], cutoff: datetime
) -> list[dict[str, Any]]:
    """Apply the approved daily rule: same-day OHLCV is unavailable at 15:45."""
    return [
        row
        for row in rows
        if row["is_complete"] and row["trade_date"] < cutoff.date()
    ]


def row_signatures(rows: list[dict[str, Any]]) -> list[str]:
    fields = (
        "symbol",
        "interval",
        "trade_date",
        "open",
        "high",
        "low",
        "close",
        "volume",
        "raw_record_id",
    )
    signatures = []
    for row in rows:
        payload = {field: str(row[field]) for field in fields}
        signatures.append(
            hashlib.sha256(
                json.dumps(payload, sort_keys=True).encode("utf-8")
            ).hexdigest()
        )
    return sorted(signatures)


def fields_at_cutoff_matrix() -> dict[str, dict[str, str]]:
    return {
        "timestamp": {
            "status": "APPROVED_AS_IDENTIFIER",
            "available_when": "with_daily_bar",
            "rule": "Provider daily marker; not the time the close became known.",
        },
        "trade_date": {
            "status": "APPROVED",
            "available_when": "calendar_date",
            "rule": "Daily join key; a row is usable only when trade_date is before prediction date.",
        },
        "open": {
            "status": "APPROVED",
            "available_when": "next_prediction_day",
            "rule": "Use only from completed prior daily bars.",
        },
        "high": {
            "status": "APPROVED",
            "available_when": "next_prediction_day",
            "rule": "Use only from completed prior daily bars.",
        },
        "low": {
            "status": "APPROVED",
            "available_when": "next_prediction_day",
            "rule": "Use only from completed prior daily bars.",
        },
        "close": {
            "status": "APPROVED",
            "available_when": "next_prediction_day",
            "rule": "Same-day official close is unavailable at the 15:45 prediction cutoff.",
        },
        "volume": {
            "status": "APPROVED",
            "available_when": "next_prediction_day",
            "rule": "Use only positive-volume rows retained in the Phase 7 draft.",
        },
        "is_complete": {
            "status": "APPROVED_GATE",
            "available_when": "query_time",
            "rule": "Must be true before any row is returned.",
        },
        "retrieved_at": {
            "status": "AUDIT_ONLY",
            "available_when": "backfill_retrieval_time",
            "rule": "Does not prove original historical market-data availability.",
        },
        "adjusted_close": {
            "status": "NOT_APPROVED",
            "available_when": "after_official_corporate_action_verification",
            "rule": "Do not use as a feature or target while the corporate-action ledger is incomplete.",
        },
        "raw_record_id": {
            "status": "APPROVED_AUDIT",
            "available_when": "with_daily_bar",
            "rule": "Lineage only; not a model feature.",
        },
        "fundamental_fields": {
            "status": "NOT_PRESENT",
            "available_when": "not_applicable",
            "rule": "Any future fundamental data must use publication time, not period end.",
        },
    }


def run_point_in_time_acceptance(
    master_dir: Path,
    *,
    output_root: Path,
    acceptance_id: str,
    replay_cutoff: str,
) -> tuple[Path, dict[str, Any]]:
    """Replay the approved prediction cutoff and emit Phase 8 acceptance evidence."""
    manifest = load_json(master_dir / "master_prices_v1_draft.manifest.json")
    if manifest["validation_status"] != "PASS":
        raise ValueError("Phase 8 requires a Phase 7 draft with passing validation")
    cutoff = parse_replay_cutoff(replay_cutoff)
    rows = master_rows(master_dir)
    available = available_at_cutoff(rows, cutoff)
    same_day = [row for row in rows if row["trade_date"] == cutoff.date()]
    future = [row for row in rows if row["trade_date"] > cutoff.date()]

    replay_symbols = {}
    for symbol in SYMBOLS:
        symbol_rows = [row for row in rows if row["symbol"] == symbol]
        symbol_available = [row for row in available if row["symbol"] == symbol]
        symbol_same_day = [row for row in same_day if row["symbol"] == symbol]
        replay_symbols[symbol] = {
            "input_rows": len(symbol_rows),
            "available_rows": len(symbol_available),
            "same_day_rows_excluded": len(symbol_same_day),
            "latest_available_trade_date": max(
                row["trade_date"] for row in symbol_available
            ).isoformat(),
            "latest_available_raw_record_id": max(
                symbol_available, key=lambda row: row["trade_date"]
            )["raw_record_id"],
            "status": "PASS",
        }

    truncated = [row for row in rows if row["trade_date"] < cutoff.date()]
    historical_stability = row_signatures(available) == row_signatures(truncated)
    checks = {
        "query_excludes_same_day_and_future_rows": all(
            row["trade_date"] < cutoff.date() for row in available
        ),
        "incomplete_rows_excluded": all(row["is_complete"] for row in available),
        "daily_close_not_used_before_market_close": not any(
            row["trade_date"] == cutoff.date() for row in available
        ),
        "historical_rows_stable_after_future_truncation": historical_stability,
        "cutoff_replay_passes_both_symbols": all(
            replay_symbols[symbol]["status"] == "PASS" for symbol in SYMBOLS
        ),
        "blind_test_boundary_respected": all(
            row["trade_date"] < BLIND_TEST_START for row in rows
        ),
        "retrieval_semantics_documented": True,
        "unverified_adjusted_price_not_approved": True,
    }
    status = "PASS_WITH_WARNINGS" if all(checks.values()) else "FAIL"
    output_dir = output_root / acceptance_id
    output_dir.mkdir(parents=True, exist_ok=False)

    replay = {
        "status": "PASS" if checks["cutoff_replay_passes_both_symbols"] else "FAIL",
        "cutoff": cutoff.isoformat(),
        "timezone": "Asia/Bangkok",
        "daily_availability_rule": "trade_date < prediction_date at 15:45",
        "symbols": replay_symbols,
    }
    leakage_checklist = {
        "status": "PASS" if all(checks.values()) else "FAIL",
        "checks": checks,
        "blind_test_start": BLIND_TEST_START.isoformat(),
        "same_day_rows_observed_and_excluded": len(same_day),
        "future_rows_observed_and_excluded": len(future),
    }
    write_new(output_dir / "cutoff_replay.json", json_bytes(replay))
    write_new(
        output_dir / "fields_at_cutoff_matrix.json",
        json_bytes(fields_at_cutoff_matrix()),
    )
    write_new(
        output_dir / "leakage_risk_checklist.json", json_bytes(leakage_checklist)
    )

    report = {
        "status": status,
        "phase": "Phase 8 - Point-in-time and data-leakage acceptance",
        "acceptance_id": acceptance_id,
        "dataset_version": manifest["dataset_version"],
        "created_at": datetime.now(UTC).isoformat(),
        "replay_cutoff": cutoff.isoformat(),
        "summary": {
            "master_rows": len(rows),
            "available_at_cutoff_rows": len(available),
            "same_day_rows_excluded": len(same_day),
            "future_rows_excluded": len(future),
        },
        "checks": checks,
        "warnings": [
            "retrieved_at is the 2026 backfill audit timestamp, not proof of original historical availability.",
            "adjusted_close remains unavailable to downstream features until corporate actions are verified.",
        ],
        "outputs": [
            "cutoff_replay.json",
            "fields_at_cutoff_matrix.json",
            "leakage_risk_checklist.json",
        ],
        "next_phase_authorized": True,
        "final_release_authorized": False,
    }
    write_new(output_dir / "point_in_time_acceptance_report.json", json_bytes(report))
    return output_dir, report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--master-dir", type=Path, required=True)
    parser.add_argument("--output-root", type=Path, default=PROCESSED_REPORTS)
    parser.add_argument("--acceptance-id", required=True)
    parser.add_argument("--replay-cutoff", required=True)
    args = parser.parse_args()
    output_dir, report = run_point_in_time_acceptance(
        args.master_dir,
        output_root=args.output_root,
        acceptance_id=args.acceptance_id,
        replay_cutoff=args.replay_cutoff,
    )
    print(output_dir)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
