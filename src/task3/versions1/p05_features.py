"""Phase 5: build causal, model-ready features for Task 3.

The feature builder reads one chronological pre-test history, computes every
market feature inside a symbol, drops only the deterministic warm-up rows, and
then applies the train/validation boundaries.  It never materializes test
values.  Run from the repository root::

    python -m src.task3.versions1.p05_features
"""

from __future__ import annotations

import argparse
import logging
from collections.abc import Mapping, Sequence
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pyarrow.parquet as parquet

from .p00_config import (
    Task3Config,
    build_arg_parser,
    config_from_args,
    configure_logging,
)
from .p03_targets import (
    FINAL_MASTER_FILENAME,
    MASTER_CHECKSUMS_FILENAME,
    MASTER_MANIFEST_FILENAME,
    add_targets,
    default_master_dir,
    verify_master_checksum,
)
from .utils import (
    build_run_manifest,
    file_sha256,
    json_bytes,
    write_new,
    write_run_manifest,
)


FEATURE_PHASE = "features"
PHASE_SLUG = "phase-5-features"
FEATURE_REGISTRY_FILENAME = "feature_registry.json"
FEATURE_BUNDLE_FILENAME = "feature_bundle_spec.json"
CUTOFF_PROOF_FILENAME = "cutoff_proof.json"
WARMUP_FILENAME = "warmup_exclusions.json"
TEST_SEAL_FILENAME = "test_seal_attestation.json"
FEATURE_TRAIN_FILENAME = "features_train.parquet"
FEATURE_VALID_FILENAME = "features_valid.parquet"

EXPECTED_MASTER_COLUMNS = (
    "symbol",
    "trade_date",
    "open",
    "high",
    "low",
    "close",
    "volume",
    "is_complete",
)
MARKET_COLUMNS = ("open", "high", "low", "close", "volume")
CALENDAR_ALLOWLIST = frozenset({"day_of_week", "month", "prev_gap_days"})
FEATURE_WARMUP_ROWS = 21
EXPECTED_MAX_PREV_GAP_DAYS = 6
FORBIDDEN_FEATURE_SOURCES = frozenset(
    {"adjusted_close", "retrieved_at", "raw_record_id", "raw_file", "raw_sha256"}
)


class FeatureError(ValueError):
    """Raised when Phase 5 inputs or causal feature output violate the contract."""


def feature_bundle_spec() -> dict[str, list[str]]:
    """Return the frozen cumulative F0--F4 feature bundles."""
    f0 = ["close_lag_1"]
    f1 = f0 + [
        "close_lag_2",
        "close_lag_5",
        "close_lag_10",
        "close_delta_1",
        "close_delta_5",
        "return_1",
        "return_5",
        "close_ma_5",
        "close_ma_20",
        "close_to_ma_5",
        "close_to_ma_20",
    ]
    f2 = f1 + ["return_std_5", "return_std_20", "range_1", "body_1"]
    f3 = f2 + ["prev_gap_days", "day_of_week", "month"]
    f4 = f3 + ["volume_lag_1", "volume_change_1", "volume_to_ma_20"]
    return {"F0": f0, "F1": f1, "F2": f2, "F3": f3, "F4": f4}


def _market_entry(
    name: str,
    formula: str,
    lookback_rows: int,
    unit: str,
    bundles: Sequence[str],
    status: str,
    source_fields: Sequence[str],
    rationale: str,
    *,
    min_source_lag: int = 1,
) -> dict[str, Any]:
    return {
        "name": name,
        "feature_class": "market_data",
        "formula": formula,
        "min_source_lag": min_source_lag,
        "lookback_rows": lookback_rows,
        "unit": unit,
        "semantic_type": "continuous",
        "group_key": "symbol",
        "bundles": list(bundles),
        "status": status,
        "source_fields": list(source_fields),
        "available_at_cutoff": True,
        "rationale": rationale,
    }


def _calendar_entry(
    name: str,
    formula: str,
    lookback_rows: int,
    bundles: Sequence[str],
    rationale: str,
) -> dict[str, Any]:
    return {
        "name": name,
        "feature_class": "calendar",
        "formula": formula,
        "min_source_lag": 0,
        "lookback_rows": lookback_rows,
        "unit": "context",
        "semantic_type": "categorical" if name != "prev_gap_days" else "continuous",
        "group_key": "symbol",
        "bundles": list(bundles),
        "status": "core",
        "source_fields": ["trade_date"],
        "available_at_cutoff": True,
        "rationale": rationale,
    }


def feature_registry() -> list[dict[str, Any]]:
    """Return the complete, ordered registry for the frozen F0--F4 bundles."""
    all_bundles = ("F1", "F2", "F3", "F4")
    f2_bundles = ("F2", "F3", "F4")
    f3_bundles = ("F3", "F4")
    f4_bundles = ("F4",)
    entries = [
        _market_entry("close_lag_1", "close.shift(1) ภายใน symbol", 1, "THB", ("F0", "F1", "F2", "F3", "F4"), "core", ("close",), "ราคาปิดแถวก่อนหน้าเพื่อเป็น persistence control"),
        _market_entry("close_lag_2", "close.shift(2) ภายใน symbol", 1, "THB", all_bundles, "core", ("close",), "ราคาปิดย้อนหลังเพื่อจับ persistence หลาย lag", min_source_lag=2),
        _market_entry("close_lag_5", "close.shift(5) ภายใน symbol", 1, "THB", all_bundles, "core", ("close",), "ราคาปิดย้อนหลังหนึ่งสัปดาห์ซื้อขายโดยประมาณ", min_source_lag=5),
        _market_entry("close_lag_10", "close.shift(10) ภายใน symbol", 1, "THB", all_bundles, "core", ("close",), "ราคาปิดย้อนหลังเพื่อจับ momentum ระยะกลาง", min_source_lag=10),
        _market_entry("close_delta_1", "close.shift(1) - close.shift(2) ภายใน symbol", 2, "THB", all_bundles, "core", ("close",), "การเปลี่ยนแปลงราคาล่าสุด"),
        _market_entry("close_delta_5", "close.shift(1) - close.shift(6) ภายใน symbol", 6, "THB", all_bundles, "core", ("close",), "การเปลี่ยนแปลงสะสมระยะสั้น"),
        _market_entry("return_1", "close.shift(1) / close.shift(2) - 1 ภายใน symbol", 2, "ratio", all_bundles, "core", ("close",), "ผลตอบแทนแถวล่าสุดแบบ scale-free"),
        _market_entry("return_5", "close.shift(1) / close.shift(6) - 1 ภายใน symbol", 6, "ratio", all_bundles, "core", ("close",), "ผลตอบแทนสะสมระยะสั้นแบบ scale-free"),
        _market_entry("close_ma_5", "close.shift(1).rolling(5, min_periods=5).mean() ภายใน symbol", 5, "THB", all_bundles, "core", ("close",), "ค่าเฉลี่ยราคาย้อนหลังเพื่อจับแนวโน้มสั้น"),
        _market_entry("close_ma_20", "close.shift(1).rolling(20, min_periods=20).mean() ภายใน symbol", 20, "THB", all_bundles, "core", ("close",), "ค่าเฉลี่ยราคาย้อนหลังเพื่อจับแนวโน้มกลาง"),
        _market_entry("close_to_ma_5", "close.shift(1) / close_ma_5 - 1 ภายใน symbol", 5, "ratio", all_bundles, "core", ("close",), "ระยะห่างจากค่าเฉลี่ยสั้นเพื่อจับ mean reversion"),
        _market_entry("close_to_ma_20", "close.shift(1) / close_ma_20 - 1 ภายใน symbol", 20, "ratio", all_bundles, "core", ("close",), "ระยะห่างจากค่าเฉลี่ยกลางเพื่อจับ mean reversion"),
        _market_entry("return_std_5", "close.pct_change().shift(1).rolling(5, min_periods=5).std(ddof=1) ภายใน symbol", 6, "ratio", f2_bundles, "core", ("close",), "ความผันผวนผลตอบแทนระยะสั้น"),
        _market_entry("return_std_20", "close.pct_change().shift(1).rolling(20, min_periods=20).std(ddof=1) ภายใน symbol", 21, "ratio", f2_bundles, "core", ("close",), "ความผันผวนผลตอบแทนระยะกลาง"),
        _market_entry("range_1", "(high.shift(1)-low.shift(1)) / close.shift(1) ภายใน symbol", 1, "ratio", f2_bundles, "core", ("high", "low", "close"), "ช่วง high-low ของแท่งก่อนหน้าเทียบกับราคา"),
        _market_entry("body_1", "(close.shift(1)-open.shift(1)) / open.shift(1) ภายใน symbol", 1, "ratio", f2_bundles, "core", ("close", "open"), "ทิศทางและขนาด body ของแท่งก่อนหน้า"),
        _calendar_entry("prev_gap_days", "trade_date - previous trade_date ภายใน symbol", 1, f3_bundles, "อายุของข้อมูลตลาดแถวก่อนหน้าในวันปฏิทิน"),
        _calendar_entry("day_of_week", "trade_date.weekday()", 0, f3_bundles, "ฤดูกาลรายสัปดาห์ที่ทราบจากปฏิทินก่อน cutoff"),
        _calendar_entry("month", "trade_date.month", 0, f3_bundles, "ฤดูกาลรายเดือนที่ทราบจากปฏิทินก่อน cutoff"),
        _market_entry("volume_lag_1", "volume.shift(1) ภายใน symbol", 1, "shares", f4_bundles, "experimental", ("volume",), "ปริมาณซื้อขายของแถวก่อนหน้า"),
        _market_entry("volume_change_1", "volume.shift(1) / volume.shift(2) - 1 ภายใน symbol", 2, "ratio", f4_bundles, "experimental", ("volume",), "การเปลี่ยนแปลงปริมาณซื้อขายล่าสุด"),
        _market_entry("volume_to_ma_20", "volume.shift(1) / volume.shift(1).rolling(20, min_periods=20).mean() - 1 ภายใน symbol", 20, "ratio", f4_bundles, "experimental", ("volume",), "ปริมาณซื้อขายแถวก่อนหน้าเทียบค่าเฉลี่ยกลาง"),
    ]
    _validate_registry(entries)
    return entries


def _validate_registry(registry: Sequence[Mapping[str, Any]]) -> None:
    required = {
        "name", "feature_class", "formula", "min_source_lag", "lookback_rows",
        "unit", "semantic_type", "group_key", "bundles", "status",
        "source_fields", "available_at_cutoff", "rationale",
    }
    names: set[str] = set()
    for item in registry:
        missing = required - set(item)
        if missing:
            raise FeatureError(f"Feature registry entry is missing fields: {sorted(missing)}")
        name = str(item["name"])
        if name in names:
            raise FeatureError(f"Duplicate feature registry entry: {name}")
        names.add(name)
        if not item["available_at_cutoff"]:
            raise FeatureError(f"Feature is not available at cutoff: {name}")
        if item["feature_class"] == "market_data" and item["min_source_lag"] < 1:
            raise FeatureError(f"Market feature has invalid source lag: {name}")
        if item["feature_class"] == "calendar" and name not in CALENDAR_ALLOWLIST:
            raise FeatureError(f"Calendar feature is not allowlisted: {name}")
        if item["feature_class"] not in {"market_data", "calendar"}:
            raise FeatureError(f"Unknown feature class: {item['feature_class']!r}")


def feature_names() -> tuple[str, ...]:
    """Return feature columns in registry order."""
    return tuple(item["name"] for item in feature_registry())


def _as_date_series(values: pd.Series) -> pd.Series:
    return pd.to_datetime(values).dt.date


def _safe_ratio(
    numerator: pd.Series,
    denominator: pd.Series,
    audit: dict[str, int],
    name: str,
) -> pd.Series:
    denominator_array = denominator.astype("float64")
    valid = np.isfinite(denominator_array) & (denominator_array > 0)
    invalid_denominator = np.isfinite(denominator_array) & (denominator_array <= 0)
    invalid_denominator |= np.isinf(denominator_array)
    audit[name] = int(invalid_denominator.sum())
    result = pd.Series(np.nan, index=numerator.index, dtype="float64")
    result.loc[valid] = numerator.astype("float64").loc[valid] / denominator_array.loc[valid]
    return result


def _build_symbol_features(group: pd.DataFrame) -> tuple[pd.DataFrame, dict[str, int]]:
    group = group.sort_values("trade_date", kind="stable").copy()
    for column in MARKET_COLUMNS:
        group[column] = group[column].astype("float64")
    audit: dict[str, int] = {}
    close = group["close"]
    open_ = group["open"]
    high = group["high"]
    low = group["low"]
    volume = group["volume"]
    close_prev = group["close_prev"]
    close_lag_2 = close.shift(2)
    close_lag_5 = close.shift(5)
    close_lag_10 = close.shift(10)
    group["close_lag_1"] = close_prev
    group["close_lag_2"] = close_lag_2
    group["close_lag_5"] = close_lag_5
    group["close_lag_10"] = close_lag_10
    group["close_delta_1"] = close.shift(1) - close.shift(2)
    group["close_delta_5"] = close.shift(1) - close.shift(6)
    group["return_1"] = _safe_ratio(close.shift(1), close.shift(2), audit, "return_1") - 1.0
    group["return_5"] = _safe_ratio(close.shift(1), close.shift(6), audit, "return_5") - 1.0
    group["close_ma_5"] = close.shift(1).rolling(5, min_periods=5).mean()
    group["close_ma_20"] = close.shift(1).rolling(20, min_periods=20).mean()
    group["close_to_ma_5"] = _safe_ratio(close_prev, group["close_ma_5"], audit, "close_to_ma_5") - 1.0
    group["close_to_ma_20"] = _safe_ratio(close_prev, group["close_ma_20"], audit, "close_to_ma_20") - 1.0
    prior_returns = close.pct_change().shift(1)
    group["return_std_5"] = prior_returns.rolling(5, min_periods=5).std(ddof=1)
    group["return_std_20"] = prior_returns.rolling(20, min_periods=20).std(ddof=1)
    group["range_1"] = _safe_ratio(high.shift(1) - low.shift(1), close_prev, audit, "range_1")
    group["body_1"] = _safe_ratio(close_prev - open_.shift(1), open_.shift(1), audit, "body_1")
    previous_date = group["trade_date"].shift(1)
    group["prev_gap_days"] = [
        (current - previous).days if pd.notna(previous) else np.nan
        for current, previous in zip(group["trade_date"], previous_date, strict=True)
    ]
    group["day_of_week"] = [current.weekday() for current in group["trade_date"]]
    group["month"] = [current.month for current in group["trade_date"]]
    group["volume_lag_1"] = volume.shift(1)
    group["volume_change_1"] = _safe_ratio(volume.shift(1), volume.shift(2), audit, "volume_change_1") - 1.0
    volume_ma_20 = volume.shift(1).rolling(20, min_periods=20).mean()
    group["volume_to_ma_20"] = _safe_ratio(volume.shift(1), volume_ma_20, audit, "volume_to_ma_20") - 1.0
    return group, audit


def build_features(frame: pd.DataFrame) -> pd.DataFrame:
    """Build all frozen features from prior rows without reading future values."""
    missing = [column for column in EXPECTED_MASTER_COLUMNS if column not in frame.columns]
    if missing:
        raise FeatureError(f"Feature input is missing required columns: {missing}")
    if frame.empty:
        raise FeatureError("Feature input is empty")
    if frame[list(EXPECTED_MASTER_COLUMNS)].isna().any().any():
        raise FeatureError("Feature input has null values in required columns")
    if not frame["is_complete"].astype(bool).all():
        raise FeatureError("Feature input contains incomplete bars")
    source = frame.copy()
    source["trade_date"] = _as_date_series(source["trade_date"])
    if source.duplicated(subset=["symbol", "trade_date"]).any():
        raise FeatureError("Feature input has duplicate (symbol, trade_date) rows")
    source = source.sort_values(["symbol", "trade_date"], kind="stable").reset_index(drop=True)
    source = add_targets(source)
    built_groups: list[pd.DataFrame] = []
    audit_by_symbol: dict[str, dict[str, int]] = {}
    for symbol, group in source.groupby("symbol", sort=True, observed=True):
        built, audit = _build_symbol_features(group)
        built_groups.append(built)
        audit_by_symbol[str(symbol)] = audit
    result = pd.concat(built_groups, ignore_index=True)
    result = result.sort_values(["symbol", "trade_date"], kind="stable").reset_index(drop=True)
    result.attrs["denominator_audit"] = audit_by_symbol
    return result


def drop_warmup(frame: pd.DataFrame) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Drop the deterministic per-symbol warm-up and reject bad finite values."""
    names = list(feature_names())
    missing = [column for column in names if column not in frame.columns]
    if missing:
        raise FeatureError(f"Cannot drop warm-up; missing features: {missing}")
    denominator_audit = frame.attrs.get("denominator_audit", {})
    denominator_failures = {
        symbol: {name: count for name, count in audit.items() if count > 0}
        for symbol, audit in denominator_audit.items()
    }
    denominator_failures = {
        symbol: failures
        for symbol, failures in denominator_failures.items()
        if failures
    }
    if denominator_failures:
        raise FeatureError(f"Invalid denominator values: {denominator_failures}")
    source = frame.sort_values(["symbol", "trade_date"], kind="stable").reset_index(drop=True)
    kept_groups: list[pd.DataFrame] = []
    warmup_rows: dict[str, int] = {}
    for symbol, group in source.groupby("symbol", sort=True, observed=True):
        group = group.reset_index(drop=True)
        valid_mask = group[names].notna().all(axis=1)
        first_valid = int(valid_mask.to_numpy().argmax()) if valid_mask.any() else len(group)
        if first_valid != FEATURE_WARMUP_ROWS:
            raise FeatureError(
                f"Warm-up contract expected {FEATURE_WARMUP_ROWS} rows for {symbol}, got {first_valid}"
            )
        usable = group.iloc[first_valid:].copy()
        nonfinite = ~np.isfinite(usable[names].to_numpy(dtype="float64"))
        if nonfinite.any():
            bad_count = int(nonfinite.sum())
            raise FeatureError(f"Non-finite feature values after warm-up for {symbol}: {bad_count}")
        warmup_rows[str(symbol)] = first_valid
        kept_groups.append(usable)
    if not kept_groups:
        raise FeatureError("No rows remain after warm-up")
    result = pd.concat(kept_groups, ignore_index=True)
    result.attrs.update(frame.attrs)
    report = {
        "warmup_rows_by_symbol": warmup_rows,
        "warmup_policy": f"Drop rows before the first finite row; expected maximum warm-up is {FEATURE_WARMUP_ROWS} rows.",
        "rows_before": int(len(frame)),
        "rows_after": int(len(result)),
        "denominator_audit": denominator_audit,
        "denominator_audit_passed": not denominator_failures,
    }
    return result, report


def verify_cutoff(frame: pd.DataFrame, *, test_start: date) -> dict[str, Any]:
    """Prove that a feature frame contains no row at or after the test boundary."""
    if "trade_date" not in frame:
        raise FeatureError("Cutoff verification requires trade_date")
    dates = _as_date_series(frame["trade_date"])
    violations = int((dates >= test_start).sum())
    if violations:
        raise FeatureError(f"Feature frame contains {violations} test-boundary rows")
    return {
        "test_start": test_start.isoformat(),
        "max_trade_date": dates.max().isoformat(),
        "rows_checked": int(len(frame)),
        "rows_at_or_after_test_start": violations,
        "passed": True,
    }


def cutoff_feature_checks(
    registry: Sequence[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    """Return an explicit cutoff-availability check for every registered feature."""
    checks: list[dict[str, Any]] = []
    for item in registry:
        feature_class = item["feature_class"]
        market_lag_ok = feature_class != "market_data" or item["min_source_lag"] >= 1
        calendar_allowlisted = (
            feature_class != "calendar" or item["name"] in CALENDAR_ALLOWLIST
        )
        forbidden_sources_absent = not (
            set(item["source_fields"]) & FORBIDDEN_FEATURE_SOURCES
        )
        passed = bool(
            market_lag_ok
            and calendar_allowlisted
            and item["available_at_cutoff"]
            and forbidden_sources_absent
        )
        checks.append(
            {
                "name": item["name"],
                "feature_class": feature_class,
                "min_source_lag": item["min_source_lag"],
                "lookback_rows": item["lookback_rows"],
                "market_lag_ok": market_lag_ok,
                "calendar_allowlisted": calendar_allowlisted,
                "available_at_cutoff": item["available_at_cutoff"],
                "forbidden_sources_absent": forbidden_sources_absent,
                "passed": passed,
            }
        )
    return checks


def _read_pretest_history(
    config: Task3Config,
    *,
    master_dir: Path | None = None,
    master_manifest: Path | None = None,
    master_checksums: Path | None = None,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    resolved_dir = master_dir or default_master_dir(config.paths.split_dir)
    master_path = resolved_dir / FINAL_MASTER_FILENAME
    manifest_path = master_manifest or resolved_dir / MASTER_MANIFEST_FILENAME
    checksums_path = master_checksums or resolved_dir / MASTER_CHECKSUMS_FILENAME
    checksum_report = verify_master_checksum(master_path, manifest_path, checksums_path)
    test_start = config.evaluation_splits["test"]["start_date"]
    table = parquet.read_table(
        master_path,
        columns=list(EXPECTED_MASTER_COLUMNS),
        filters=[("trade_date", "<", test_start)],
    )
    source = table.to_pandas()
    if source.empty:
        raise FeatureError("Pre-test Master V1 history is empty")
    source["trade_date"] = _as_date_series(source["trade_date"])
    for column in MARKET_COLUMNS:
        source[column] = source[column].astype("float64")
    if source["trade_date"].max() >= test_start:
        raise FeatureError("Phase 5 materialized test rows")
    if set(source["symbol"]) != set(config.symbols):
        raise FeatureError("Pre-test history symbols do not match configuration")
    if not source["is_complete"].astype(bool).all():
        raise FeatureError("Pre-test history contains incomplete bars")
    return source, {
        "master_path": str(master_path),
        "master_sha256": checksum_report["actual_sha256"],
        "row_filter": f"trade_date < {test_start.isoformat()}",
        "test_values_materialized": False,
        "source_rows": int(len(source)),
        "source_counts_by_symbol": {
            str(symbol): int(count) for symbol, count in source["symbol"].value_counts().items()
        },
        "max_trade_date_loaded": source["trade_date"].max().isoformat(),
    }


def _write_feature_frame(frame: pd.DataFrame, path: Path) -> None:
    output_columns = ["symbol", "trade_date", "target_level", "target_delta", "close_prev"] + list(feature_names())
    if frame[output_columns].isna().any().any():
        raise FeatureError(f"Cannot write feature frame with null values: {path}")
    frame[output_columns].to_parquet(path, index=False)


def run_features(
    config: Task3Config,
    logger: logging.Logger,
    *,
    master_dir: Path | None = None,
    master_manifest: Path | None = None,
    master_checksums: Path | None = None,
) -> int:
    """Run Phase 5 and write train/valid feature artifacts plus evidence."""
    started = datetime.now(UTC)
    output_dir = config.output_dir(FEATURE_PHASE)
    output_dir.mkdir(parents=True, exist_ok=False)
    history, loading = _read_pretest_history(
        config,
        master_dir=master_dir,
        master_manifest=master_manifest,
        master_checksums=master_checksums,
    )
    built = build_features(history)
    cutoff = verify_cutoff(built, test_start=config.evaluation_splits["test"]["start_date"])
    usable, warmup = drop_warmup(built)
    train_window = config.evaluation_splits["train"]
    train_history = built.loc[
        (built["trade_date"] >= train_window["start_date"])
        & (built["trade_date"] < train_window["end_date_exclusive"])
    ]
    max_prev_gap_days = {
        str(symbol): int(value)
        for symbol, value in train_history.groupby(
            "symbol", observed=True
        )["prev_gap_days"].max().items()
    }
    if any(value != EXPECTED_MAX_PREV_GAP_DAYS for value in max_prev_gap_days.values()):
        raise FeatureError(
            "prev_gap_days maximum differs from frozen Phase 2 evidence: "
            f"{max_prev_gap_days}"
        )
    split_frames: dict[str, pd.DataFrame] = {}
    split_counts: dict[str, dict[str, int]] = {}
    for split in ("train", "valid"):
        window = config.evaluation_splits[split]
        mask = (usable["trade_date"] >= window["start_date"]) & (
            usable["trade_date"] < window["end_date_exclusive"]
        )
        split_frame = usable.loc[mask].copy().reset_index(drop=True)
        split_frames[split] = split_frame
        split_counts[split] = {
            str(symbol): int(count) for symbol, count in split_frame["symbol"].value_counts().items()
        }
        if split_frame.empty:
            raise FeatureError(f"No usable rows remain for {split}")
        verify_cutoff(split_frame, test_start=config.evaluation_splits["test"]["start_date"])

    registry = feature_registry()
    registry_payload = {"phase": PHASE_SLUG, "features": registry}
    registry_path = output_dir / FEATURE_REGISTRY_FILENAME
    write_new(registry_path, json_bytes(registry_payload))
    registry_sha = file_sha256(registry_path)
    bundle_payload = {
        "phase": PHASE_SLUG,
        "bundles": feature_bundle_spec(),
        "registry_sha256": registry_sha,
        "selection_policy": "Phase 7 selects one cumulative bundle per symbol using Ridge on train folds only.",
    }
    bundle_path = output_dir / FEATURE_BUNDLE_FILENAME
    write_new(bundle_path, json_bytes(bundle_payload))

    train_path = output_dir / FEATURE_TRAIN_FILENAME
    valid_path = output_dir / FEATURE_VALID_FILENAME
    _write_feature_frame(split_frames["train"], train_path)
    _write_feature_frame(split_frames["valid"], valid_path)
    outputs = {
        FEATURE_REGISTRY_FILENAME: file_sha256(registry_path),
        FEATURE_BUNDLE_FILENAME: file_sha256(bundle_path),
        FEATURE_TRAIN_FILENAME: file_sha256(train_path),
        FEATURE_VALID_FILENAME: file_sha256(valid_path),
    }

    per_feature_checks = cutoff_feature_checks(registry)
    if not all(item["passed"] for item in per_feature_checks):
        raise FeatureError("One or more feature cutoff checks failed")
    cutoff_proof = {
        "phase": PHASE_SLUG,
        "source_order": "pre-test history -> symbol/date sort -> causal feature construction -> warm-up drop -> train/valid boundary",
        "test_start": config.evaluation_splits["test"]["start_date"].isoformat(),
        "source_filter": loading["row_filter"],
        "checks": {
            "registry_valid": True,
            "market_features_prior_lag": all(item["min_source_lag"] >= 1 for item in registry if item["feature_class"] == "market_data"),
            "calendar_allowlist": all(item["name"] in CALENDAR_ALLOWLIST for item in registry if item["feature_class"] == "calendar"),
            "all_available_at_cutoff": all(item["available_at_cutoff"] for item in registry),
            "features_before_test_boundary": cutoff["passed"],
            "denominator_audit_passed": warmup["denominator_audit_passed"],
            "prev_gap_matches_phase2": all(
                value == EXPECTED_MAX_PREV_GAP_DAYS
                for value in max_prev_gap_days.values()
            ),
        },
        "feature_checks": per_feature_checks,
        "max_prev_gap_days_by_symbol": max_prev_gap_days,
        "registry_sha256": registry_sha,
        "rows_after_warmup_by_split": {split: int(len(frame)) for split, frame in split_frames.items()},
        "test_values_materialized": False,
    }
    cutoff_path = output_dir / CUTOFF_PROOF_FILENAME
    write_new(cutoff_path, json_bytes(cutoff_proof))
    warmup_path = output_dir / WARMUP_FILENAME
    write_new(warmup_path, json_bytes({"phase": PHASE_SLUG, **warmup, "rows_by_split": split_counts}))
    seal = {
        "phase": PHASE_SLUG,
        "test_values_used": False,
        "test_features_materialized": False,
        "test_boundary": config.evaluation_splits["test"]["start_date"].isoformat(),
        "source_filter": loading["row_filter"],
        "source_rows_materialized": loading["source_rows"],
        "source_counts_by_symbol": loading["source_counts_by_symbol"],
        "max_trade_date_materialized": loading["max_trade_date_loaded"],
        "artifacts": {
            FEATURE_TRAIN_FILENAME: {"rows": int(len(split_frames["train"])), "max_trade_date": split_frames["train"]["trade_date"].max().isoformat()},
            FEATURE_VALID_FILENAME: {"rows": int(len(split_frames["valid"])), "max_trade_date": split_frames["valid"]["trade_date"].max().isoformat()},
        },
        "assertion": "No Phase 5 artifact contains a row at or after the test boundary; test features are deferred to Phase 10.",
    }
    seal_path = output_dir / TEST_SEAL_FILENAME
    write_new(seal_path, json_bytes(seal))
    outputs.update({CUTOFF_PROOF_FILENAME: file_sha256(cutoff_path), WARMUP_FILENAME: file_sha256(warmup_path), TEST_SEAL_FILENAME: file_sha256(seal_path)})

    manifest_path = master_manifest or Path(loading["master_path"]).with_name(MASTER_MANIFEST_FILENAME)
    checksums_path = master_checksums or Path(loading["master_path"]).with_name(MASTER_CHECKSUMS_FILENAME)
    manifest = build_run_manifest(
        run_id=config.run_id,
        phase=PHASE_SLUG,
        code_version=config.code_version,
        config_sha256=config.config_sha256,
        inputs={
            str(config.paths.config_path): config.config_sha256,
            str(config.paths.symbols_path): config.symbols_sha256,
            loading["master_path"]: loading["master_sha256"],
            str(manifest_path): file_sha256(manifest_path),
            str(checksums_path): file_sha256(checksums_path),
        },
        outputs=outputs,
        seed=config.seed,
        status="PASS",
        extra={
            "symbols": list(config.symbols),
            "evaluated_splits": ["train", "valid"],
            "feature_count": len(registry),
            "feature_bundles": feature_bundle_spec(),
            "split_counts": split_counts,
            "test_values_used": False,
            "test_features_materialized": False,
        },
    )
    run_manifest_path = write_run_manifest(output_dir, manifest)
    elapsed = (datetime.now(UTC) - started).total_seconds()
    logger.info("workload=%s status=PASS output=%s manifest=%s elapsed_seconds=%.3f", FEATURE_PHASE, output_dir, run_manifest_path, elapsed)
    print(train_path)
    return 0


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    """Parse shared Task 3 arguments plus optional Master V1 path overrides."""
    parser = build_arg_parser(__doc__ or "Task 3 feature engineering")
    parser.add_argument("--master-dir", type=Path, default=None)
    parser.add_argument("--master-manifest", type=Path, default=None)
    parser.add_argument("--master-checksums", type=Path, default=None)
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    """Run the Phase 5 feature engineering workload."""
    args = parse_args(argv)
    config = config_from_args(args)
    logger = configure_logging(run_id=config.run_id, level=config.log_level)
    return run_features(
        config,
        logger,
        master_dir=args.master_dir,
        master_manifest=args.master_manifest,
        master_checksums=args.master_checksums,
    )


if __name__ == "__main__":
    raise SystemExit(main())
