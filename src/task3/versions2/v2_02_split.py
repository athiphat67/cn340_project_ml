"""Foundation F2--F5 workflows for Task 3 V2."""

from __future__ import annotations

import argparse
import json
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pandas as pd
import pyarrow.parquet as parquet

from .v2_00_config import load_config, repository_paths, utc_run_id
from .v2_01_contract import (
    _header,
    inspect_version_boundary,
    validate_contract,
    verify_pinned_checksums,
)
from .v2_utils import atomic_write_json, create_exclusive_run_dir, created_at_utc, sha256_file


CALENDAR_COLUMNS = ["timestamp", "bar_end", "trade_date", "symbol", "session", "is_complete", "is_set_trading_window"]
EXPECTED_UNION_DATES = 313
EXPECTED_SYMBOL_DAYS = 609
EXPECTED_INTRADAY_ROWS = 8005
EXPECTED_ELIGIBLE_ROWS = 6178
EXPECTED_EXCLUDED_ROWS = 1827
TEST_START = date(2026, 5, 20)
TEST_END_EXCLUSIVE = date(2026, 8, 26)
BLIND_START = date(2026, 9, 26)


def _dataset_checksums(checksum_report: dict[str, Any]) -> dict[str, str]:
    return {
        item["path"].split("/")[-1]: item["actual_sha256"]
        for item in checksum_report["files"]
        if item["actual_sha256"] is not None
    }


def _foundation_header(repo_root: Path, checksum_report: dict[str, Any], run_id: str, phase: str) -> dict[str, Any]:
    config_path = repository_paths(repo_root).config_path
    return _header(
        repo_root,
        sha256_file(config_path),
        run_id,
        phase,
        created_at_utc(),
        _dataset_checksums(checksum_report),
    )


def _prepare_run(repo_root: Path, artifact_root: Path | None, run_id: str | None, phase: str) -> tuple[Path, dict[str, Any], dict[str, Any]]:
    repo_root = Path(repo_root).resolve()
    paths = repository_paths(repo_root)
    checksums = verify_pinned_checksums(repo_root)
    if checksums["status"] != "PASS":
        raise RuntimeError("Pinned checksums failed; foundation phase stopped.")
    config = load_config(paths.config_path)
    if validate_contract(config)["status"] != "PASS":
        raise RuntimeError("V2 contract is not valid; foundation phase stopped.")
    run_id = run_id or utc_run_id()
    if artifact_root is None:
        artifact_root = repo_root / "data" / "processed" / "task3_30m" / phase
    run_dir = create_exclusive_run_dir(Path(artifact_root), run_id)
    return run_dir, checksums, config


def run_f2(repo_root: Path, artifact_root: Path | None = None, run_id: str | None = None) -> dict[str, Any]:
    """Record SET microstructure and verify its calendar/grid evidence."""
    run_dir, checksums, _ = _prepare_run(repo_root, artifact_root, run_id, "f2_microstructure")
    paths = repository_paths(repo_root)
    source_text = (repo_root / "data" / "raw" / "itick" / "README.md").read_text(encoding="utf-8")
    calendar_path = paths.acceptance_dir / "calendar_and_grid_gate.json"
    calendar = json.loads(calendar_path.read_text(encoding="utf-8"))
    checks = calendar.get("checks", {})
    required_checks = {
        "labels_on_30_minute_grid": checks.get("labels_on_30_minute_grid") is True,
        "bar_end_is_label_plus_one_interval": checks.get("bar_end_is_label_plus_one_interval") is True,
        "session_matches_normaliser_rule": checks.get("session_matches_normaliser_rule") is True,
        "trading_window_flag_matches_normaliser_rule": checks.get("trading_window_flag_matches_normaliser_rule") is True,
        "source_documents_bar_end_and_cutoff": "bar_end" in source_text and "15:45" in source_text,
    }
    payload = {
        **_foundation_header(Path(repo_root), checksums, run_dir.name, "f2_microstructure"),
        "status": "PASS" if all(required_checks.values()) else "FAIL",
        "cutoff": "15:45 Asia/Bangkok",
        "delivery_deadline_exclusive": "16:00 Asia/Bangkok",
        "bar_grid": "09:30-16:30 inclusive, 30-minute step",
        "session_mapping_source": str(calendar_path),
        "session_mapping": ["pre_open_am", "morning", "intermission", "pre_open_pm", "afternoon", "pre_close"],
        "target_forming_label": "16:30",
        "target_forming_bar_end": "17:00",
        "random_close_window": "16:35-16:40 Asia/Bangkok",
        "checks": required_checks,
        "test_values_accessed": False,
        "validation_values_accessed": False,
    }
    atomic_write_json(run_dir / "microstructure_notes.json", payload)
    return {"overall_status": payload["status"], "run_dir": str(run_dir), "artifacts": [str(run_dir / "microstructure_notes.json")]}


def _read_calendar_columns(repo_root: Path) -> pd.DataFrame:
    paths = repository_paths(repo_root)
    frames = []
    for symbol in ("KBANK", "ADVANC"):
        table = parquet.read_table(paths.intraday_dir / f"{symbol}.parquet", columns=CALENDAR_COLUMNS)
        frame = table.to_pandas()
        frame["symbol"] = symbol
        frames.append(frame)
    result = pd.concat(frames, ignore_index=True)
    result["trade_date"] = pd.to_datetime(result["trade_date"]).dt.date
    result["bar_end"] = pd.to_datetime(result["bar_end"])
    return result.sort_values(["symbol", "trade_date", "bar_end"], kind="mergesort").reset_index(drop=True)


def availability_mask(frame: pd.DataFrame, prediction_date: date, cutoff: str = "15:45") -> pd.Series:
    cutoff_time = pd.Timestamp(cutoff).time()
    return frame["is_complete"] & (
        (frame["trade_date"] < prediction_date)
        | ((frame["trade_date"] == prediction_date) & (frame["bar_end"].dt.time <= cutoff_time))
    )


def run_f3(repo_root: Path, artifact_root: Path | None = None, run_id: str | None = None) -> dict[str, Any]:
    """Accept the pinned prototype while recording its known limitations."""
    run_dir, checksums, _ = _prepare_run(repo_root, artifact_root, run_id, "f3_acceptance")
    paths = repository_paths(repo_root)
    manifest = json.loads((paths.intraday_dir / "manifest.json").read_text(encoding="utf-8"))
    quality = json.loads((paths.intraday_dir / "quality_vs_v1_1.json").read_text(encoding="utf-8"))
    calendar = json.loads((paths.acceptance_dir / "calendar_and_grid_gate.json").read_text(encoding="utf-8"))
    reconciliation = {
        "intraday_rows": manifest["rows"]["total"],
        "symbol_days": calendar["symbol_days_checked"],
        "dropped_disagreed_symbol_days": manifest["dropped_symbol_days"]["disagreed_with_reference"],
        "reference_symbol_days": quality["coverage"]["reference_symbol_days_in_window"],
        "accepted_symbol_days": quality["coverage"]["intraday_symbol_days"],
    }
    checks = {
        "rows_reconcile": reconciliation["intraday_rows"] == EXPECTED_INTRADAY_ROWS,
        "symbol_days_reconcile": reconciliation["symbol_days"] == EXPECTED_SYMBOL_DAYS,
        "dropped_days_reconcile": reconciliation["dropped_disagreed_symbol_days"] == 29,
        "calendar_gate_pass_with_warnings": calendar["status"] == "PASS_WITH_WARNINGS",
    }
    limitations = {
        "R1": {
            "risk": "All 313 V2 prediction dates lie inside the daily V1.1 test window.",
            "consequence": "Keep a one-way version boundary; never feed V2 findings back into V1.",
        },
        "R2": {
            "risk": "Post-outcome sample selection from full-day 30m rollup disagreement.",
            "dropped_symbol_days": 29,
            "reference_symbol_days": 638,
            "dropped_fraction": 29 / 638,
            "consequence": "Results apply only to accepted/available symbol-days, not a live population.",
        },
        "R3": {
            "risk": "The 30m source remains a reference-consistent prototype without independent verification.",
            "consequence": "Never use intraday close as the official target or claim independent accuracy.",
        },
        "R4": {
            "risk": "iTick volume and turnover scope is not reconciled with SET.",
            "consequence": "volume and turnover_value, including derived features, are prohibited.",
        },
        "R5": {
            "risk": "retrieved_at is a 2026 backfill timestamp.",
            "consequence": "It is audit-only and not evidence of historical availability.",
        },
        "R6": {
            "risk": "Validation/test contain only 62-63 days per symbol.",
            "consequence": "Report bootstrap CI width; lack of significance is not proof of no effect.",
        },
        "R7": {
            "risk": "Coverage is about 16 months and approximately one market regime.",
            "consequence": "Do not claim robustness across regimes.",
        },
    }
    payload = {
        **_foundation_header(Path(repo_root), checksums, run_dir.name, "f3_acceptance"),
        "status": "PASS_WITH_WARNINGS" if all(checks.values()) else "FAIL",
        "reconciliation": reconciliation,
        "checks": checks,
        "known_limitations": limitations,
        "test_values_accessed": False,
        "validation_values_accessed": False,
    }
    atomic_write_json(run_dir / "dataset_acceptance.json", payload)
    atomic_write_json(
        run_dir / "known_limitations.json",
        {**payload, "status": "RECORDED", "limitations": limitations},
    )
    return {"overall_status": payload["status"], "run_dir": str(run_dir), "artifacts": [str(run_dir / "dataset_acceptance.json"), str(run_dir / "known_limitations.json")]}


def run_f4(repo_root: Path, artifact_root: Path | None = None, run_id: str | None = None) -> dict[str, Any]:
    """Replay the 15:45 availability rule using calendar columns only."""
    run_dir, checksums, _ = _prepare_run(repo_root, artifact_root, run_id, "f4_pit")
    bars = _read_calendar_columns(repo_root)
    prediction_dates = sorted(bars["trade_date"].unique())
    cutoff_time = pd.Timestamp("15:45").time()
    eligible_mask = pd.Series(False, index=bars.index)
    for prediction_date in prediction_dates:
        same_day = bars["trade_date"] == prediction_date
        admitted = same_day & bars["is_complete"] & (bars["bar_end"].dt.time <= cutoff_time)
        eligible_mask |= admitted
    eligible = bars.loc[eligible_mask]
    latest_admitted = eligible["bar_end"].max().strftime("%H:%M")
    eligible_counts = (
        eligible.groupby(["symbol", "trade_date"], sort=True)
        .size()
        .rename("n_eligible_bars")
        .reset_index()
    )
    count_distribution = {
        str(int(key)): int(value)
        for key, value in eligible_counts["n_eligible_bars"].value_counts().sort_index().items()
    }
    checks = {
        "prediction_dates_replayed": len(prediction_dates) == EXPECTED_UNION_DATES,
        "symbol_days": bars[["symbol", "trade_date"]].drop_duplicates().shape[0] == EXPECTED_SYMBOL_DAYS,
        "feature_eligible_rows": len(eligible) == EXPECTED_ELIGIBLE_ROWS,
        "structurally_excluded_rows": len(bars) - len(eligible) == EXPECTED_EXCLUDED_ROWS,
        "latest_admitted_bar_end": latest_admitted == "15:30",
        "all_bars_complete": bool(bars["is_complete"].all()),
        "all_bars_in_set_window": bool(bars["is_set_trading_window"].all()),
    }
    header = _foundation_header(Path(repo_root), checksums, run_dir.name, "f4_pit")
    replay_payload = {
        **header,
        "status": "PASS" if all(checks.values()) else "FAIL",
        "cutoff": "15:45 Asia/Bangkok",
        "delivery_deadline_exclusive": "16:00 Asia/Bangkok",
        "availability_rule": "is_complete and trade_date <= prediction_date and (trade_date < prediction_date or bar_end <= cutoff)",
        "prediction_dates_replayed": len(prediction_dates),
        "window": {"start": str(min(prediction_dates)), "end": str(max(prediction_dates))},
        "feature_eligible_rows": int(len(eligible)),
        "structurally_excluded_rows": int(len(bars) - len(eligible)),
        "latest_admitted_bar_end": latest_admitted,
        "eligible_bars_per_symbol_day": {
            "min": int(eligible_counts["n_eligible_bars"].min()),
            "max": int(eligible_counts["n_eligible_bars"].max()),
            "distribution": count_distribution,
        },
        "eligible_rows_by_symbol": {
            symbol: int(count)
            for symbol, count in eligible.groupby("symbol").size().items()
        },
        "checks": checks,
        "calendar_columns_read": CALENDAR_COLUMNS,
        "ohlc_values_read": False,
        "target_values_read": False,
        "validation_values_accessed": False,
        "test_values_accessed": False,
    }
    pit_payload = {
        **header,
        "status": replay_payload["status"],
        "cutoff": replay_payload["cutoff"],
        "rule": replay_payload["availability_rule"],
        "latest_admitted_bar_end": latest_admitted,
        "lag_policy": "lag_0; bar_end equal to cutoff is admitted",
        "delivery_margin_minutes": 15,
        "replay_checks": checks,
        "calendar_columns_read": CALENDAR_COLUMNS,
        "ohlc_values_read": False,
        "target_values_read": False,
        "validation_values_accessed": False,
        "test_values_accessed": False,
    }
    atomic_write_json(run_dir / "cutoff_replay_v2.json", replay_payload)
    atomic_write_json(run_dir / "pit_contract.json", pit_payload)
    return {
        "overall_status": replay_payload["status"],
        "run_dir": str(run_dir),
        "artifacts": [str(run_dir / "pit_contract.json"), str(run_dir / "cutoff_replay_v2.json")],
    }


class SealedSplitError(RuntimeError):
    """Raised when a pre-test phase attempts to materialize test values."""


def assert_pretest_value_window(end_exclusive: date) -> None:
    """Reject any value read whose requested window reaches into the sealed test."""
    if end_exclusive > TEST_START:
        raise SealedSplitError(
            f"Pre-test value access must end at or before {TEST_START}; "
            f"requested end_exclusive={end_exclusive}"
        )


def _half_open_window(start: date, end_exclusive: date) -> dict[str, str]:
    return {"start_date": start.isoformat(), "end_date_exclusive": end_exclusive.isoformat()}


def _symbol_day_counts(frame: pd.DataFrame, start: date, end_exclusive: date) -> dict[str, int]:
    selected = frame[(frame["trade_date"] >= start) & (frame["trade_date"] < end_exclusive)]
    return {
        symbol: int(selected.loc[selected["symbol"] == symbol, ["symbol", "trade_date"]].drop_duplicates().shape[0])
        for symbol in ("KBANK", "ADVANC")
    }


def _bar_counts(frame: pd.DataFrame, start: date, end_exclusive: date, eligible_only: bool = False) -> int:
    selected = frame[(frame["trade_date"] >= start) & (frame["trade_date"] < end_exclusive)]
    if eligible_only:
        selected = selected[selected["bar_end"].dt.time <= pd.Timestamp("15:45").time()]
    return int(len(selected))


def _anchored_folds(sample_dates: list[date], anchor: int = 62, k: int = 4) -> list[dict[str, Any]]:
    rest = len(sample_dates) - anchor
    base, extra = divmod(rest, k)
    folds = []
    fit_end = anchor
    for index in range(k):
        val_size = base + (1 if index < extra else 0)
        val_end = fit_end + val_size
        fit_dates = sample_dates[:fit_end]
        val_dates = sample_dates[fit_end:val_end]
        folds.append(
            {
                "fold": index + 1,
                "fit_window": _half_open_window(fit_dates[0], fit_dates[-1] + timedelta(days=1)),
                "fit_union_dates": len(fit_dates),
                "validation_window": _half_open_window(val_dates[0], val_dates[-1] + timedelta(days=1)),
                "validation_union_dates": len(val_dates),
                "fit_dates": [item.isoformat() for item in fit_dates],
                "validation_dates": [item.isoformat() for item in val_dates],
            }
        )
        fit_end = val_end
    return folds


def run_f5(repo_root: Path, artifact_root: Path | None = None, run_id: str | None = None) -> dict[str, Any]:
    """Create chronological V2 splits, folds, warm-up, and the test seal."""
    run_dir, checksums, _ = _prepare_run(repo_root, artifact_root, run_id, "f5_split_seal")
    bars = _read_calendar_columns(repo_root)
    symbol_days = bars[["symbol", "trade_date"]].drop_duplicates()
    dates = sorted(symbol_days["trade_date"].unique())
    train_dates = [item for item in dates if item < date(2026, 2, 11)]
    valid_dates = [item for item in dates if date(2026, 2, 11) <= item < TEST_START]
    test_dates = [item for item in dates if TEST_START <= item < TEST_END_EXCLUSIVE]
    warm_up_dates = train_dates[:23]
    modeling_train_dates = train_dates[23:]
    modeling_train_symbol_days = int(
        symbol_days[symbol_days["trade_date"].isin(modeling_train_dates)].shape[0]
    )
    fold_definitions = _anchored_folds(modeling_train_dates)

    split_specs = {
        "train": (train_dates[0], date(2026, 2, 11)),
        "valid": (date(2026, 2, 11), TEST_START),
        "test": (TEST_START, TEST_END_EXCLUSIVE),
    }
    split_payload = {
        **_foundation_header(Path(repo_root), checksums, run_dir.name, "f5_split_seal"),
        "status": "PASS",
        "date_boundary_type": "half_open",
        "prediction_dates": len(dates),
        "symbol_days": int(len(symbol_days)),
        "splits": {},
        "coverage_asymmetry": {
            "single_symbol_union_dates": [
                item.isoformat()
                for item in dates
                if int(symbol_days.loc[symbol_days["trade_date"] == item, "symbol"].nunique()) == 1
            ],
            "policy": "retain all observed symbol-days; never inner join symbols",
        },
        "blind_test_start": BLIND_START.isoformat(),
        "test_values_accessed": False,
        "validation_values_accessed": False,
    }
    expected_split_counts = {
        "train": {"symbol_days": 359, "intraday_rows": 4733, "eligible_rows": 3656},
        "valid": {"symbol_days": 124, "intraday_rows": 1619, "eligible_rows": 1247},
        "test": {"symbol_days": 126, "intraday_rows": 1653, "eligible_rows": 1275},
    }
    split_checks = {}
    for name, (start, end_exclusive) in split_specs.items():
        sd_counts = _symbol_day_counts(bars, start, end_exclusive)
        actual = {
            "window": _half_open_window(start, end_exclusive),
            "dates": int(sum(1 for item in dates if start <= item < end_exclusive)),
            "symbol_days": int(sum(sd_counts.values())),
            "symbol_days_by_symbol": sd_counts,
            "intraday_rows": _bar_counts(bars, start, end_exclusive),
            "eligible_rows": _bar_counts(bars, start, end_exclusive, eligible_only=True),
        }
        split_payload["splits"][name] = actual
        split_checks[name] = actual["symbol_days"] == expected_split_counts[name]["symbol_days"] and actual["intraday_rows"] == expected_split_counts[name]["intraday_rows"] and actual["eligible_rows"] == expected_split_counts[name]["eligible_rows"]
    split_payload["checks"] = {
        **split_checks,
        "dates_exhaustive": len(train_dates) + len(valid_dates) + len(test_dates) == len(dates) == 313,
        "split_disjoint": set(train_dates).isdisjoint(valid_dates) and set(train_dates).isdisjoint(test_dates) and set(valid_dates).isdisjoint(test_dates),
        "blind_test_not_in_dataset": max(dates) < BLIND_START,
    }
    split_payload["status"] = "PASS" if all(split_payload["checks"].values()) else "FAIL"
    atomic_write_json(run_dir / "split_manifest.json", split_payload)

    fold_payload = {
        **_foundation_header(Path(repo_root), checksums, run_dir.name, "f5_split_seal"),
        "status": "PASS"
        if len(modeling_train_dates) == 165
        and modeling_train_symbol_days == 319
        and len(fold_definitions) == 4
        else "FAIL",
        "warm_up": {
            "union_dates": len(warm_up_dates),
            "window": _half_open_window(warm_up_dates[0], warm_up_dates[-1] + timedelta(days=1)),
            "symbol_days": int(symbol_days[symbol_days["trade_date"].isin(warm_up_dates)].shape[0]),
            "modeling_train_dates": len(modeling_train_dates),
            "policy": "causal context only; never a training sample",
        },
        "modeling_train": {
            "union_dates": len(modeling_train_dates),
            "symbol_days": modeling_train_symbol_days,
            "window": _half_open_window(
                modeling_train_dates[0], modeling_train_dates[-1] + timedelta(days=1)
            ),
        },
        "folds": fold_definitions,
        "anchor_union_dates": 62,
        "fold_count": 4,
        "test_values_accessed": False,
        "validation_values_accessed": False,
    }
    atomic_write_json(run_dir / "fold_definitions.json", fold_payload)

    artifact_tree = repo_root / "data" / "processed" / "task3_30m"
    test_artifacts = [
        path for path in artifact_tree.rglob("*")
        if path.is_file() and ("features_test" in path.name or "test_features" in path.name)
    ] if artifact_tree.is_dir() else []
    guard_self_test_passed = False
    try:
        assert_pretest_value_window(TEST_END_EXCLUSIVE)
    except SealedSplitError:
        guard_self_test_passed = True
    seal_payload = {
        **_foundation_header(Path(repo_root), checksums, run_dir.name, "f5_split_seal"),
        "status": "PASS" if not test_artifacts and guard_self_test_passed else "FAIL",
        "test_boundary": _half_open_window(TEST_START, TEST_END_EXCLUSIVE),
        "blind_test_start": BLIND_START.isoformat(),
        "test_values_accessed": False,
        "test_features_materialized": False,
        "test_artifacts_exist": bool(test_artifacts),
        "test_artifact_paths": [str(path) for path in test_artifacts],
        "guard_self_test_passed": guard_self_test_passed,
        "allowed_pre_test_test_access": ["checksum", "schema", "row_count", "date_boundary"],
        "guard": "SealedSplitError",
        "implementation_note": "Pre-test data loaders must filter trade_date < 2026-05-20 before materializing values.",
    }
    atomic_write_json(run_dir / "test_seal_attestation.json", seal_payload)
    overall = "PASS" if split_payload["status"] == "PASS" and fold_payload["status"] == "PASS" and seal_payload["status"] == "PASS" else "FAIL"
    return {"overall_status": overall, "run_dir": str(run_dir), "artifacts": [str(run_dir / name) for name in ("split_manifest.json", "fold_definitions.json", "test_seal_attestation.json")]}
