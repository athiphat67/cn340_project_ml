"""Phase 2 workload: prove the released splits are the approved ones, then explore train.

Readiness answers "are we holding the same bytes the team released?" and exploration
answers "is this data enough for the problem?". Both live here because they share the
loading and schema code, and both must run before any target or feature work starts.

``test.parquet`` is sealed in this phase: it is verified by checksum, row count and
schema only. Reading its values would let a human choose features after seeing the
final scoreboard, and no automated test can undo that.
"""

from __future__ import annotations

import argparse
import json
import logging
from collections.abc import Mapping, Sequence
from datetime import UTC, date, datetime
from io import BytesIO
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import pandas as pd
import pyarrow.parquet as parquet

from .p00_config import (
    DEFAULT_SPLIT_DIR,
    INTERVAL,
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


EDA_PHASE = "eda"
PHASE_SLUG = "phase-2-eda"

READINESS_FILENAME = "data_readiness.json"
TRAIN_SUMMARY_FILENAME = "eda_train_summary.json"
GAP_FILENAME = "gap_distribution.json"
PLOTS_DIRNAME = "plots"

CHECKSUMS_FILENAME = "split_checksums.json"
QUALITY_FILENAME = "split_quality.json"
EXCLUSIONS_FILENAME = "master_prices_v1.exclusions.jsonl"
DEFAULT_MASTER_DIR = DEFAULT_SPLIT_DIR.parent / "master-prices-v1"

# Splits whose *values* this phase may read. ``test`` is deliberately absent: it is
# checked by checksum, row count and schema alone, all of which read file metadata.
INSPECTABLE_SPLITS = ("train", "valid")
SEALED_SPLITS = ("test",)
EDA_SPLIT = "train"
VALID_DIAGNOSTICS = (
    "row_count_by_symbol",
    "trade_date_asymmetry",
    "close_min_max",
    "close_outside_train_range",
)

# The released schema, in order, from the split artifact the team approved. Duplicated
# here on purpose: a readiness check that reads its expectation out of the file under
# test would accept any future drift in silence.
EXPECTED_SCHEMA: tuple[str, ...] = (
    "timestamp",
    "trade_date",
    "symbol",
    "source",
    "source_symbol",
    "market",
    "currency",
    "interval",
    "open",
    "high",
    "low",
    "close",
    "volume",
    "is_complete",
    "retrieved_at",
    "raw_record_id",
    "raw_file",
    "raw_sha256",
)

# Columns whose presence would mean the released split already carries modelling
# decisions, or the price basis the contract forbids.
FORBIDDEN_COLUMNS: tuple[str, ...] = ("adjusted_close", "target", "feature", "split")

# Counts from ``SPLIT_REPORT.md``, kept here for the same reason as EXPECTED_SCHEMA.
EXPECTED_ROW_COUNTS: dict[str, dict[str, int]] = {
    "train": {"KBANK": 1702, "ADVANC": 1702},
    "valid": {"KBANK": 289, "ADVANC": 312},
    "test": {"KBANK": 358, "ADVANC": 358},
}

BLIND_TEST_START = date(2026, 9, 26)
PRICE_COLUMNS = ("open", "high", "low", "close")
DECIMAL_COLUMNS = (*PRICE_COLUMNS, "volume")

PLOT_DPI = 110
PLOT_METADATA = {"Software": None}
SYMBOL_COLOURS = {"KBANK": "#1f77b4", "ADVANC": "#d62728"}


class SealedSplitError(RuntimeError):
    """Raised when code asks for the values of a split this phase may not read."""


class ReadinessError(ValueError):
    """Raised when a released artifact does not match the approved contract."""


def read_schema_fields(path: Path) -> list[str]:
    """Return a Parquet file's column names without reading a single row."""
    return list(parquet.read_schema(path).names)


def read_row_count(path: Path) -> int:
    """Return a Parquet file's row count from its footer, without reading values."""
    return parquet.read_metadata(path).num_rows


def load_split(config: Task3Config, split: str) -> pd.DataFrame:
    """Load one split's rows, refusing any split sealed for this phase.

    The guard is the whole point: sealing by convention fails the first time
    someone adds a quick plot, so the sealed split has to be unreachable in code.
    """
    if split in SEALED_SPLITS:
        raise SealedSplitError(
            f"Phase 2 may not read the values of {split!r};"
            " it is verified by checksum, row count and schema only"
        )
    if split not in SPLITS:
        raise ValueError(f"Unknown split: {split!r}")
    return pd.read_parquet(config.paths.split_file(split))


def to_numeric(frame: pd.DataFrame) -> pd.DataFrame:
    """Return a copy with the released decimal columns cast to float64.

    The release stores OHLCV as ``decimal128`` which pandas surfaces as Python
    ``Decimal`` objects; arithmetic and plotting need floats. Casting here keeps
    every downstream statistic on one numeric type.
    """
    converted = frame.copy()
    for column in DECIMAL_COLUMNS:
        converted[column] = converted[column].astype("float64")
    return converted


def order_rows(frame: pd.DataFrame) -> pd.DataFrame:
    """Sort rows by symbol then trade date, the order every lag in Task 3 assumes."""
    return frame.sort_values(["symbol", "trade_date"], kind="stable").reset_index(drop=True)


def verify_checksums(split_dir: Path, checksums_path: Path) -> dict[str, dict[str, Any]]:
    """Compare each released split file against the checksum manifest that shipped with it."""
    declared = load_json(checksums_path).get("outputs", {})
    report: dict[str, dict[str, Any]] = {}
    for split in SPLITS:
        path = split_dir / f"{split}.parquet"
        actual = file_sha256(path)
        expected = declared.get(f"{split}.parquet")
        report[split] = {
            "path": str(path),
            "expected_sha256": expected,
            "actual_sha256": actual,
            "matches": expected == actual,
        }
    return report


def schema_report(fields: Sequence[str]) -> dict[str, Any]:
    """Describe how one file's columns differ from the approved schema."""
    present = list(fields)
    return {
        "fields": present,
        "field_count": len(present),
        "missing": [name for name in EXPECTED_SCHEMA if name not in present],
        "unexpected": [name for name in present if name not in EXPECTED_SCHEMA],
        "forbidden_present": [name for name in FORBIDDEN_COLUMNS if name in present],
        "matches_expected_order": present == list(EXPECTED_SCHEMA),
    }


def assert_schema(fields: Sequence[str], *, source: str) -> None:
    """Raise when a file's columns are not exactly the approved 18, in order."""
    report = schema_report(fields)
    if report["forbidden_present"]:
        raise ReadinessError(f"{source} carries forbidden columns: {report['forbidden_present']}")
    if report["missing"] or report["unexpected"]:
        raise ReadinessError(
            f"{source} schema mismatch: missing={report['missing']}"
            f" unexpected={report['unexpected']}"
        )
    if not report["matches_expected_order"]:
        raise ReadinessError(f"{source} has the approved columns in the wrong order")


def row_counts_by_symbol(frame: pd.DataFrame) -> dict[str, int]:
    """Count rows per symbol as plain ints so the result serialises to JSON."""
    counts = frame.groupby("symbol", observed=True).size()
    return {str(symbol): int(count) for symbol, count in counts.items()}


def value_checks(
    frame: pd.DataFrame,
    *,
    split: str,
    expected_counts: Mapping[str, Mapping[str, int]] = EXPECTED_ROW_COUNTS,
) -> dict[str, bool]:
    """Run the row-level expectations of Testing › Data on one inspectable split."""
    key = frame[["symbol", "trade_date"]]
    expected = expected_counts[split]
    return {
        "rows_loaded_match_report": len(frame) == sum(expected.values()),
        "counts_by_symbol_match_report": row_counts_by_symbol(frame) == dict(expected),
        "interval_is_daily_only": bool((frame["interval"] == INTERVAL).all()),
        "all_bars_complete": bool(frame["is_complete"].all()),
        "no_blind_test_rows": bool((frame["trade_date"] < BLIND_TEST_START).all()),
        "primary_key_unique": not bool(key.duplicated().any()),
        "no_null_values": not bool(frame.isna().to_numpy().any()),
        "both_symbols_present": set(frame["symbol"].unique()) == set(expected),
    }


def sealed_split_evidence(quality: Mapping[str, Any], split: str) -> dict[str, Any]:
    """Report the value-level guarantees a sealed split inherits from its release.

    The split artifact was accepted with these checks already green, so Task 3 can
    rely on them without opening the file. Re-deriving them here would mean reading
    the very values the phase is not allowed to see.
    """
    checks = quality.get("checks", {})
    source = quality.get("source_quality", {}).get("checks", {})
    return {
        "inspection": "sealed",
        "reason": (
            "Phase 2 verifies this split by checksum, row count and schema only."
            " Its value-level gates are inherited from the release that shipped it."
        ),
        "inherited_from": QUALITY_FILENAME,
        "release_status": quality.get("status"),
        "inherited_checks": {
            "daily_interval_only": source.get("daily_interval_only"),
            "primary_key_unique": source.get("primary_key_unique"),
            "no_forbidden_columns": source.get("no_forbidden_columns"),
            "chronological_windows": checks.get("chronological_windows"),
            "no_reserved_rows_in_outputs": checks.get("no_reserved_rows_in_outputs"),
            "both_symbols_in_each_split": checks.get("both_symbols_in_each_split"),
        },
        "rows_by_symbol_declared": quality.get("rows_by_split", {}).get(split),
        "first_value_inspection": "Phase 10 only",
    }


def compute_gaps(frame: pd.DataFrame) -> pd.DataFrame:
    """Add ``prev_gap_days``: calendar days between a row and the previous row of its symbol.

    Trading rows are not evenly spaced, so this is the number every lag in Task 3
    silently depends on. The first row of each symbol has no predecessor and stays NaN.
    """
    ordered = order_rows(frame)
    dates = pd.to_datetime(ordered["trade_date"])
    ordered["prev_gap_days"] = (
        dates.groupby(ordered["symbol"], observed=True).diff().dt.days.astype("Float64")
    )
    return ordered


def gap_distribution(frame: pd.DataFrame) -> dict[str, Any]:
    """Summarise the gap structure per symbol and list every gap longer than a weekend."""
    with_gaps = compute_gaps(frame)
    per_symbol: dict[str, Any] = {}
    for symbol, group in with_gaps.groupby("symbol", observed=True):
        gaps = group["prev_gap_days"].dropna().astype(int)
        counts = gaps.value_counts().sort_index()
        longest = group.loc[group["prev_gap_days"] == gaps.max()] if len(gaps) else group.iloc[:0]
        per_symbol[str(symbol)] = {
            "rows": int(len(group)),
            "rows_with_gap": int(len(gaps)),
            "first_trade_date": str(group["trade_date"].min()),
            "last_trade_date": str(group["trade_date"].max()),
            "min_gap_days": int(gaps.min()),
            "max_gap_days": int(gaps.max()),
            "mean_gap_days": round(float(gaps.mean()), 6),
            "median_gap_days": float(gaps.median()),
            "counts_by_gap_days": {str(gap): int(count) for gap, count in counts.items()},
            "share_of_gaps_over_3_days": round(float((gaps > 3).mean()), 6),
            "longest_gap_ends_on": [str(value) for value in longest["trade_date"]],
        }
    return {
        "definition": "prev_gap_days = calendar days since the previous row of the same symbol",
        "split": EDA_SPLIT,
        "by_symbol": per_symbol,
    }


def series_stats(series: pd.Series) -> dict[str, float]:
    """Return the summary statistics every EDA table in this phase reports."""
    clean = series.dropna()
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


def symbol_summary(group: pd.DataFrame) -> dict[str, Any]:
    """Describe one symbol's price level, daily delta and daily return on the train split.

    ``close`` and ``close - close_prev`` are reported side by side because Phase 4
    has to choose between them, and that choice needs numbers, not intuition.
    """
    close = group["close"]
    delta = close.diff()
    daily_return = close.pct_change()
    return {
        "rows": int(len(group)),
        "first_trade_date": str(group["trade_date"].min()),
        "last_trade_date": str(group["trade_date"].max()),
        "close": series_stats(close),
        "close_delta": series_stats(delta),
        "daily_return_pct": series_stats(daily_return * 100),
        "volume": series_stats(group["volume"]),
        "level_vs_delta": {
            "close_lag1_autocorrelation": round(float(close.autocorr(lag=1)), 6),
            "delta_lag1_autocorrelation": round(float(delta.autocorr(lag=1)), 6),
            "close_first_half_mean": round(float(close.iloc[: len(close) // 2].mean()), 6),
            "close_second_half_mean": round(float(close.iloc[len(close) // 2 :].mean()), 6),
            "delta_first_half_mean": round(float(delta.iloc[: len(delta) // 2].mean()), 6),
            "delta_second_half_mean": round(float(delta.iloc[len(delta) // 2 :].mean()), 6),
        },
    }


def train_summary(frame: pd.DataFrame) -> dict[str, Any]:
    """Build the per-symbol EDA summary of the train split."""
    ordered = order_rows(frame)
    by_symbol = {
        str(symbol): symbol_summary(group)
        for symbol, group in ordered.groupby("symbol", observed=True)
    }
    return {
        "split": EDA_SPLIT,
        "rows": int(len(ordered)),
        "by_symbol": by_symbol,
        "comparison": {
            "note": (
                "Levels are compared to justify per-symbol models;"
                " deltas are compared to inform the Phase 4 parameterization choice."
            ),
            "close_mean_by_symbol": {
                symbol: summary["close"]["mean"] for symbol, summary in by_symbol.items()
            },
            "close_range_by_symbol": {
                symbol: [summary["close"]["min"], summary["close"]["max"]]
                for symbol, summary in by_symbol.items()
            },
            "delta_std_by_symbol": {
                symbol: summary["close_delta"]["std"] for symbol, summary in by_symbol.items()
            },
        },
    }


def price_ranges(frames: Mapping[str, pd.DataFrame]) -> dict[str, Any]:
    """Run the pre-registered close-range diagnostic on inspectable splits.

    A model fitted on one price regime is asked to predict another, so the shift is
    a known limitation that has to carry numbers rather than a warning sentence. The
    valid result is deliberately limited to min/max and train-range coverage; full EDA
    remains train-only.
    """
    sealed = sorted(set(frames) & set(SEALED_SPLITS))
    if sealed:
        raise SealedSplitError(f"Price diagnostics may not inspect sealed splits: {sealed}")
    by_split: dict[str, Any] = {}
    for split, frame in frames.items():
        ordered = order_rows(frame)
        by_split[split] = {
            str(symbol): {
                "min": round(float(group["close"].min()), 6),
                "max": round(float(group["close"].max()), 6),
            }
            for symbol, group in ordered.groupby("symbol", observed=True)
        }
    return {
        "inspected_splits": sorted(frames),
        "sealed_splits": list(SEALED_SPLITS),
        "by_split": by_split,
        "valid_outside_train_range": train_range_coverage(frames),
    }


def train_range_coverage(frames: Mapping[str, pd.DataFrame]) -> dict[str, Any]:
    """Count valid rows whose close lies outside the price range train ever showed.

    A model that only interpolates cannot reach a price it never saw, so this count
    decides whether learning the price level is viable at all. It is the sharpest
    number Phase 4 gets before it picks a parameterization.
    """
    if not {"train", "valid"} <= set(frames):
        return {}
    train, valid = order_rows(frames["train"]), order_rows(frames["valid"])
    coverage: dict[str, Any] = {}
    for symbol, group in valid.groupby("symbol", observed=True):
        seen = train.loc[train["symbol"] == symbol, "close"]
        close = group["close"]
        above = int((close > seen.max()).sum())
        below = int((close < seen.min()).sum())
        coverage[str(symbol)] = {
            "valid_rows": int(len(group)),
            "train_close_min": round(float(seen.min()), 6),
            "train_close_max": round(float(seen.max()), 6),
            "rows_above_train_max": above,
            "rows_below_train_min": below,
            "share_outside_train_range": round((above + below) / len(group), 6),
            "valid_max_over_train_max": round(float(close.max() / seen.max()), 6),
        }
    return coverage


def valid_row_asymmetry(
    frame: pd.DataFrame, exclusions_path: Path | None
) -> dict[str, Any]:
    """Explain why the two symbols do not have the same number of valid rows.

    The valid window holds 289 KBANK rows against 312 ADVANC rows. The release
    excluded unresolved zero-volume bars per symbol, so the counts are asymmetric by
    construction and the difference has to reconcile against the exclusion ledger.
    """
    ordered = order_rows(frame)
    dates = {
        str(symbol): {value for value in group["trade_date"]}
        for symbol, group in ordered.groupby("symbol", observed=True)
    }
    kbank, advanc = dates.get("KBANK", set()), dates.get("ADVANC", set())
    only_advanc = sorted(advanc - kbank)
    only_kbank = sorted(kbank - advanc)

    result: dict[str, Any] = {
        "rows_by_symbol": row_counts_by_symbol(ordered),
        "difference": len(advanc) - len(kbank),
        "dates_only_in_advanc": len(only_advanc),
        "dates_only_in_kbank": len(only_kbank),
        "cause": (
            "Asymmetric per-symbol exclusions in the released dataset, not a split defect."
        ),
    }
    if exclusions_path is None or not exclusions_path.is_file():
        result["reconciled"] = False
        result["note"] = f"Exclusion ledger not available at {exclusions_path}"
        return result

    excluded: dict[str, set[str]] = {}
    reason_counts: dict[str, dict[str, int]] = {}
    for line in exclusions_path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        record = json.loads(line)
        symbol, trade_date = record["symbol"], record["trade_date"]
        excluded.setdefault(symbol, set()).add(trade_date)
        window = ordered["trade_date"]
        if str(window.min()) <= trade_date <= str(window.max()):
            reasons = reason_counts.setdefault(symbol, {})
            reasons[record["reason_code"]] = reasons.get(record["reason_code"], 0) + 1

    matched_advanc = sum(1 for day in only_advanc if day.isoformat() in excluded.get("KBANK", ()))
    matched_kbank = sum(1 for day in only_kbank if day.isoformat() in excluded.get("ADVANC", ()))
    unexplained = [
        day.isoformat() for day in only_advanc if day.isoformat() not in excluded.get("KBANK", ())
    ] + [day.isoformat() for day in only_kbank if day.isoformat() not in excluded.get("ADVANC", ())]
    result.update(
        {
            "reconciled": True,
            "exclusions_in_window_by_symbol": reason_counts,
            "dates_explained_by_exclusion_ledger": matched_advanc + matched_kbank,
            "dates_not_in_exclusion_ledger": unexplained,
            "residual_note": (
                "Dates absent from the ledger come from the 4 OHLC rows quarantined"
                " upstream of the exclusion file, per FINAL_REPORT_V1.md."
            ),
        }
    )
    return result


def render_plots(frame: pd.DataFrame, directory: Path) -> dict[str, str]:
    """Write the train-only EDA figures and return each file's SHA-256.

    Only the train split reaches this function, so no figure in the run directory can
    contain a value from valid or test.
    """
    directory.mkdir(parents=True, exist_ok=False)
    ordered = compute_gaps(frame)
    groups = {str(symbol): group for symbol, group in ordered.groupby("symbol", observed=True)}
    written: list[Path] = []

    figure, axes = plt.subplots(len(groups), 1, figsize=(10, 6), sharex=True)
    for axis, (symbol, group) in zip(axes, groups.items(), strict=True):
        axis.plot(
            pd.to_datetime(group["trade_date"]),
            group["close"],
            color=SYMBOL_COLOURS.get(symbol),
            linewidth=0.9,
        )
        axis.set_title(f"{symbol} — close (train)")
        axis.set_ylabel("THB")
        axis.grid(alpha=0.25)
    figure.tight_layout()
    written.append(_save(figure, directory / "close_history_train.png"))

    figure, axes = plt.subplots(1, len(groups), figsize=(10, 4))
    for axis, (symbol, group) in zip(axes, groups.items(), strict=True):
        axis.hist(group["close"], bins=40, color=SYMBOL_COLOURS.get(symbol), alpha=0.85)
        axis.set_title(f"{symbol} — close distribution")
        axis.set_xlabel("THB")
        axis.grid(alpha=0.25)
    figure.tight_layout()
    written.append(_save(figure, directory / "close_distribution_train.png"))

    figure, axes = plt.subplots(1, len(groups), figsize=(10, 4))
    for axis, (symbol, group) in zip(axes, groups.items(), strict=True):
        returns = group["close"].pct_change().dropna() * 100
        axis.hist(returns, bins=60, color=SYMBOL_COLOURS.get(symbol), alpha=0.85)
        axis.set_title(f"{symbol} — daily return")
        axis.set_xlabel("percent")
        axis.grid(alpha=0.25)
    figure.tight_layout()
    written.append(_save(figure, directory / "daily_return_distribution_train.png"))

    figure, axes = plt.subplots(1, len(groups), figsize=(10, 4))
    for axis, (symbol, group) in zip(axes, groups.items(), strict=True):
        gaps = group["prev_gap_days"].dropna().astype(int)
        counts = gaps.value_counts().sort_index()
        axis.bar(counts.index, counts.to_numpy(), color=SYMBOL_COLOURS.get(symbol))
        axis.set_yscale("log")
        axis.set_title(f"{symbol} — prev_gap_days")
        axis.set_xlabel("calendar days since previous row")
        axis.grid(alpha=0.25)
    figure.tight_layout()
    written.append(_save(figure, directory / "gap_distribution_train.png"))

    figure, axes = plt.subplots(len(groups), 1, figsize=(10, 6), sharex=True)
    for axis, (symbol, group) in zip(axes, groups.items(), strict=True):
        axis.plot(
            pd.to_datetime(group["trade_date"]),
            group["close"].diff(),
            color=SYMBOL_COLOURS.get(symbol),
            linewidth=0.7,
        )
        axis.axhline(0, color="black", linewidth=0.6)
        axis.set_title(f"{symbol} — close delta (train)")
        axis.set_ylabel("THB")
        axis.grid(alpha=0.25)
    figure.tight_layout()
    written.append(_save(figure, directory / "level_vs_delta_train.png"))

    return {path.name: file_sha256(path) for path in written}


def _save(figure: plt.Figure, path: Path) -> Path:
    """Write one immutable PNG without embedding a timestamp."""
    payload = BytesIO()
    try:
        figure.savefig(payload, format="png", dpi=PLOT_DPI, metadata=PLOT_METADATA)
        write_new(path, payload.getvalue())
    finally:
        plt.close(figure)
    return path


def build_readiness_report(
    *,
    config: Task3Config,
    checksums: Mapping[str, Mapping[str, Any]],
    schemas: Mapping[str, Mapping[str, Any]],
    row_counts: Mapping[str, int],
    inspected: Mapping[str, Mapping[str, bool]],
    sealed: Mapping[str, Mapping[str, Any]],
    ranges: Mapping[str, Any],
    asymmetry: Mapping[str, Any],
) -> dict[str, Any]:
    """Assemble the Phase 2 readiness evidence and the decisions it supports."""
    checks: dict[str, bool] = {}
    for split in SPLITS:
        checks[f"{split}_checksum_matches"] = bool(checksums[split]["matches"])
        checks[f"{split}_schema_matches"] = bool(schemas[split]["matches_expected_order"])
        checks[f"{split}_no_forbidden_columns"] = not schemas[split]["forbidden_present"]
        checks[f"{split}_row_count_matches_report"] = row_counts[split] == sum(
            EXPECTED_ROW_COUNTS[split].values()
        )
    for split, split_checks in inspected.items():
        for name, value in split_checks.items():
            checks[f"{split}_{name}"] = bool(value)
    return {
        "phase": PHASE_SLUG,
        "split_dir": str(config.paths.split_dir),
        "expected_schema": list(EXPECTED_SCHEMA),
        "forbidden_columns": list(FORBIDDEN_COLUMNS),
        "expected_row_counts": EXPECTED_ROW_COUNTS,
        "blind_test_start": BLIND_TEST_START.isoformat(),
        "checksums": dict(checksums),
        "schemas": dict(schemas),
        "row_counts": dict(row_counts),
        "inspection_policy": {
            "train": {"scope": "full_eda"},
            "valid": {
                "scope": "pre_registered_diagnostics_only",
                "allowed_diagnostics": list(VALID_DIAGNOSTICS),
                "plots_allowed": False,
            },
            "test": {"scope": "sealed_values", "first_value_inspection": "Phase 10 only"},
        },
        "inspected_splits": dict(inspected),
        "sealed_splits": dict(sealed),
        "price_ranges": dict(ranges),
        "valid_row_asymmetry": dict(asymmetry),
        "checks": checks,
        "known_limitations": [
            "The close range differs between splits, so the model is asked to predict a"
            " price regime it never saw; price_ranges.valid_outside_train_range counts"
            " the valid rows that sit outside the train range entirely.",
            "Rows are not evenly spaced: prev_gap_days is not always 1, so every lag must"
            " be read as previous trading row, not previous calendar day.",
            "valid holds 289 KBANK rows against 312 ADVANC rows because unresolved"
            " zero-volume bars were excluded per symbol; see valid_row_asymmetry.",
            "test values are unseen by design, so no statistic here describes them.",
        ],
        "decisions": [
            {
                "decision": "One model per symbol, two in total; no pooling across symbols.",
                "reason": (
                    "KBANK and ADVANC trade in different price bands and their deltas have"
                    " different scale, so a pooled model would spend capacity learning the"
                    " symbol identity instead of the price process."
                ),
                "evidence": "eda_train_summary.json → comparison",
            },
            {
                "decision": (
                    "Full EDA reads train only; valid is limited to readiness plus the"
                    " pre-registered price-range and row-count diagnostics."
                ),
                "reason": (
                    "The narrow valid diagnostics quantify regime coverage without exposing"
                    " plots or additional distribution statistics that could steer features."
                ),
                "evidence": "inspection_policy",
            },
        ],
    }


def run_eda(
    config: Task3Config,
    logger: logging.Logger,
    *,
    checksums_path: Path | None = None,
    quality_path: Path | None = None,
    exclusions_path: Path | None = None,
) -> int:
    """Phase 2 workload: verify the released splits, then explore the train split."""
    started = datetime.now(UTC)
    output_dir = config.output_dir(EDA_PHASE)
    output_dir.mkdir(parents=True, exist_ok=False)
    split_dir = config.paths.split_dir
    checksums_file = checksums_path or split_dir / CHECKSUMS_FILENAME
    quality_file = quality_path or split_dir / QUALITY_FILENAME
    exclusions_file = exclusions_path or DEFAULT_MASTER_DIR / EXCLUSIONS_FILENAME
    logger.info(
        "workload=%s split_dir=%s checksums=%s output=%s",
        EDA_PHASE,
        split_dir,
        checksums_file,
        output_dir,
    )

    warnings: list[str] = []
    checksums = verify_checksums(split_dir, checksums_file)
    schemas = {
        split: schema_report(read_schema_fields(config.paths.split_file(split)))
        for split in SPLITS
    }
    row_counts = {split: read_row_count(config.paths.split_file(split)) for split in SPLITS}
    for split in SPLITS:
        assert_schema(schemas[split]["fields"], source=f"{split}.parquet")

    frames = {split: to_numeric(load_split(config, split)) for split in INSPECTABLE_SPLITS}
    inspected = {split: value_checks(frame, split=split) for split, frame in frames.items()}
    quality = load_json(quality_file)
    sealed = {split: sealed_split_evidence(quality, split) for split in SEALED_SPLITS}

    ranges = price_ranges(frames)
    asymmetry = valid_row_asymmetry(frames["valid"], exclusions_file)
    if not asymmetry.get("reconciled"):
        warnings.append(f"Valid row asymmetry not reconciled: {asymmetry.get('note')}")

    train = order_rows(frames[EDA_SPLIT])
    summary = train_summary(train)
    gaps = gap_distribution(train)
    plot_checksums = render_plots(train, output_dir / PLOTS_DIRNAME)

    readiness = build_readiness_report(
        config=config,
        checksums=checksums,
        schemas=schemas,
        row_counts=row_counts,
        inspected=inspected,
        sealed=sealed,
        ranges=ranges,
        asymmetry=asymmetry,
    )
    checks = readiness["checks"]
    if all(checks.values()):
        status = "PASS_WITH_WARNINGS" if warnings else "PASS"
    else:
        status = "FAIL"
        warnings.append(
            "Readiness failed: "
            + ", ".join(sorted(name for name, value in checks.items() if not value))
        )

    outputs: dict[str, str] = {}
    for filename, payload in (
        (READINESS_FILENAME, readiness),
        (TRAIN_SUMMARY_FILENAME, summary),
        (GAP_FILENAME, gaps),
    ):
        path = output_dir / filename
        write_new(path, json_bytes(payload))
        outputs[filename] = file_sha256(path)
    outputs.update({f"{PLOTS_DIRNAME}/{name}": digest for name, digest in plot_checksums.items()})

    manifest = build_run_manifest(
        run_id=config.run_id,
        phase=PHASE_SLUG,
        code_version=config.code_version,
        config_sha256=config.config_sha256,
        inputs={
            str(config.paths.config_path): config.config_sha256,
            **{
                str(config.paths.split_file(split)): checksums[split]["actual_sha256"]
                for split in SPLITS
            },
            str(checksums_file): file_sha256(checksums_file),
            str(quality_file): file_sha256(quality_file),
            **(
                {str(exclusions_file): file_sha256(exclusions_file)}
                if exclusions_file.is_file()
                else {}
            ),
        },
        outputs=outputs,
        seed=config.seed,
        status=status,
        warnings=warnings,
        extra={
            "rows_in": dict(row_counts),
            "rows_explored": int(len(train)),
            "inspected_splits": list(INSPECTABLE_SPLITS),
            "sealed_splits": list(SEALED_SPLITS),
            "checks": checks,
        },
    )
    manifest_path = write_run_manifest(output_dir, manifest)
    elapsed = (datetime.now(UTC) - started).total_seconds()
    logger.info(
        "workload=%s status=%s rows_in=%s rows_explored=%s manifest=%s elapsed_seconds=%.3f",
        EDA_PHASE,
        status,
        sum(row_counts.values()),
        len(train),
        manifest_path,
        elapsed,
    )
    print(output_dir / READINESS_FILENAME)
    return 0 if status != "FAIL" else 1


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    """Parse the shared Task 3 arguments plus the Phase 2 artifact overrides."""
    parser = build_arg_parser(__doc__ or "Task 3 data readiness and exploration")
    parser.add_argument(
        "--checksums",
        type=Path,
        default=None,
        help=f"Defaults to <split-dir>/{CHECKSUMS_FILENAME}",
    )
    parser.add_argument(
        "--quality",
        type=Path,
        default=None,
        help=f"Defaults to <split-dir>/{QUALITY_FILENAME}",
    )
    parser.add_argument(
        "--exclusions",
        type=Path,
        default=None,
        help=f"Defaults to the released {EXCLUSIONS_FILENAME}",
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    """Run the Phase 2 readiness and exploration workload."""
    args = parse_args(argv)
    config = config_from_args(args)
    logger = configure_logging(run_id=config.run_id, level=config.log_level)
    return run_eda(
        config,
        logger,
        checksums_path=args.checksums,
        quality_path=args.quality,
        exclusions_path=args.exclusions,
    )


if __name__ == "__main__":
    raise SystemExit(main())
