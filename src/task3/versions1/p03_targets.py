"""Phase 3: define Task 3 price-level and price-delta targets.

Targets are built from the complete released Master V1 before evaluation split
boundaries are applied.  This preserves the previous trading row for the first
row of validation and test, which is known information at the 15:45 cutoff.

Run from the repository root::

    python -m src.task3.versions1.p03_targets
"""

from __future__ import annotations

import argparse
import logging
from collections.abc import Mapping, Sequence
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pandas as pd

from .p00_config import (
    DEFAULT_SPLIT_DIR,
    SPLITS,
    Task3Config,
    build_arg_parser,
    config_from_args,
    configure_logging,
)
from .utils import (
    build_run_manifest,
    file_sha256,
    json_bytes,
    load_json,
    write_new,
    write_run_manifest,
)


TARGET_PHASE = "target"
PHASE_SLUG = "phase-3-target-definition"
FINAL_MASTER_FILENAME = "master_prices_v1.parquet"
MASTER_MANIFEST_FILENAME = "master_prices_v1.manifest.json"
MASTER_CHECKSUMS_FILENAME = "master_prices_v1.checksums.json"
TARGET_SPEC_FILENAME = "target_spec.json"
TARGET_STATS_FILENAME = "target_stats.json"
EXPECTED_SYMBOLS = ("KBANK", "ADVANC")
EXPECTED_SPLIT_COUNTS = {
    "train": {"KBANK": 1702, "ADVANC": 1702},
    "valid": {"KBANK": 289, "ADVANC": 312},
    "test": {"KBANK": 358, "ADVANC": 358},
}
REQUIRED_MASTER_COLUMNS = ("symbol", "trade_date", "close")
TARGET_COLUMNS = ("close_prev", "target_level", "target_delta")
FLOAT_TOLERANCE = 1e-10


class TargetDefinitionError(ValueError):
    """Raised when the Master V1 target input violates the Phase 3 contract."""


def default_master_dir(split_dir: Path = DEFAULT_SPLIT_DIR) -> Path:
    """Return the Final Master V1 directory associated with a split directory."""
    return split_dir.parent / "master-prices-v1"


def verify_master_checksum(
    master_path: Path,
    manifest_path: Path,
    checksums_path: Path,
) -> dict[str, Any]:
    """Verify the master Parquet against both its manifest and checksum release file."""
    actual = file_sha256(master_path)
    manifest = load_json(manifest_path)
    declared_manifest = manifest.get("output_sha256")
    checksums = load_json(checksums_path)
    declared_checksum = checksums.get("outputs", {}).get(FINAL_MASTER_FILENAME)
    result = {
        "path": str(master_path),
        "actual_sha256": actual,
        "manifest_sha256": declared_manifest,
        "checksums_sha256": declared_checksum,
        "manifest_matches": actual == declared_manifest,
        "checksums_matches": actual == declared_checksum,
        "release_status": manifest.get("status"),
        "release_approved": manifest.get("release_approved"),
    }
    if not result["manifest_matches"] or not result["checksums_matches"]:
        raise TargetDefinitionError(
            "Master V1 checksum mismatch: "
            f"manifest_matches={result['manifest_matches']} "
            f"checksums_matches={result['checksums_matches']}"
        )
    if manifest.get("status") != "PASS" or manifest.get("release_approved") is not True:
        raise TargetDefinitionError("Master V1 manifest is not an approved PASS release")
    return result


def load_master(
    master_path: Path,
    *,
    manifest_path: Path | None = None,
    checksums_path: Path | None = None,
    expected_symbols: Sequence[str] = EXPECTED_SYMBOLS,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Load and validate Master V1 after verifying its immutable release checksum."""
    manifest_file = manifest_path or master_path.with_name(MASTER_MANIFEST_FILENAME)
    checksums_file = checksums_path or master_path.with_name(MASTER_CHECKSUMS_FILENAME)
    checksum_report = verify_master_checksum(master_path, manifest_file, checksums_file)
    frame = pd.read_parquet(master_path)
    missing = [column for column in REQUIRED_MASTER_COLUMNS if column not in frame.columns]
    if missing:
        raise TargetDefinitionError(f"Master V1 is missing required columns: {missing}")
    if frame[list(REQUIRED_MASTER_COLUMNS)].isna().any().any():
        raise TargetDefinitionError("Master V1 has null values in target-defining columns")
    if set(frame["symbol"]) != set(expected_symbols):
        raise TargetDefinitionError(
            f"Master V1 symbols do not match the configured set: {sorted(set(frame['symbol']))}"
        )
    duplicate_key = frame.duplicated(subset=["symbol", "trade_date"])
    if duplicate_key.any():
        raise TargetDefinitionError("Master V1 has duplicate (symbol, trade_date) rows")
    frame = frame.copy()
    frame["close"] = frame["close"].astype("float64")
    frame["trade_date"] = pd.to_datetime(frame["trade_date"]).dt.date
    frame = frame.sort_values(["symbol", "trade_date"], kind="stable").reset_index(drop=True)
    return frame, checksum_report


def build_target_level(frame: pd.DataFrame) -> pd.Series:
    """Return the reporting target ``y_t = close_t`` on the raw THB scale."""
    if "close" not in frame:
        raise TargetDefinitionError("Target level requires a close column")
    return frame["close"].astype("float64").rename("target_level")


def build_target_delta(frame: pd.DataFrame) -> pd.DataFrame:
    """Return same-symbol previous close and ``delta_t = close_t - close_(t-1)``."""
    for column in ("symbol", "close"):
        if column not in frame:
            raise TargetDefinitionError(f"Target delta requires a {column!r} column")
    ordered = frame.sort_values(["symbol", "trade_date"], kind="stable").reset_index(drop=True)
    previous = ordered.groupby("symbol", observed=True)["close"].shift(1)
    return pd.DataFrame(
        {
            "close_prev": previous,
            "target_delta": ordered["close"].astype("float64") - previous,
        }
    )


def add_targets(frame: pd.DataFrame) -> pd.DataFrame:
    """Build both parameterizations on the continuous, sorted Master V1 series."""
    ordered = frame.sort_values(["symbol", "trade_date"], kind="stable").reset_index(drop=True)
    delta = build_target_delta(ordered)
    result = ordered.copy()
    result["close_prev"] = delta["close_prev"]
    result["target_level"] = build_target_level(ordered)
    result["target_delta"] = delta["target_delta"]
    return result


def apply_split_boundaries(
    targets: pd.DataFrame,
    windows: Mapping[str, Mapping[str, date]],
) -> dict[str, pd.DataFrame]:
    """Apply configured chronological boundaries after targets have been created."""
    if not set(windows) >= set(SPLITS):
        raise TargetDefinitionError(f"Missing split windows; expected {SPLITS}")
    result: dict[str, pd.DataFrame] = {}
    assigned = pd.Series(False, index=targets.index)
    for split in SPLITS:
        window = windows[split]
        mask = (targets["trade_date"] >= window["start_date"]) & (
            targets["trade_date"] < window["end_date_exclusive"]
        )
        if (assigned & mask).any():
            raise TargetDefinitionError(f"Split windows overlap at {split}")
        assigned |= mask
        result[split] = targets.loc[mask].copy().reset_index(drop=True)
    if not bool(assigned.all()):
        missing_rows = int((~assigned).sum())
        raise TargetDefinitionError(f"{missing_rows} Master V1 rows fall outside split windows")
    return result


def reconstruct_from_delta(close_prev: pd.Series, predicted_delta: pd.Series) -> pd.Series:
    """Convert a delta prediction back to the reporting price scale."""
    if len(close_prev) != len(predicted_delta):
        raise ValueError("close_prev and predicted_delta must have the same length")
    return (close_prev.astype("float64") + predicted_delta.astype("float64")).rename(
        "reconstructed_close"
    )


def _series_stats(series: pd.Series) -> dict[str, float | int]:
    """Return JSON-safe descriptive statistics for a non-null target series."""
    clean = series.dropna().astype("float64")
    if clean.empty:
        return {"count": 0}
    return {
        "count": int(clean.size),
        "mean": round(float(clean.mean()), 6),
        "std": round(float(clean.std()), 6),
        "min": round(float(clean.min()), 6),
        "p25": round(float(clean.quantile(0.25)), 6),
        "median": round(float(clean.median()), 6),
        "p75": round(float(clean.quantile(0.75)), 6),
        "max": round(float(clean.max()), 6),
    }


def target_stats(
    split_frames: Mapping[str, pd.DataFrame],
) -> dict[str, Any]:
    """Summarise train/valid target values while keeping test values sealed.

    Phase 3 must build targets from Master V1 so boundary carry-over can be
    verified, but it must not expose test distributions before final evaluation.
    Test therefore receives only row counts here; its values are first reported
    in Phase 10.
    """
    by_split: dict[str, Any] = {}
    for split in SPLITS:
        frame = split_frames[split]
        by_symbol: dict[str, Any] = {}
        for symbol, group in frame.groupby("symbol", observed=True, sort=True):
            usable = group.dropna(subset=["close_prev", "target_delta"])
            summary: dict[str, Any] = {
                "source_rows": int(len(group)),
                "usable_rows": int(len(usable)),
                "dropped_rows": int(len(group) - len(usable)),
            }
            if split != "test":
                summary.update(
                    {
                        "close_prev": _series_stats(usable["close_prev"]),
                        "target_level": _series_stats(usable["target_level"]),
                        "target_delta": _series_stats(usable["target_delta"]),
                    }
                )
            by_symbol[str(symbol)] = summary
        by_split[split] = {
            "source_rows": int(len(frame)),
            "usable_rows": int(frame["target_delta"].notna().sum()),
            "dropped_rows": int(frame["target_delta"].isna().sum()),
            "by_symbol": by_symbol,
        }
    return {
        "phase": PHASE_SLUG,
        "definition": (
            "Value statistics are calculated after target creation for train and valid only;"
            " test contains counts only until Phase 10."
        ),
        "delta_formula": "target_delta = close_t - close_prev",
        "value_stats_splits": ["train", "valid"],
        "by_split": by_split,
    }


def _counts_by_symbol(frame: pd.DataFrame) -> dict[str, int]:
    """Return symbol counts as plain integers."""
    return {str(symbol): int(count) for symbol, count in frame["symbol"].value_counts().items()}


def validate_targets(
    targets: pd.DataFrame,
    split_frames: Mapping[str, pd.DataFrame],
    *,
    expected_symbols: Sequence[str] = EXPECTED_SYMBOLS,
) -> dict[str, Any]:
    """Validate target formulas, split counts and boundary carry-over rows."""
    checks: dict[str, bool] = {}
    checks["target_columns_present"] = all(column in targets for column in TARGET_COLUMNS)
    checks["level_matches_close"] = bool(
        (targets["target_level"] - targets["close"]).abs().max() <= FLOAT_TOLERANCE
    )
    expected_previous = targets.groupby("symbol", observed=True)["close"].shift(1)
    checks["previous_close_matches_same_symbol_lag"] = bool(
        targets["close_prev"].equals(expected_previous)
    )
    expected_delta = targets["close"] - targets["close_prev"]
    checks["delta_matches_formula"] = bool(
        (targets["target_delta"] - expected_delta).dropna().abs().max() <= FLOAT_TOLERANCE
    )
    expected_symbol_count = len(tuple(expected_symbols))
    checks["only_first_row_per_symbol_has_no_previous_close"] = bool(
        targets["close_prev"].isna().sum() == expected_symbol_count
    )
    checks["dropped_rows_are_in_train"] = bool(
        split_frames["train"]["close_prev"].isna().sum() == expected_symbol_count
        and all(split_frames[split]["close_prev"].notna().all() for split in ("valid", "test"))
    )
    checks["split_counts_match_release"] = all(
        _counts_by_symbol(split_frames[split]) == EXPECTED_SPLIT_COUNTS[split]
        for split in SPLITS
    )
    checks["valid_and_test_first_rows_have_previous_close"] = True
    for split in ("valid", "test"):
        first_rows = split_frames[split].groupby("symbol", observed=True, sort=False).head(1)
        checks["valid_and_test_first_rows_have_previous_close"] &= bool(
            first_rows["close_prev"].notna().all()
        )
    usable = targets.dropna(subset=["close_prev", "target_delta"])
    reconstructed = reconstruct_from_delta(usable["close_prev"], usable["target_delta"])
    checks["reconstruction_matches_close"] = bool(
        (reconstructed - usable["close"]).abs().max() <= FLOAT_TOLERANCE
    )
    return {
        "checks": checks,
        "all_checks_pass": all(checks.values()),
        "rows_in_master": int(len(targets)),
        "rows_with_usable_delta": int(len(usable)),
        "rows_dropped": int(targets["target_delta"].isna().sum()),
        "dropped_rows_by_symbol": {
            str(symbol): int(group["target_delta"].isna().sum())
            for symbol, group in targets.groupby("symbol", observed=True, sort=True)
        },
        "reconstruction_max_abs_error": round(
            float((reconstructed - usable["close"]).abs().max()), 12
        ),
    }


def build_target_spec(
    *,
    config: Task3Config,
    checksum_report: Mapping[str, Any],
    targets: pd.DataFrame,
    split_frames: Mapping[str, pd.DataFrame],
    validation: Mapping[str, Any],
) -> dict[str, Any]:
    """Build the reproducible contract and evidence summary for Phase 3."""
    dropped = targets[targets["target_delta"].isna()]
    return {
        "phase": PHASE_SLUG,
        "reporting_target": {
            "name": config.target.get("name"),
            "formula": "y_t = close_t",
            "unit": config.target.get("unit"),
            "price_basis": config.canonical_price_basis,
            "metric_scale": "raw close in THB",
        },
        "modeling_parameterizations": {
            "level": {
                "target": "close_t",
                "prediction_to_report": "model(features)",
            },
            "delta": {
                "target": "close_t - close_(t-1)",
                "prediction_to_report": "close_(t-1) + model(features)",
            },
            "selected": None,
            "selection_phase": "Phase 4 using validation only",
        },
        "source": {
            "master_path": checksum_report["path"],
            "master_sha256": checksum_report["actual_sha256"],
            "built_before_split": True,
            "rows_in_master": int(len(targets)),
        },
        "split_policy": {
            split: {
                "start_date": config.evaluation_splits[split]["start_date"].isoformat(),
                "end_date_exclusive": config.evaluation_splits[split][
                    "end_date_exclusive"
                ].isoformat(),
                "source_rows": int(len(split_frames[split])),
                "usable_rows": int(split_frames[split]["target_delta"].notna().sum()),
            }
            for split in SPLITS
        },
        "dropped_rows": {
            "count": int(len(dropped)),
            "reason": "First row of each symbol has no previous trading row in Master V1.",
            "by_symbol": {
                str(symbol): int(group["target_delta"].isna().sum())
                for symbol, group in dropped.groupby("symbol", observed=True, sort=True)
            },
            "all_in_split": "train",
        },
        "previous_row_policy": (
            "close_prev is the previous existing trading row within the same symbol;"
            " it may be more than one calendar day earlier."
        ),
        "leakage_guards": [
            "Read Master V1 once and build close_prev/delta before applying split boundaries.",
            "The first row of valid and test retains the previous close from the prior split.",
            "No target column is added to the released master dataset.",
            "The reporting target remains same-day raw close; parameterization is not"
            " selected here.",
        ],
        "validation": dict(validation),
    }


def run_target_definition(
    config: Task3Config,
    logger: logging.Logger,
    *,
    master_dir: Path | None = None,
    master_manifest: Path | None = None,
    master_checksums: Path | None = None,
) -> int:
    """Run Phase 3 and write immutable target specification and statistics artifacts."""
    started = datetime.now(UTC)
    output_dir = config.output_dir(TARGET_PHASE)
    output_dir.mkdir(parents=True, exist_ok=False)
    resolved_master_dir = master_dir or default_master_dir(config.paths.split_dir)
    master_path = resolved_master_dir / FINAL_MASTER_FILENAME
    logger.info(
        "workload=%s master=%s output=%s",
        TARGET_PHASE,
        master_path,
        output_dir,
    )
    master, checksum_report = load_master(
        master_path,
        manifest_path=master_manifest,
        checksums_path=master_checksums,
        expected_symbols=config.symbols,
    )
    targets = add_targets(master)
    split_frames = apply_split_boundaries(targets, config.evaluation_splits)
    validation = validate_targets(targets, split_frames, expected_symbols=config.symbols)
    if not validation["all_checks_pass"]:
        failed = [name for name, passed in validation["checks"].items() if not passed]
        raise TargetDefinitionError(f"Target validation failed: {failed}")
    spec = build_target_spec(
        config=config,
        checksum_report=checksum_report,
        targets=targets,
        split_frames=split_frames,
        validation=validation,
    )
    stats = target_stats(split_frames)
    spec_path = output_dir / TARGET_SPEC_FILENAME
    stats_path = output_dir / TARGET_STATS_FILENAME
    write_new(spec_path, json_bytes(spec))
    write_new(stats_path, json_bytes(stats))
    outputs = {
        TARGET_SPEC_FILENAME: file_sha256(spec_path),
        TARGET_STATS_FILENAME: file_sha256(stats_path),
    }
    manifest = build_run_manifest(
        run_id=config.run_id,
        phase=PHASE_SLUG,
        code_version=config.code_version,
        config_sha256=config.config_sha256,
        inputs={
            str(config.paths.config_path): config.config_sha256,
            str(config.paths.symbols_path): config.symbols_sha256,
            str(master_path): checksum_report["actual_sha256"],
            str(master_manifest or resolved_master_dir / MASTER_MANIFEST_FILENAME): file_sha256(
                master_manifest or resolved_master_dir / MASTER_MANIFEST_FILENAME
            ),
            str(master_checksums or resolved_master_dir / MASTER_CHECKSUMS_FILENAME): file_sha256(
                master_checksums or resolved_master_dir / MASTER_CHECKSUMS_FILENAME
            ),
        },
        outputs=outputs,
        seed=config.seed,
        status="PASS",
        extra={
            "rows_in": int(len(master)),
            "rows_out_usable": int(validation["rows_with_usable_delta"]),
            "rows_dropped": int(validation["rows_dropped"]),
            "split_source_rows": {split: int(len(split_frames[split])) for split in SPLITS},
            "split_usable_rows": {
                split: int(split_frames[split]["target_delta"].notna().sum())
                for split in SPLITS
            },
            "checks": dict(validation["checks"]),
            "reconstruction_max_abs_error": validation["reconstruction_max_abs_error"],
        },
    )
    manifest_path = write_run_manifest(output_dir, manifest)
    elapsed = (datetime.now(UTC) - started).total_seconds()
    logger.info(
        "workload=%s status=PASS rows_in=%s rows_out_usable=%s rows_dropped=%s "
        "manifest=%s elapsed_seconds=%.3f",
        TARGET_PHASE,
        len(master),
        validation["rows_with_usable_delta"],
        validation["rows_dropped"],
        manifest_path,
        elapsed,
    )
    print(output_dir / TARGET_SPEC_FILENAME)
    return 0


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    """Parse shared Task 3 arguments plus Final Master V1 path overrides."""
    parser = build_arg_parser(__doc__ or "Task 3 target definition")
    parser.add_argument(
        "--master-dir",
        type=Path,
        default=None,
        help="Final Master V1 directory; defaults beside --split-dir",
    )
    parser.add_argument("--master-manifest", type=Path, default=None)
    parser.add_argument("--master-checksums", type=Path, default=None)
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    """Run the Phase 3 target definition workload."""
    args = parse_args(argv)
    config = config_from_args(args)
    logger = configure_logging(run_id=config.run_id, level=config.log_level)
    return run_target_definition(
        config,
        logger,
        master_dir=args.master_dir,
        master_manifest=args.master_manifest,
        master_checksums=args.master_checksums,
    )


if __name__ == "__main__":
    raise SystemExit(main())
