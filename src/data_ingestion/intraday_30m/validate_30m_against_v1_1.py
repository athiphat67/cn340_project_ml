"""Grade the iTick 30-minute release against the approved daily master.

The daily release is the reference: it is SETSMART-authoritative from the 2021
seam onward, so a 30m day that rolls up to a different OHLC is evidence against
the 30m source, not against the reference. Volume is reported but never used to
fail a day, because the iTick volume scope is still unconfirmed against SET.
"""

from __future__ import annotations

import argparse
import json
from collections import defaultdict
from datetime import UTC, datetime, time
from decimal import Decimal
from pathlib import Path
from typing import Any

import pyarrow.parquet as parquet


SYMBOLS = ("KBANK", "ADVANC")
TOLERANCE = Decimal("0.000001")
FIRST_LABEL = time(9, 30)
LAST_LABEL = time(16, 30)
# 09:30..16:30 is a 15-slot grid, but the 12:30 and 13:00 intermission slots only
# carry a bar when a trade prints during the break, so a full day is normally 13.
FULL_GRID = 15
INTERMISSION_LABELS = (time(12, 30), time(13, 0))
BASE_LABELS = FULL_GRID - len(INTERMISSION_LABELS)


def rows_of(path: Path) -> list[dict[str, Any]]:
    table = parquet.read_table(path)
    columns = {name: table[name].to_pylist() for name in table.column_names}
    return [{name: values[i] for name, values in columns.items()} for i in range(table.num_rows)]


def rollup(bars: list[dict[str, Any]]) -> dict[str, Any]:
    bars.sort(key=lambda row: row["timestamp"])
    return {
        "open": bars[0]["open"],
        "high": max(row["high"] for row in bars),
        "low": min(row["low"] for row in bars),
        "close": bars[-1]["close"],
        "volume": sum((row["volume"] for row in bars), Decimal(0)),
        "bars": len(bars),
        "first_label": bars[0]["timestamp"].time().isoformat(timespec="minutes"),
        "last_label": bars[-1]["timestamp"].time().isoformat(timespec="minutes"),
    }


def graded_dataset_name(intraday_dir: Path) -> str:
    """Name the dataset actually graded, not the one the grader was first written for."""
    manifest = intraday_dir / "manifest.json"
    if manifest.exists():
        return json.loads(manifest.read_text(encoding="utf-8")).get(
            "dataset_version", intraday_dir.name
        )
    return intraday_dir.name


def grade(daily_path: Path, intraday_dir: Path) -> dict[str, Any]:
    daily = [row for row in rows_of(daily_path)]
    daily_by_key = {(row["symbol"], row["trade_date"]): row for row in daily}

    grouped: dict[tuple[str, Any], list[dict[str, Any]]] = defaultdict(list)
    for symbol in SYMBOLS:
        for row in rows_of(intraday_dir / f"{symbol}.parquet"):
            grouped[(row["symbol"], row["trade_date"])].append(row)
    rolled = {key: rollup(bars) for key, bars in grouped.items()}

    intraday_days = set(rolled)
    intraday_dates = {key[1] for key in intraday_days}
    reference_dates = {key[1] for key in daily_by_key}
    # Grade only where both datasets actually have days; the reference ends earlier,
    # so 30m days beyond its last date are out of scope rather than unexplained extras.
    window_start = max(min(intraday_dates), min(reference_dates))
    window_end = min(max(intraday_dates), max(reference_dates))
    reference_in_window = {key for key in daily_by_key if window_start <= key[1] <= window_end}
    intraday_days = {key for key in rolled if window_start <= key[1] <= window_end}
    beyond_reference = sorted(
        (key for key in rolled if key[1] > window_end), key=lambda k: (k[1], k[0])
    )

    missing = sorted(reference_in_window - intraday_days, key=lambda k: (k[1], k[0]))
    extra = sorted(intraday_days - reference_in_window, key=lambda k: (k[1], k[0]))
    overlap = sorted(intraday_days & reference_in_window, key=lambda k: (k[1], k[0]))

    bar_counts: dict[int, int] = defaultdict(int)
    field_mismatches: dict[str, list[dict[str, Any]]] = {f: [] for f in ("open", "high", "low", "close")}
    volume_mismatches = []
    short_days = []
    for key in overlap:
        got, want = rolled[key], daily_by_key[key]
        for field in field_mismatches:
            if abs(got[field] - want[field]) > TOLERANCE:
                field_mismatches[field].append({
                    "symbol": key[0], "trade_date": key[1].isoformat(),
                    "itick_30m": str(got[field]), "v1_1_reference": str(want[field]),
                    "absolute_difference": str(abs(got[field] - want[field])),
                    "bars": got["bars"],
                })
        if got["volume"] != want["volume"]:
            share = (got["volume"] / want["volume"]) if want["volume"] else None
            volume_mismatches.append({
                "symbol": key[0], "trade_date": key[1].isoformat(),
                "itick_30m_sum": str(got["volume"]), "v1_1_reference": str(want["volume"]),
                "coverage_ratio": f"{share:.6f}" if share is not None else None,
            })
        if not (BASE_LABELS <= got["bars"] <= FULL_GRID):
            short_days.append({
                "symbol": key[0], "trade_date": key[1].isoformat(), "bars": got["bars"],
                "first_label": got["first_label"], "last_label": got["last_label"],
            })
        bar_counts[got["bars"]] += 1

    ohlc_failures = {f: len(v) for f, v in field_mismatches.items()}
    total_price_failures = sum(ohlc_failures.values())
    status = "PASS" if not (total_price_failures or missing or extra) else "PASS_WITH_WARNINGS"

    return {
        "status": status,
        "gate": "prototype_grading_only; the deferred 30m source gate is not cleared by this report",
        "created_at": datetime.now(UTC).isoformat(),
        "reference_dataset": "master-prices-v1-1",
        "reference_path": str(daily_path),
        "graded_dataset": graded_dataset_name(intraday_dir),
        "comparison_window": {"start": window_start.isoformat(), "end": window_end.isoformat()},
        "coverage": {
            "reference_symbol_days_in_window": len(reference_in_window),
            "intraday_symbol_days": len(intraday_days),
            "compared_symbol_days": len(overlap),
            "missing_from_30m": [{"symbol": s, "trade_date": d.isoformat()} for s, d in missing],
            "present_only_in_30m": [{"symbol": s, "trade_date": d.isoformat()} for s, d in extra],
            "beyond_reference_end": {
                "note": "30m days after the reference's last date; out of grading scope, not a defect.",
                "days": [{"symbol": s, "trade_date": d.isoformat()} for s, d in beyond_reference],
            },
        },
        "price_agreement": {
            "compared_symbol_days": len(overlap),
            "mismatch_days_by_field": ohlc_failures,
            "match_rate_by_field": {
                f: f"{(len(overlap) - n) / len(overlap):.4f}" if overlap else None
                for f, n in ohlc_failures.items()
            },
            "mismatches": {f: v[:50] for f, v in field_mismatches.items() if v},
        },
        "bar_completeness": {
            "grid": "09:30-16:30 inclusive, 30-minute step",
            "expected_labels_per_day": f"{BASE_LABELS}-{FULL_GRID} (12:30 and 13:00 print only if the break trades)",
            "bar_count_distribution": dict(sorted(bar_counts.items())),
            "days_outside_expected_range": len(short_days),
            "details": short_days[:50],
        },
        "volume": {
            "note": "Reported only. iTick volume scope is unconfirmed against SET, so a gap here does not fail a day.",
            "mismatch_days": len(volume_mismatches),
            "mismatches": volume_mismatches[:50],
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--daily-parquet", type=Path,
                        default=Path("data/final_data/master-prices-v1-1/master_prices_v1_1.parquet"))
    parser.add_argument("--intraday-dir", type=Path, default=Path("data/final_data/master-prices-30m-v1"))
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    report = grade(args.daily_parquet, args.intraday_dir)
    if args.output:
        args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
