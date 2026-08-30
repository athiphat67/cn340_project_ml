"""Close the deferred SET holiday and bar-label gates for a 30-minute release.

The daily master is the authoritative SET trading calendar: it is
SETSMART-authoritative from the 2021 seam onward, so a 30m trade date the daily
master does not recognise is evidence against the 30m source rather than against
the reference. The label gate re-derives ``session`` and ``is_set_trading_window``
from the normaliser's own rules and compares them with what the release actually
stored, so drift between the declared contract and the shipped bytes fails here
instead of surfacing later as a feature bug.

A structural defect fails the gate. A day that is merely short of a bar is
reported as a warning: the release already ships it, and downstream needs the
list so it can treat the hole as a gap instead of forward-filling across it.
"""

from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from datetime import UTC, datetime, time, timedelta
from pathlib import Path
from typing import Any

import pyarrow.parquet as parquet

from .normalize_itick_30m import BANGKOK, INTERVAL, is_set_trading_window, session_for


SYMBOLS = ("KBANK", "ADVANC")
FIRST_LABEL = time(9, 30)
LAST_LABEL = time(16, 30)
MAX_DETAILS = 50


def grid_labels() -> list[time]:
    """Every 30-minute label from 09:30 to 16:30 inclusive."""
    start = datetime(2000, 1, 1, FIRST_LABEL.hour, FIRST_LABEL.minute)
    end = datetime(2000, 1, 1, LAST_LABEL.hour, LAST_LABEL.minute)
    labels, cursor = [], start
    while cursor <= end:
        labels.append(cursor.time())
        cursor += INTERVAL
    return labels


def required_labels() -> list[time]:
    """Grid labels that a complete trading day must carry.

    The intermission slots print only when a trade crosses the break, so they are
    optional by construction and are not held against a day.
    """
    return [
        label
        for label in grid_labels()
        if session_for(datetime(2000, 1, 1, label.hour, label.minute, tzinfo=BANGKOK))[0]
        != "intermission"
    ]


def rows_of(path: Path) -> list[dict[str, Any]]:
    table = parquet.read_table(path)
    columns = {name: table[name].to_pylist() for name in table.column_names}
    return [{name: values[i] for name, values in columns.items()} for i in range(table.num_rows)]


def reference_calendar(daily_path: Path) -> dict[str, set]:
    calendar: dict[str, set] = defaultdict(set)
    for row in rows_of(daily_path):
        calendar[row["symbol"]].add(row["trade_date"])
    return calendar


def verify(daily_path: Path, intraday_dir: Path) -> dict[str, Any]:
    rows: list[dict[str, Any]] = []
    for symbol in SYMBOLS:
        rows.extend(rows_of(intraday_dir / f"{symbol}.parquet"))

    calendar = reference_calendar(daily_path)
    grid = set(grid_labels())
    required = required_labels()

    unrecognised_dates, weekend_dates, date_mismatches = [], [], []
    off_grid, bad_duration, session_drift, window_drift, outside_window = [], [], [], [], []
    seen: set[tuple[str, Any]] = set()
    duplicates = []
    by_day: dict[tuple[str, Any], list[dict[str, Any]]] = defaultdict(list)
    label_counts: Counter = Counter()

    for row in rows:
        symbol, trade_date, timestamp = row["symbol"], row["trade_date"], row["timestamp"]
        local = timestamp.astimezone(BANGKOK)
        label = local.time()
        key = (symbol, trade_date)
        by_day[key].append(row)
        label_counts[label.isoformat(timespec="minutes")] += 1

        identity = (symbol, timestamp)
        if identity in seen:
            duplicates.append({"symbol": symbol, "timestamp": timestamp.isoformat()})
        seen.add(identity)

        if trade_date not in calendar.get(symbol, set()):
            unrecognised_dates.append({"symbol": symbol, "trade_date": trade_date.isoformat()})
        if trade_date.weekday() >= 5:
            weekend_dates.append({
                "symbol": symbol, "trade_date": trade_date.isoformat(),
                "weekday": trade_date.strftime("%A"),
            })
        if local.date() != trade_date:
            date_mismatches.append({
                "symbol": symbol, "trade_date": trade_date.isoformat(),
                "local_bar_date": local.date().isoformat(),
            })
        if label not in grid:
            off_grid.append({
                "symbol": symbol, "trade_date": trade_date.isoformat(),
                "label": label.isoformat(timespec="minutes"),
            })
        if row["bar_end"] - timestamp != INTERVAL:
            bad_duration.append({
                "symbol": symbol, "timestamp": timestamp.isoformat(),
                "bar_end": row["bar_end"].isoformat(),
                "observed_minutes": (row["bar_end"] - timestamp).total_seconds() / 60,
            })
        expected_session, _ = session_for(local)
        if row["session"] != expected_session:
            session_drift.append({
                "symbol": symbol, "timestamp": timestamp.isoformat(),
                "stored": row["session"], "expected": expected_session,
            })
        expected_window = is_set_trading_window(local)
        if row["is_set_trading_window"] != expected_window:
            window_drift.append({
                "symbol": symbol, "timestamp": timestamp.isoformat(),
                "stored": row["is_set_trading_window"], "expected": expected_window,
            })
        if not row["is_set_trading_window"]:
            outside_window.append({"symbol": symbol, "timestamp": timestamp.isoformat()})

    short_days, bad_open, bad_close = [], [], []
    for key, day_rows in sorted(by_day.items(), key=lambda item: (item[0][1], item[0][0])):
        labels = {row["timestamp"].astimezone(BANGKOK).time() for row in day_rows}
        missing = [label for label in required if label not in labels]
        if missing:
            short_days.append({
                "symbol": key[0], "trade_date": key[1].isoformat(), "bars": len(day_rows),
                "missing_labels": [label.isoformat(timespec="minutes") for label in missing],
            })
        if min(labels) != FIRST_LABEL:
            bad_open.append({
                "symbol": key[0], "trade_date": key[1].isoformat(),
                "first_label": min(labels).isoformat(timespec="minutes"),
            })
        if max(labels) != LAST_LABEL:
            bad_close.append({
                "symbol": key[0], "trade_date": key[1].isoformat(),
                "last_label": max(labels).isoformat(timespec="minutes"),
            })

    covered = {(row["symbol"], row["trade_date"]) for row in rows}
    dates = {key[1] for key in covered}
    window_start, window_end = min(dates), max(dates)
    uncovered = sorted(
        (
            {"symbol": symbol, "trade_date": trade_date.isoformat()}
            for symbol, trade_dates in calendar.items()
            for trade_date in trade_dates
            if window_start <= trade_date <= window_end and (symbol, trade_date) not in covered
        ),
        key=lambda item: (item["trade_date"], item["symbol"]),
    )

    failures = {
        "every_trade_date_recognised_by_reference_calendar": not unrecognised_dates,
        "no_weekend_trade_dates": not weekend_dates,
        "trade_date_matches_local_bar_date": not date_mismatches,
        "labels_on_30_minute_grid": not off_grid,
        "bar_end_is_label_plus_one_interval": not bad_duration,
        "no_duplicate_symbol_timestamp": not duplicates,
        "session_matches_normaliser_rule": not session_drift,
        "trading_window_flag_matches_normaliser_rule": not window_drift,
        "no_bar_outside_set_trading_window": not outside_window,
        "every_day_opens_at_first_label": not bad_open,
        "every_day_closes_at_last_label": not bad_close,
    }
    warnings = {"every_day_carries_all_required_labels": not short_days}
    status = "FAIL" if not all(failures.values()) else (
        "PASS" if all(warnings.values()) else "PASS_WITH_WARNINGS"
    )

    return {
        "status": status,
        "gate": "SET holiday and bar-label reconciliation (previously deferred)",
        "created_at": datetime.now(UTC).isoformat(),
        "graded_dataset": intraday_dir.name,
        "reference_calendar": {
            "dataset": "master-prices-v1-1",
            "path": str(daily_path),
            "rationale": "SETSMART-authoritative daily master doubles as the SET trading calendar.",
        },
        "window": {"start": window_start.isoformat(), "end": window_end.isoformat()},
        "rows_checked": len(rows),
        "symbol_days_checked": len(by_day),
        "checks": failures,
        "warning_checks": warnings,
        "calendar_gate": {
            "trade_dates_not_in_reference_calendar": unrecognised_dates[:MAX_DETAILS],
            "weekend_trade_dates": weekend_dates[:MAX_DETAILS],
            "trade_date_vs_local_bar_date_mismatches": date_mismatches[:MAX_DETAILS],
            "reference_days_without_30m_coverage": {
                "note": "Quarantined or never delivered. Gaps, not defects of the shipped rows.",
                "count": len(uncovered),
                "days": uncovered[:MAX_DETAILS],
            },
        },
        "label_gate": {
            "grid": "09:30-16:30 inclusive, 30-minute step",
            "required_labels": [label.isoformat(timespec="minutes") for label in required],
            "optional_labels": [
                label.isoformat(timespec="minutes") for label in grid_labels() if label not in required
            ],
            "observed_label_counts": dict(sorted(label_counts.items())),
            "off_grid_labels": off_grid[:MAX_DETAILS],
            "bar_duration_violations": bad_duration[:MAX_DETAILS],
            "duplicate_symbol_timestamps": duplicates[:MAX_DETAILS],
            "session_drift": session_drift[:MAX_DETAILS],
            "trading_window_drift": window_drift[:MAX_DETAILS],
            "days_missing_required_labels": {
                "count": len(short_days),
                "resolution": "Treat as a gap. Do not forward-fill across a missing label.",
                "days": short_days[:MAX_DETAILS],
            },
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--daily-parquet", type=Path,
                        default=Path("data/final_data/master-prices-v1-1/master_prices_v1_1.parquet"))
    parser.add_argument("--intraday-dir", type=Path,
                        default=Path("data/final_data/master-prices-30m-v1-1"))
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    report = verify(args.daily_parquet, args.intraday_dir)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["status"] != "FAIL" else 1


if __name__ == "__main__":
    raise SystemExit(main())
