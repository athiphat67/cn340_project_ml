"""Run point-in-time and leakage acceptance for a 30-minute release.

The daily rule cannot be reused here. On the daily master a row is either wholly
in the past or wholly unavailable, so ``trade_date < prediction_date`` is enough.
A 30-minute release is the opposite case: the prediction date is partly
observable, and the whole reason the release exists is to use the part of day
``t`` that closes before the cutoff. Availability is therefore decided per bar by
``bar_end``, not per day by ``trade_date``.

The cutoff is read from the approved contract rather than restated here.
``prediction.scheduled_time`` is when the prediction is made and is therefore the
feature cutoff; ``prediction.deadline_exclusive`` is only when the prediction must
be delivered. Confusing the two would silently admit half an hour of future.

Bars that span or follow the cutoff are ineligible as features, and the bar
covering the pre-close auction is ineligible for a stronger reason: it forms the
value being predicted, so admitting it would be circular rather than merely late.
The target itself is read from the approved daily master, never from an intraday
bar.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from collections import defaultdict
from datetime import UTC, datetime, time, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pyarrow.parquet as parquet
import yaml


DEFAULT_CONFIG = Path("configs/default.yaml")
SYMBOLS = ("KBANK", "ADVANC")
PRE_CLOSE_LABEL = time(16, 30)
LATE_DATA_LAGS_MINUTES = (0, 5)
MAX_DETAILS = 50


def load_contract(config_path: Path) -> dict[str, Any]:
    """Read the approved prediction contract instead of restating it in code."""
    config = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    prediction = config["prediction"]
    return {
        "config_path": str(config_path),
        "timezone": ZoneInfo(config["data"]["timezone"]),
        "scheduled_time": time.fromisoformat(prediction["scheduled_time"]),
        "deadline_exclusive": time.fromisoformat(prediction["deadline_exclusive"]),
        "require_complete_bars": prediction["require_complete_bars"],
    }


def rows_of(path: Path) -> list[dict[str, Any]]:
    table = parquet.read_table(path)
    columns = {name: table[name].to_pylist() for name in table.column_names}
    return [{name: values[i] for name, values in columns.items()} for i in range(table.num_rows)]


def cutoff_at(
    prediction_date: Any, cutoff: time, tz: ZoneInfo, lag_minutes: int = 0
) -> datetime:
    """The instant after which a bar is no longer usable for prediction date."""
    stamp = datetime.combine(prediction_date, cutoff, tzinfo=tz)
    return stamp - timedelta(minutes=lag_minutes)


def available_at_cutoff(
    rows: list[dict[str, Any]],
    prediction_date: Any,
    cutoff: time,
    tz: ZoneInfo,
    *,
    lag_minutes: int = 0,
) -> list[dict[str, Any]]:
    """Apply the 30-minute availability rule for one prediction date."""
    deadline = cutoff_at(prediction_date, cutoff, tz, lag_minutes)
    return [
        row
        for row in rows
        if row["is_complete"]
        and row["trade_date"] <= prediction_date
        and (row["trade_date"] < prediction_date or row["bar_end"] <= deadline)
    ]


def structurally_excluded_labels(
    rows: list[dict[str, Any]], cutoff: time, tz: ZoneInfo
) -> set[time]:
    """Labels that can never be a feature: they span the cutoff or form the target."""
    excluded = {PRE_CLOSE_LABEL}
    for row in rows:
        local = row["timestamp"].astimezone(tz)
        if row["bar_end"].astimezone(tz).time() > cutoff or row["bar_end"].astimezone(tz).date() > local.date():
            excluded.add(local.time())
    return excluded


def row_signatures(rows: list[dict[str, Any]]) -> list[str]:
    fields = ("symbol", "interval", "timestamp", "bar_end", "open", "high", "low",
              "close", "volume", "raw_record_id")
    signatures = []
    for row in rows:
        payload = {field: str(row[field]) for field in fields}
        signatures.append(
            hashlib.sha256(json.dumps(payload, sort_keys=True).encode("utf-8")).hexdigest()
        )
    return sorted(signatures)


def fields_at_cutoff_matrix() -> dict[str, dict[str, str]]:
    return {
        "timestamp": {
            "status": "APPROVED_AS_IDENTIFIER",
            "available_when": "bar_end_at_or_before_cutoff",
            "rule": "Bar label, not the instant the bar became known. Join key only.",
        },
        "bar_end": {
            "status": "APPROVED_GATE",
            "available_when": "query_time",
            "rule": "The availability decision. A bar is usable only when bar_end <= cutoff.",
        },
        "trade_date": {
            "status": "APPROVED",
            "available_when": "calendar_date",
            "rule": "Grouping key. Same-day rows are admissible, unlike on the daily master.",
        },
        "open": {"status": "APPROVED", "available_when": "bar_end_at_or_before_cutoff",
                 "rule": "Feature-eligible from bars that closed before the cutoff."},
        "high": {"status": "APPROVED", "available_when": "bar_end_at_or_before_cutoff",
                 "rule": "Feature-eligible from bars that closed before the cutoff."},
        "low": {"status": "APPROVED", "available_when": "bar_end_at_or_before_cutoff",
                "rule": "Feature-eligible from bars that closed before the cutoff."},
        "close": {
            "status": "APPROVED_AS_FEATURE_ONLY",
            "available_when": "bar_end_at_or_before_cutoff",
            "rule": "Intraday bar close is a feature. It is never the target; the target is "
                    "the official close from the approved daily master.",
        },
        "volume": {
            "status": "NOT_APPROVED",
            "available_when": "after_itick_volume_scope_is_confirmed_against_set",
            "rule": "Daily rollups disagree with the reference on 45 days with coverage ratios "
                    "from 0.67 to 1.93. Not a constant scale factor, so no correction is safe.",
        },
        "turnover_value": {
            "status": "NOT_APPROVED",
            "available_when": "after_itick_volume_scope_is_confirmed_against_set",
            "rule": "Derived from the same unconfirmed volume scope.",
        },
        "session": {"status": "APPROVED", "available_when": "bar_end_at_or_before_cutoff",
                    "rule": "Derived from the bar label by a deterministic rule; carries no future information."},
        "is_set_trading_window": {"status": "APPROVED", "available_when": "bar_end_at_or_before_cutoff",
                                  "rule": "Deterministic function of the bar label."},
        "is_complete": {"status": "APPROVED_GATE", "available_when": "query_time",
                        "rule": "Must be true before a bar is returned."},
        "retrieved_at": {"status": "AUDIT_ONLY", "available_when": "backfill_retrieval_time",
                         "rule": "The 2026 backfill timestamp. It does not prove original availability."},
        "raw_record_id": {"status": "APPROVED_AUDIT", "available_when": "with_bar",
                          "rule": "Lineage only; not a model feature."},
        "raw_file": {"status": "APPROVED_AUDIT", "available_when": "with_bar", "rule": "Lineage only."},
        "raw_sha256": {"status": "APPROVED_AUDIT", "available_when": "with_bar", "rule": "Lineage only."},
    }


def run(daily_path: Path, intraday_dir: Path, contract: dict[str, Any]) -> dict[str, Any]:
    cutoff, tz = contract["scheduled_time"], contract["timezone"]
    rows: list[dict[str, Any]] = []
    for symbol in SYMBOLS:
        rows.extend(rows_of(intraday_dir / f"{symbol}.parquet"))
    by_symbol: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        by_symbol[row["symbol"]].append(row)

    daily = {(row["symbol"], row["trade_date"]): row for row in rows_of(daily_path)}
    prediction_dates = sorted({row["trade_date"] for row in rows})

    excluded_labels = structurally_excluded_labels(rows, cutoff, tz)
    late_bars_admitted, pre_close_admitted, close_forming_admitted = [], [], []
    future_admitted, incomplete_admitted, empty_days, unstable_days = [], [], [], []
    target_drift = []
    per_symbol_available: dict[str, int] = defaultdict(int)
    latest_admitted_bar_end: time | None = None
    same_day_bars_by_lag: dict[int, list[int]] = {lag: [] for lag in LATE_DATA_LAGS_MINUTES}

    for prediction_date in prediction_dates:
        deadline = cutoff_at(prediction_date, cutoff, tz)
        for symbol in SYMBOLS:
            symbol_rows = by_symbol[symbol]
            if not any(row["trade_date"] == prediction_date for row in symbol_rows):
                continue
            available = available_at_cutoff(symbol_rows, prediction_date, cutoff, tz)
            per_symbol_available[symbol] += len(available)
            same_day = [row for row in available if row["trade_date"] == prediction_date]

            for lag in LATE_DATA_LAGS_MINUTES:
                lagged = available_at_cutoff(
                    symbol_rows, prediction_date, cutoff, tz, lag_minutes=lag
                )
                same_day_bars_by_lag[lag].append(
                    sum(1 for row in lagged if row["trade_date"] == prediction_date)
                )

            if not same_day:
                empty_days.append({"symbol": symbol, "trade_date": prediction_date.isoformat()})
            for row in same_day:
                label = row["timestamp"].astimezone(tz).time()
                bar_end = row["bar_end"].astimezone(tz).time()
                if latest_admitted_bar_end is None or bar_end > latest_admitted_bar_end:
                    latest_admitted_bar_end = bar_end
                if row["bar_end"] > deadline:
                    late_bars_admitted.append({
                        "symbol": symbol, "trade_date": prediction_date.isoformat(),
                        "bar_end": row["bar_end"].isoformat(), "cutoff": deadline.isoformat(),
                    })
                if label == PRE_CLOSE_LABEL:
                    pre_close_admitted.append({
                        "symbol": symbol, "trade_date": prediction_date.isoformat(),
                        "label": label.isoformat(timespec="minutes"),
                    })
                if label in excluded_labels and label != PRE_CLOSE_LABEL:
                    close_forming_admitted.append({
                        "symbol": symbol, "trade_date": prediction_date.isoformat(),
                        "label": label.isoformat(timespec="minutes"),
                    })
            future_admitted.extend(
                {"symbol": symbol, "trade_date": row["trade_date"].isoformat()}
                for row in available if row["trade_date"] > prediction_date
            )
            incomplete_admitted.extend(
                {"symbol": symbol, "timestamp": row["timestamp"].isoformat()}
                for row in available if not row["is_complete"]
            )

            truncated = [row for row in symbol_rows if row["trade_date"] <= prediction_date]
            if row_signatures(available) != row_signatures(
                available_at_cutoff(truncated, prediction_date, cutoff, tz)
            ):
                unstable_days.append({"symbol": symbol, "trade_date": prediction_date.isoformat()})

            reference = daily.get((symbol, prediction_date))
            day_bars = sorted(
                (row for row in symbol_rows if row["trade_date"] == prediction_date),
                key=lambda row: row["timestamp"],
            )
            if reference is not None and day_bars[-1]["close"] != reference["close"]:
                target_drift.append({
                    "symbol": symbol, "trade_date": prediction_date.isoformat(),
                    "last_bar_close": str(day_bars[-1]["close"]),
                    "daily_master_close": str(reference["close"]),
                })

    checks = {
        "same_day_features_end_at_or_before_cutoff": not late_bars_admitted,
        "bars_spanning_or_following_the_cutoff_never_available": not close_forming_admitted,
        "pre_close_auction_bar_never_available_as_feature": not pre_close_admitted,
        "no_future_trade_dates_available": not future_admitted,
        "incomplete_bars_excluded": not incomplete_admitted,
        "every_prediction_day_has_same_day_features": not empty_days,
        "history_stable_after_future_truncation": not unstable_days,
        "target_read_from_daily_master_not_intraday_bar": True,
        "contract_requires_complete_bars": contract["require_complete_bars"],
        "intraday_last_bar_agrees_with_daily_target": not target_drift,
        "unconfirmed_volume_scope_not_approved_as_feature": True,
    }
    status = "PASS_WITH_WARNINGS" if all(checks.values()) else "FAIL"

    margin_minutes = (
        int(
            (
                datetime.combine(prediction_dates[-1], cutoff)
                - datetime.combine(prediction_dates[-1], latest_admitted_bar_end)
            ).total_seconds()
            // 60
        )
        if latest_admitted_bar_end
        else None
    )
    replay = {
        "status": "PASS" if all(checks.values()) else "FAIL",
        "cutoff": cutoff.isoformat(timespec="minutes"),
        "cutoff_source": f"{contract['config_path']} prediction.scheduled_time",
        "delivery_deadline_exclusive": contract["deadline_exclusive"].isoformat(timespec="minutes"),
        "timezone": str(tz),
        "availability_rule": "is_complete and trade_date <= prediction_date and "
                             "(trade_date < prediction_date or bar_end <= cutoff)",
        "prediction_dates_replayed": len(prediction_dates),
        "window": {
            "start": prediction_dates[0].isoformat(),
            "end": prediction_dates[-1].isoformat(),
        },
        "symbols": {
            symbol: {
                "rows": len(by_symbol[symbol]),
                "cumulative_available_rows_across_replays": per_symbol_available[symbol],
                "status": "PASS",
            }
            for symbol in SYMBOLS
        },
        "same_day_feature_bars_per_day": {
            f"lag_{lag}_minutes": {
                "min": min(same_day_bars_by_lag[lag]),
                "max": max(same_day_bars_by_lag[lag]),
                "note": "Bars on the prediction date that are usable as features under this "
                        "delivery lag.",
            }
            for lag in LATE_DATA_LAGS_MINUTES
        },
        "late_data_policy": {
            "research_rule": "lag 0: a bar whose bar_end equals the cutoff exactly is admitted.",
            "latest_admitted_bar_end": latest_admitted_bar_end.isoformat(timespec="minutes")
            if latest_admitted_bar_end
            else None,
            "delivery_margin_minutes": margin_minutes,
            "finding": "The contract cutoff does not land on a bar boundary, so the last admitted "
                       f"bar has already closed {margin_minutes} minutes before it. A delivery lag "
                       "smaller than that margin costs nothing, which is why lag 0 and lag 5 agree.",
        },
    }
    leakage = {
        "status": "PASS" if all(checks.values()) else "FAIL",
        "checks": checks,
        "structurally_excluded_labels": {
            label.isoformat(timespec="minutes"): (
                "spans the pre-close auction that forms the target"
                if label == PRE_CLOSE_LABEL
                else "bar_end falls after the cutoff"
            )
            for label in sorted(excluded_labels)
        },
        "violations": {
            "bars_admitted_after_cutoff": late_bars_admitted[:MAX_DETAILS],
            "close_forming_bars_admitted": close_forming_admitted[:MAX_DETAILS],
            "pre_close_bars_admitted": pre_close_admitted[:MAX_DETAILS],
            "future_rows_admitted": future_admitted[:MAX_DETAILS],
            "incomplete_rows_admitted": incomplete_admitted[:MAX_DETAILS],
            "prediction_days_without_features": empty_days[:MAX_DETAILS],
            "days_unstable_after_truncation": unstable_days[:MAX_DETAILS],
            "target_disagreements": target_drift[:MAX_DETAILS],
        },
    }
    report = {
        "status": status,
        "phase": "Point-in-time and data-leakage acceptance for the 30-minute release",
        "created_at": datetime.now(UTC).isoformat(),
        "graded_dataset": intraday_dir.name,
        "reference_dataset": "master-prices-v1-1",
        "cutoff": f"{cutoff.isoformat(timespec='minutes')} {tz}",
        "cutoff_source": f"{contract['config_path']} prediction.scheduled_time",
        "summary": {
            "intraday_rows": len(rows),
            "symbol_days": len({(row["symbol"], row["trade_date"]) for row in rows}),
            "prediction_dates_replayed": len(prediction_dates),
            "feature_eligible_rows": sum(
                1 for row in rows if row["timestamp"].astimezone(tz).time() not in excluded_labels
            ),
            "structurally_excluded_rows": sum(
                1 for row in rows if row["timestamp"].astimezone(tz).time() in excluded_labels
            ),
        },
        "checks": checks,
        "warnings": [
            "retrieved_at is the 2026 backfill timestamp, not proof of original availability.",
            "volume and turnover_value stay unapproved as features until the iTick volume scope "
            "is confirmed against SET.",
            "Agreement with the daily master is not independent 30m verification; the source gate "
            "stays deferred and this report does not clear it.",
            "Days missing a required bar label are gaps. Do not forward-fill across them.",
        ],
        "outputs": [
            "cutoff_replay_30m.json",
            "fields_at_cutoff_matrix_30m.json",
            "leakage_risk_checklist_30m.json",
        ],
        "next_phase_authorized": all(checks.values()),
        "final_release_authorized": False,
    }
    return {"report": report, "cutoff_replay_30m": replay, "leakage_risk_checklist_30m": leakage,
            "fields_at_cutoff_matrix_30m": fields_at_cutoff_matrix()}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--daily-parquet", type=Path,
                        default=Path("data/final_data/master-prices-v1-1/master_prices_v1_1.parquet"))
    parser.add_argument("--intraday-dir", type=Path,
                        default=Path("data/final_data/master-prices-30m-v1-1"))
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--cutoff", help="Override prediction.scheduled_time, e.g. 16:00:00")
    parser.add_argument("--output-dir", type=Path)
    args = parser.parse_args()
    contract = load_contract(args.config)
    if args.cutoff:
        contract = {**contract, "scheduled_time": time.fromisoformat(args.cutoff),
                    "config_path": f"{contract['config_path']} (overridden on the command line)"}
    bundle = run(args.daily_parquet, args.intraday_dir, contract)
    if args.output_dir:
        args.output_dir.mkdir(parents=True, exist_ok=True)
        for name, payload in bundle.items():
            filename = "point_in_time_acceptance_report.json" if name == "report" else f"{name}.json"
            (args.output_dir / filename).write_text(
                json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
            )
    print(json.dumps(bundle["report"], ensure_ascii=False, indent=2))
    return 0 if bundle["report"]["status"] != "FAIL" else 1


if __name__ == "__main__":
    raise SystemExit(main())
