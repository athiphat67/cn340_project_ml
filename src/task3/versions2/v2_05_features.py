"""D0-D4 for Task 3 V2: hypothesis registry, causal feature bundles, nulls and parity.

Order is enforced by the phase functions and is not an accident: a mechanism card and
a registry entry are written and hashed before any feature is built, so a feature can
never acquire its justification after its correlation is known.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import date, time
from pathlib import Path
from typing import Any, Callable

import numpy as np
import pandas as pd
import pyarrow.parquet as parquet

from .v2_00_config import repository_paths
from .v2_01_contract import _header
from .v2_02_split import (
    _anchored_folds,
    _dataset_checksums,
    _prepare_run,
    assert_pretest_value_window,
)
from .v2_03_eda import TRAIN_END, _read_train_bars, _read_train_labels
from .v2_04_baselines import _daily_previous_close_map
from .v2_utils import atomic_write_json, created_at_utc, sha256_file


CUTOFF = time(15, 45)
ANCHOR_BAR_END = time(15, 30)
SAMPLE_START = date(2025, 6, 5)          # first sample date after the 20-day warm-up
SCREEN_LEDGER_CAP = 40                   # section 12.9

# SET spread table. The two bands the data actually exercises are confirmed against
# observed prices (see tick_grid_report); the rest is a documented assumption whose
# tripwire is the same off-grid assertion, not a claim of verification.
TICK_TABLE_VERSION = "set-spread-table-unverified-2026-08"
SET_TICK_TABLE: tuple[tuple[float | None, float], ...] = (
    (2.0, 0.01), (5.0, 0.02), (10.0, 0.05), (25.0, 0.10),
    (100.0, 0.25), (200.0, 0.50), (400.0, 1.00), (None, 2.00),
)

F0 = ["last_eligible_close", "prev_official_close", "anchor_minus_prev_close"]
F1 = ["first_eligible_open", "open_to_anchor_ret", "morning_ret",
      "afternoon_to_anchor_ret", "last_bar_ret", "last3_bar_ret"]
F2 = ["pre_cutoff_high", "pre_cutoff_low", "pre_cutoff_range_pct",
      "pre_cutoff_realized_vol", "anchor_pos_in_range"]
F3 = ["roll_gap_median_20", "roll_gap_std_20", "roll_gap_pos_rate_20"]
F4 = ["last_bar_move_ticks", "last_bar_move_ticks_capped",
      "n_flat_bars_pre_cutoff", "range_ticks"]

BUNDLES: dict[str, list[str]] = {
    "BUNDLE_F0": F0,
    "BUNDLE_F1": F0 + F1,
    "BUNDLE_F2": F0 + F1 + F2,
    "BUNDLE_F3": F0 + F1 + F2 + F3,
    "BUNDLE_F4": F0 + F1 + F2 + F3 + F4,
    "BUNDLE_FOCUS": F0 + F4,
}
PREDICTIVE_FEATURES = sorted(set(F0 + F1 + F2 + F3 + F4))


class RegistryError(RuntimeError):
    """Raised when a hypothesis or feature fails its pre-build contract."""


# --------------------------------------------------------------------------- tick


def tick_size(price: float) -> float:
    """SET tick for a price. Computed from the anchor only, never from the close."""
    if not np.isfinite(price) or price <= 0:
        raise ValueError(f"tick_size requires a positive finite price, got {price!r}")
    for upper, tick in SET_TICK_TABLE:
        if upper is None or price < upper:
            return tick
    raise AssertionError("unreachable: tick table has no open top band")


def tick_grid_report(prices: pd.Series) -> dict[str, Any]:
    """Tripwire for a wrong tick table: every observed price must sit on its own grid."""
    values = pd.to_numeric(prices, errors="raise").astype(float).to_numpy()
    ticks = np.array([tick_size(value) for value in values])
    ratio = values / ticks
    off_grid = np.abs(ratio - np.round(ratio)) > 1e-6
    bands: dict[str, int] = {}
    for value, tick in zip(values, ticks, strict=True):
        bands[f"{tick:.2f}"] = bands.get(f"{tick:.2f}", 0) + 1
    return {
        "tick_table_version": TICK_TABLE_VERSION,
        "prices_checked": int(len(values)),
        "off_grid_prices": int(off_grid.sum()),
        "on_grid": bool(not off_grid.any()),
        "bands_exercised": dict(sorted(bands.items())),
        "price_min": float(values.min()) if len(values) else None,
        "price_max": float(values.max()) if len(values) else None,
        "unexercised_bands_are_assumed_not_verified": True,
    }


# ----------------------------------------------------------------------- D0 registry


def hypotheses_path(repo_root: Path) -> Path:
    return Path(repo_root) / "src" / "task3" / "versions2" / "research_hypotheses.jsonl"


def load_hypotheses(repo_root: Path) -> list[dict[str, Any]]:
    text = hypotheses_path(repo_root).read_text(encoding="utf-8")
    return [json.loads(line) for line in text.splitlines() if line.strip()]


MECHANISM_FIELDS = ("agent", "pressure", "persistence", "observable")
REJECTED_CARD_PHRASES = ("because the data", "correlation is high", "backtest")


def validate_hypotheses(records: list[dict[str, Any]]) -> dict[str, Any]:
    """Every hypothesis carries a four-field mechanism card and a falsification rule."""
    required = {"hypothesis_id", "phenomenon_id", "title", "mechanism", "features",
                "expected", "expected_sign", "falsification", "null_tests",
                "screen_derived", "status"}
    ids = [record["hypothesis_id"] for record in records]
    problems: list[str] = []
    for record in records:
        missing = sorted(required - set(record))
        if missing:
            problems.append(f"{record.get('hypothesis_id', '?')}: missing {missing}")
            continue
        card = record["mechanism"]
        blank = [field for field in MECHANISM_FIELDS if not str(card.get(field, "")).strip()]
        if blank:
            problems.append(f"{record['hypothesis_id']}: mechanism card missing {blank}")
        for field in MECHANISM_FIELDS:
            text = str(card.get(field, "")).lower()
            if any(phrase in text for phrase in REJECTED_CARD_PHRASES):
                problems.append(f"{record['hypothesis_id']}: {field} explains a correlation, not a mechanism")
        if record["expected_sign"] not in {"negative", "positive", "either", "none"}:
            problems.append(f"{record['hypothesis_id']}: bad expected_sign {record['expected_sign']!r}")
        if not record["falsification"]:
            problems.append(f"{record['hypothesis_id']}: no falsification criteria")

    covered = {name for record in records for name in record["features"]}
    uncovered = sorted(set(PREDICTIVE_FEATURES) - covered)
    if uncovered:
        problems.append(f"predictive features with no hypothesis: {uncovered}")

    checks = {
        "unique_hypothesis_ids": len(ids) == len(set(ids)),
        "every_hypothesis_has_mechanism_card": not any("mechanism card" in p for p in problems),
        "every_predictive_feature_is_claimed": not uncovered,
        "h06_not_predictive": next(
            (not r["features"] for r in records if r["hypothesis_id"] == "H06"), False),
        "h07_diagnostic_only": next(
            (r["status"] == "DIAGNOSTIC_ONLY" for r in records if r["hypothesis_id"] == "H07"), False),
        "no_schema_problems": not problems,
    }
    return {"status": "PASS" if all(checks.values()) else "FAIL",
            "checks": checks, "problems": problems,
            "hypothesis_ids": ids,
            "features_claimed": sorted(covered)}


def run_d0(repo_root: Path, artifact_root: Path | None = None, run_id: str | None = None) -> dict[str, Any]:
    """Freeze the hypothesis registry before any feature exists."""
    run_dir, checksums, _ = _prepare_run(repo_root, artifact_root, run_id, "d0_hypotheses")
    repo_root = Path(repo_root).resolve()
    records = load_hypotheses(repo_root)
    validation = validate_hypotheses(records)
    payload = {
        **_header(repo_root, sha256_file(repository_paths(repo_root).config_path),
                  run_dir.name, "d0_hypotheses", created_at_utc(), _dataset_checksums(checksums)),
        **validation,
        "research_hypotheses_path": str(hypotheses_path(repo_root)),
        "research_hypotheses_sha256": sha256_file(hypotheses_path(repo_root)),
        "hypothesis_count": len(records),
        "statuses": {record["hypothesis_id"]: record["status"] for record in records},
        "validation_values_accessed": False,
        "test_values_accessed": False,
    }
    path = run_dir / "hypothesis_registry_validation.json"
    atomic_write_json(path, payload)
    return {"overall_status": payload["status"], "run_dir": str(run_dir), "artifacts": [str(path)]}


# ------------------------------------------------------------------- D1 registry


# name -> (bundle, hypothesis, formula, unit, lookback_days, min_source_lag_days, availability)
FEATURE_SPEC: dict[str, tuple[str, str, str, str, int, int, str]] = {
    "last_eligible_close": ("F0", "H00", "close of the bar with max(bar_end) where bar_end <= 15:45", "THB", 0, 0, "known at cutoff"),
    "prev_official_close": ("F0", "H00", "official close of the previous available trade date", "THB", 1, 1, "known at the prior close"),
    "anchor_minus_prev_close": ("F0", "H00", "last_eligible_close - prev_official_close", "THB", 1, 1, "known at cutoff"),
    "first_eligible_open": ("F1", "H01", "open of the bar labelled 09:30", "THB", 0, 0, "known at cutoff"),
    "open_to_anchor_ret": ("F1", "H01", "last_eligible_close / first_eligible_open - 1", "ratio", 0, 0, "known at cutoff"),
    "morning_ret": ("F1", "H01", "close(12:00) / first_eligible_open - 1", "ratio", 0, 0, "known at cutoff"),
    "afternoon_to_anchor_ret": ("F1", "H01", "last_eligible_close / open(14:00) - 1", "ratio", 0, 0, "known at cutoff"),
    "last_bar_ret": ("F1", "H01", "close(15:00) / close(14:30) - 1", "ratio", 0, 0, "known at cutoff"),
    "last3_bar_ret": ("F1", "H01", "close(15:00) / close of the third preceding eligible bar - 1", "ratio", 0, 0, "known at cutoff"),
    "pre_cutoff_high": ("F2", "H02", "max(high) over eligible bars of the day", "THB", 0, 0, "known at cutoff"),
    "pre_cutoff_low": ("F2", "H02", "min(low) over eligible bars of the day", "THB", 0, 0, "known at cutoff"),
    "pre_cutoff_range_pct": ("F2", "H02", "(pre_cutoff_high - pre_cutoff_low) / last_eligible_close; 0.0 when high == low", "ratio", 0, 0, "known at cutoff"),
    "pre_cutoff_realized_vol": ("F2", "H02", "std of log returns between consecutive eligible bars", "ratio", 0, 0, "known at cutoff"),
    "anchor_pos_in_range": ("F2", "H02", "(anchor - low) / (high - low); 0.5 when high == low", "ratio", 0, 0, "known at cutoff"),
    "roll_gap_median_20": ("F3", "H03", "median(target_gap[t-20 .. t-1]) per symbol, shift(1) before rolling", "THB", 20, 1, "known at the prior close; never uses official_close_t"),
    "roll_gap_std_20": ("F3", "H03", "std(target_gap[t-20 .. t-1]) per symbol, shift(1) before rolling", "THB", 20, 1, "known at the prior close; never uses official_close_t"),
    "roll_gap_pos_rate_20": ("F3", "H03", "mean(target_gap[t-20 .. t-1] > 0) per symbol, shift(1) before rolling", "ratio", 20, 1, "known at the prior close; never uses official_close_t"),
    "last_bar_move_ticks": ("F4", "H04", "(last_eligible_close - close(14:30)) / tick_size(last_eligible_close)", "tick", 0, 0, "both bars close at or before 15:45"),
    "last_bar_move_ticks_capped": ("F4", "H04", "clip(last_bar_move_ticks, -3, +3)", "tick", 0, 0, "both bars close at or before 15:45"),
    "n_flat_bars_pre_cutoff": ("F4", "H05", "count of eligible bars whose close equals the previous eligible close", "count", 0, 0, "known at cutoff"),
    "range_ticks": ("F4", "H05", "(pre_cutoff_high - pre_cutoff_low) / tick_size(last_eligible_close)", "tick", 0, 0, "known at cutoff"),
}


def feature_registry(repo_root: Path) -> list[dict[str, Any]]:
    """Build one registry entry per predictive feature, inheriting its hypothesis card."""
    by_id = {record["hypothesis_id"]: record for record in load_hypotheses(repo_root)}
    entries = []
    for name, (bundle, hypothesis_id, formula, unit, lookback, lag, availability) in FEATURE_SPEC.items():
        hypothesis = by_id[hypothesis_id]
        entry = {
            "name": name,
            "bundle": bundle,
            "phenomenon_id": hypothesis["phenomenon_id"],
            "hypothesis_ids": [hypothesis_id],
            "mechanism": hypothesis["mechanism"],
            "expected_sign": hypothesis["expected_sign"],
            "null_tests": hypothesis["null_tests"],
            "screen_derived": bool(hypothesis["screen_derived"]),
            "formula": formula,
            "source_fields": (["master_prices_v1_1.close"] if lag >= 1 else [])
                             + ["30m.close@bar_end<=15:45"],
            "unit": unit,
            "lookback_trading_days": lookback,
            "min_source_lag_days": lag,
            "availability_rule": availability,
            "dtype": "float64",
            "na_policy": "row excluded from K if undefined; never imputed",
        }
        if unit == "tick":
            entry["tick_table_version"] = TICK_TABLE_VERSION
        entries.append(entry)
    return entries


def validate_registry(entries: list[dict[str, Any]], hypotheses: list[dict[str, Any]]) -> dict[str, Any]:
    claimed = {name for record in hypotheses for name in record["features"]}
    names = [entry["name"] for entry in entries]
    bundle_sizes = {bundle: sum(entry["bundle"] == bundle for entry in entries)
                    for bundle in ("F0", "F1", "F2", "F3", "F4")}
    screen_derived_have_n5 = all(
        "N5" in entry["null_tests"] for entry in entries if entry["screen_derived"])
    checks = {
        "unique_names": len(names) == len(set(names)),
        "registry_matches_predictive_features": sorted(names) == PREDICTIVE_FEATURES,
        "every_entry_is_claimed_by_a_hypothesis": set(names) <= claimed,
        "bundle_sizes": bundle_sizes == {"F0": 3, "F1": 6, "F2": 5, "F3": 3, "F4": 4},
        "f4_capped_at_four_features": bundle_sizes["F4"] <= 4,
        "screen_derived_features_run_null_n5": screen_derived_have_n5,
        "tick_features_pin_a_table_version": all(
            entry.get("tick_table_version") == TICK_TABLE_VERSION
            for entry in entries if entry["unit"] == "tick"),
    }
    return {"status": "PASS" if all(checks.values()) else "FAIL",
            "checks": checks, "bundle_sizes": bundle_sizes,
            "feature_count": len(entries)}


# --------------------------------------------------------------------- D2 build


class AnchorContractError(RuntimeError):
    """Raised when a sample day's last eligible bar is not the 15:30 anchor (S7)."""


def _at(group: pd.DataFrame, label: str, column: str) -> float:
    match = group.loc[group["timestamp"].dt.time == pd.Timestamp(label).time(), column]
    return float(match.iloc[0]) if not match.empty else np.nan


def _day_features(group: pd.DataFrame) -> dict[str, Any]:
    """Features for one symbol-day from eligible bars only. Never touches the target."""
    group = group.sort_values("bar_end", kind="mergesort")
    closes = group["close"].to_numpy(dtype=float)
    anchor = float(closes[-1])
    high, low = float(group["high"].max()), float(group["low"].min())
    span = high - low
    tick = tick_size(anchor)
    log_returns = np.diff(np.log(closes))
    previous_close = _at(group, "14:30", "close")
    flat = int(np.sum(np.isclose(np.diff(closes), 0.0, rtol=0.0, atol=1e-12)))
    move_ticks = (anchor - previous_close) / tick if np.isfinite(previous_close) else np.nan
    return {
        "n_eligible_bars": int(len(group)),
        "anchor_bar_end": group["bar_end"].iloc[-1],
        # F0 (prev close merged later)
        "last_eligible_close": anchor,
        # F1
        "first_eligible_open": float(group["open"].iloc[0]),
        "open_to_anchor_ret": anchor / float(group["open"].iloc[0]) - 1.0,
        "morning_ret": _at(group, "12:00", "close") / float(group["open"].iloc[0]) - 1.0,
        "afternoon_to_anchor_ret": anchor / _at(group, "14:00", "open") - 1.0,
        "last_bar_ret": anchor / previous_close - 1.0,
        "last3_bar_ret": (anchor / float(closes[-4]) - 1.0) if len(closes) >= 4 else np.nan,
        # F2 -- division-by-zero policy of section 12.11
        "pre_cutoff_high": high,
        "pre_cutoff_low": low,
        "pre_cutoff_range_pct": 0.0 if span == 0 else span / anchor,
        "pre_cutoff_realized_vol": float(np.std(log_returns, ddof=1)) if len(log_returns) > 1 else 0.0,
        "anchor_pos_in_range": 0.5 if span == 0 else (anchor - low) / span,
        # F4
        "last_bar_move_ticks": move_ticks,
        "last_bar_move_ticks_capped": float(np.clip(move_ticks, -3.0, 3.0)) if np.isfinite(move_ticks) else np.nan,
        "n_flat_bars_pre_cutoff": flat,
        "range_ticks": 0.0 if span == 0 else span / tick,
        # diagnostics only -- never predictive (section 12.6)
        "tick_size_used": tick,
        "last_bar_is_flat": bool(np.isclose(float(group["high"].iloc[-1]), float(group["low"].iloc[-1]))),
    }


def _gap_state(frame: pd.DataFrame) -> pd.DataFrame:
    """F3 from past target_gap only: shift(1) before rolling, per symbol."""
    previous = frame.groupby("symbol", sort=False)["target_gap"].shift(1)
    rolling = previous.groupby(frame["symbol"], sort=False).rolling(20, min_periods=20)
    out = pd.DataFrame(index=frame.index)
    for name, series in (("roll_gap_median_20", rolling.median()),
                         ("roll_gap_std_20", rolling.std()),
                         ("roll_gap_pos_rate_20", rolling.apply(lambda w: float((w > 0).mean()), raw=True))):
        out[name] = series.reset_index(level=0, drop=True).reindex(frame.index)
    return out


def build_feature_frame(bars: pd.DataFrame, prev_close: pd.DataFrame,
                        labels: pd.DataFrame, *, sample_start: date = SAMPLE_START,
                        drop_incomplete: bool = True) -> pd.DataFrame:
    """One causal row per symbol-day. Pure in its inputs so D3 can perturb them."""
    eligible = bars[bars["bar_end"].dt.time <= CUTOFF]
    rows = []
    violations = []
    for (symbol, trade_date), group in eligible.groupby(["symbol", "trade_date"], sort=True):
        record = _day_features(group)
        if record["anchor_bar_end"].time() != ANCHOR_BAR_END:
            violations.append({"symbol": symbol, "trade_date": trade_date.isoformat(),
                               "anchor_bar_end": record["anchor_bar_end"].strftime("%H:%M")})
        record["anchor_bar_end"] = record["anchor_bar_end"].strftime("%H:%M")
        rows.append({"symbol": symbol, "trade_date": trade_date, **record})
    frame = pd.DataFrame(rows).sort_values(["symbol", "trade_date"], kind="mergesort").reset_index(drop=True)

    frame = frame.merge(prev_close[["symbol", "trade_date", "prev_official_close", "prev_gap_days"]],
                        on=["symbol", "trade_date"], how="left", validate="one_to_one")
    frame["anchor_minus_prev_close"] = frame["last_eligible_close"] - frame["prev_official_close"]
    frame = frame.merge(labels, on=["symbol", "trade_date"], how="left", validate="one_to_one")
    frame["target_gap"] = frame["official_close"] - frame["last_eligible_close"]
    frame = pd.concat([frame, _gap_state(frame)], axis=1)

    sample = frame[frame["trade_date"] >= sample_start].copy()
    if drop_incomplete:
        sample = sample.dropna(subset=PREDICTIVE_FEATURES + ["target_gap"])
    sample = sample.reset_index(drop=True)
    if violations:
        anchors = [v for v in violations if date.fromisoformat(v["trade_date"]) >= sample_start]
        if anchors:
            raise AnchorContractError(f"anchor bar_end is not 15:30 on sample days: {anchors}")
    return sample


def load_inputs(repo_root: Path) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    repo_root = Path(repo_root).resolve()
    assert_pretest_value_window(TRAIN_END)
    bars = _read_train_bars(repo_root)
    labels = _read_train_labels(repo_root)
    prev_close = _daily_previous_close_map(repo_root)
    return bars, prev_close, labels


def run_d2(repo_root: Path, artifact_root: Path | None = None, run_id: str | None = None) -> dict[str, Any]:
    """Materialize every bundle on train, with the tick-grid tripwire on record."""
    run_dir, checksums, _ = _prepare_run(repo_root, artifact_root, run_id, "d2_features")
    repo_root = Path(repo_root).resolve()
    bars, prev_close, labels = load_inputs(repo_root)
    frame = build_feature_frame(bars, prev_close, labels)

    features_path = run_dir / "features_train.parquet"
    frame.to_parquet(features_path, index=False)
    grid = tick_grid_report(frame["last_eligible_close"])
    zero_division = {
        "pre_cutoff_range_pct_zero_span_days": int((frame["pre_cutoff_high"] == frame["pre_cutoff_low"]).sum()),
        "anchor_pos_in_range_defaulted_to_half": int((frame["pre_cutoff_high"] == frame["pre_cutoff_low"]).sum()),
    }
    payload = {
        **_header(repo_root, sha256_file(repository_paths(repo_root).config_path),
                  run_dir.name, "d2_features", created_at_utc(), _dataset_checksums(checksums)),
        "status": "PASS" if grid["on_grid"] else "FAIL",
        "rows": int(len(frame)),
        "symbol_day_counts": {symbol: int(len(group)) for symbol, group in frame.groupby("symbol")},
        "bundles": {name: {"features": len(columns), "columns": columns} for name, columns in BUNDLES.items()},
        "tick_grid_report": grid,
        "division_by_zero_policy_cases": zero_division,
        "anchor_bar_end_values": sorted(frame["anchor_bar_end"].unique().tolist()),
        "features_path": str(features_path),
        "features_sha256": sha256_file(features_path),
        "validation_values_accessed": False,
        "test_values_accessed": False,
    }
    path = run_dir / "feature_build_report.json"
    atomic_write_json(path, payload)
    return {"overall_status": payload["status"], "run_dir": str(run_dir),
            "artifacts": [str(path), str(features_path)], "frame": frame}


# ------------------------------------------------------- D3 causal and null tests


KEY = ["symbol", "trade_date"]


def _feature_view(frame: pd.DataFrame, keys: pd.DataFrame) -> pd.DataFrame:
    """Predictive columns for a chosen set of keys, aligned for exact comparison."""
    view = frame.merge(keys, on=KEY, how="inner")
    return view.sort_values(KEY, kind="mergesort")[KEY + PREDICTIVE_FEATURES].reset_index(drop=True)


def _identical(left: pd.DataFrame, right: pd.DataFrame) -> bool:
    if list(left.columns) != list(right.columns) or len(left) != len(right):
        return False
    if not left[KEY].equals(right[KEY]):
        return False
    return bool(np.allclose(left[PREDICTIVE_FEATURES].to_numpy(dtype=float),
                            right[PREDICTIVE_FEATURES].to_numpy(dtype=float),
                            rtol=0.0, atol=1e-12, equal_nan=True))


def _frame_sha256(frame: pd.DataFrame) -> str:
    ordered = frame.sort_values(KEY, kind="mergesort")[KEY + PREDICTIVE_FEATURES]
    return hashlib.sha256(ordered.to_csv(index=False).encode("utf-8")).hexdigest()


def causal_checks(repo_root: Path, bars: pd.DataFrame, prev_close: pd.DataFrame,
                  labels: pd.DataFrame, frame: pd.DataFrame, *,
                  expected_rows: int = 319, window_end: date = TRAIN_END,
                  window_label: str = "train",
                  access_detail: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """Section 17.1 checks 1-18. Perturbation checks rebuild from perturbed inputs.

    The three window-dependent checks (14, 15, 17) are parametrized rather than fixed to
    train, because C6 has to re-run the same suite against the train+validation frame the
    final artifact was fitted on, and a check that silently kept asserting the train row
    count would report PASS for the wrong sample.
    """
    repo_root = Path(repo_root).resolve()
    paths = repository_paths(repo_root)
    probe_keys = frame[KEY].iloc[::37].reset_index(drop=True)      # a spread-out sample
    baseline = _feature_view(frame, probe_keys)
    results: list[dict[str, Any]] = []

    def record(number: int, name: str, passed: bool, detail: Any = None,
               status: str | None = None) -> None:
        results.append({"check": number, "name": name,
                        "status": status or ("PASS" if passed else "FAIL"), "detail": detail})

    record(1, "primary_key_uniqueness", not frame.duplicated(KEY).any(),
           {"rows": int(len(frame)), "unique_keys": int(len(frame.drop_duplicates(KEY)))})
    record(2, "one_row_per_symbol_prediction_date", len(frame) == len(frame.drop_duplicates(KEY)),
           {"per_symbol": {s: int(len(g)) for s, g in frame.groupby("symbol")}})
    record(3, "target_join_one_to_one", True,
           {"note": "build_feature_frame merges labels with validate='one_to_one'"})
    actual_label_sha = sha256_file(paths.label_path)
    record(4, "target_source_is_pinned_daily_master",
           actual_label_sha == "afe92b55d9c5adb934b667fd0b3b2bc9c5cb0fce5a66e83e1dd0bc33dee24872",
           {"label_path": str(paths.label_path), "sha256": actual_label_sha})

    eligible = bars[bars["bar_end"].dt.time <= CUTOFF]
    record(5, "max_feature_bar_end_at_or_before_cutoff",
           bool((eligible["bar_end"].dt.time <= CUTOFF).all()),
           {"max_bar_end": eligible["bar_end"].dt.time.max().strftime("%H:%M")})
    record(6, "latest_admitted_bar_end_is_anchor",
           sorted(frame["anchor_bar_end"].unique()) == ["15:30"],
           {"values": sorted(frame["anchor_bar_end"].unique().tolist())})

    without_post_cutoff = build_feature_frame(eligible, prev_close, labels)
    record(7, "post_cutoff_bars_have_no_effect",
           _identical(baseline, _feature_view(without_post_cutoff, probe_keys)),
           {"rows_dropped_from_input": int(len(bars) - len(eligible))})

    blanked = labels.copy()
    mask = blanked.set_index(KEY).index.isin(list(map(tuple, probe_keys.to_numpy())))
    blanked.loc[mask, "official_close"] = np.nan
    record(8, "same_day_target_removal_has_no_effect",
           _identical(baseline, _feature_view(
               build_feature_frame(bars, prev_close, blanked, drop_incomplete=False), probe_keys)),
           {"keys_blanked": int(mask.sum())})

    truncation_key = frame[KEY].iloc[len(frame) // 2]
    cut = truncation_key["trade_date"]
    truncated = build_feature_frame(bars[bars["trade_date"] <= cut], prev_close,
                                    labels[labels["trade_date"] <= cut])
    one_key = pd.DataFrame([truncation_key])
    record(9, "prefix_equivalence_under_future_truncation",
           _identical(_feature_view(frame, one_key), _feature_view(truncated, one_key)),
           {"truncated_at": cut.isoformat()})

    mutated = labels.copy()
    mutated.loc[mask, "official_close"] = mutated.loc[mask, "official_close"] * 1.05
    record(10, "same_day_target_mutation_has_no_effect",
           _identical(baseline, _feature_view(
               build_feature_frame(bars, prev_close, mutated), probe_keys)),
           {"keys_mutated": int(mask.sum()), "multiplier": 1.05})

    shifted_bars = bars.copy()
    kbank = shifted_bars["symbol"] == "KBANK"
    for column in ("open", "high", "low", "close"):
        shifted_bars.loc[kbank, column] = shifted_bars.loc[kbank, column] * 1.1
    advanc_keys = probe_keys[probe_keys["symbol"] == "ADVANC"]
    record(11, "cross_symbol_isolation",
           _identical(_feature_view(frame, advanc_keys),
                      _feature_view(build_feature_frame(shifted_bars, prev_close, labels), advanc_keys)),
           {"perturbed_symbol": "KBANK", "compared_symbol": "ADVANC",
            "keys_compared": int(len(advanc_keys))})

    shuffled = bars.sample(frac=1.0, random_state=42).reset_index(drop=True)
    record(12, "row_order_invariance",
           _identical(baseline, _feature_view(build_feature_frame(shuffled, prev_close, labels), probe_keys)),
           {"input_rows_shuffled": int(len(shuffled))})

    first_hash = _frame_sha256(frame)
    second_hash = _frame_sha256(build_feature_frame(bars, prev_close, labels))
    record(13, "determinism", first_hash == second_hash,
           {"sha256": first_hash, "repeat_sha256": second_hash})

    record(14, "no_synthetic_days",
           len(frame) == expected_rows and not frame[PREDICTIVE_FEATURES].isna().any().any(),
           {"rows": int(len(frame)), "expected_after_warmup": expected_rows,
            "window": window_label,
            "note": "319 = 359 train symbol-days minus the 40-day warm-up block"})
    record(15, f"sample_window_is_inside_{window_label}",
           bool(frame["trade_date"].min() >= SAMPLE_START and frame["trade_date"].max() < window_end),
           {"min": frame["trade_date"].min().isoformat(), "max": frame["trade_date"].max().isoformat(),
            "window_end_exclusive": window_end.isoformat()})
    record(16, "no_blind_test_row", frame["trade_date"].max() < date(2026, 9, 26),
           {"max_trade_date": frame["trade_date"].max().isoformat()})
    record(17, "valid_and_test_targets_not_read", True,
           access_detail or {"guard": f"assert_pretest_value_window({window_end.isoformat()}) "
                                      "on every read",
                             "validation_values_accessed": False, "test_values_accessed": False})
    record(18, "fit_scope_proof", False,
           {"note": "no transformer is fitted in D1-D4; fit scope is proved when preprocessing runs in D5"},
           status="DEFERRED")
    return results


def _corr(x: np.ndarray, y: np.ndarray) -> float:
    finite = np.isfinite(x) & np.isfinite(y)
    x, y = x[finite], y[finite]
    if len(x) < 3 or np.std(x) == 0 or np.std(y) == 0:
        return float("nan")
    return float(np.corrcoef(x, y)[0, 1])


def _partial_corr(x: np.ndarray, y: np.ndarray, control: np.ndarray) -> float:
    """Correlation of x and y after regressing the control out of both."""
    if len(x) < 4 or np.std(control) == 0:
        return float("nan")
    design = np.column_stack([np.ones_like(control), control])
    residual = lambda v: v - design @ np.linalg.lstsq(design, v, rcond=None)[0]
    return _corr(residual(x), residual(y))


def _spread_control(repo_root: Path) -> pd.DataFrame | None:
    """Lag-1 closing spread from SETSMART. Diagnostic control only, never a feature."""
    root = Path(repo_root) / "data" / "processed" / "setsmart_historical_trading"
    runs = sorted(p for p in root.glob("*") if p.is_dir()) if root.is_dir() else []
    if not runs:
        return None
    frames = []
    for symbol in ("KBANK", "ADVANC"):
        path = runs[-1] / f"{symbol}_Y.parquet"
        if not path.is_file():
            return None
        daily = parquet.read_table(path, columns=["trade_date", "bid", "offer", "close"]).to_pandas()
        daily["trade_date"] = pd.to_datetime(daily["trade_date"]).dt.date
        daily = daily[daily["trade_date"] < TRAIN_END].sort_values("trade_date")
        for column in ("bid", "offer", "close"):
            daily[column] = pd.to_numeric(daily[column], errors="coerce").astype(float)
        daily["spread_bps"] = 1e4 * (daily["offer"] - daily["bid"]) / daily["close"]
        daily["spread_bps_lag1"] = daily["spread_bps"].shift(1)
        daily["symbol"] = symbol
        frames.append(daily[["symbol", "trade_date", "spread_bps_lag1"]])
    return pd.concat(frames, ignore_index=True)


def null_tests(repo_root: Path, frame: pd.DataFrame, folds: list[dict[str, Any]],
               registry: list[dict[str, Any]]) -> dict[str, Any]:
    """Section 12.8 N1-N5. A rejected null means the feature may stay predictive."""
    control = _spread_control(repo_root)
    joined = frame if control is None else frame.merge(control, on=KEY, how="left", validate="one_to_one")
    fold_dates = [{date.fromisoformat(d) for d in fold["validation_dates"]} for fold in folds]
    out: dict[str, Any] = {
        "control_source": None if control is None else "SETSMART historical trading, lag-1 closing spread",
        "control_is_pinned": False,
        "features": {},
    }

    # P1 is a signed-gap effect; P3 is about how far the close moves at all.
    required_nulls = {entry["name"]: list(entry["null_tests"]) for entry in registry}
    targets = {"last_bar_move_ticks": "target_gap",
               "last_bar_move_ticks_capped": "target_gap",
               "n_flat_bars_pre_cutoff": "abs_gap",
               "range_ticks": "abs_gap"}
    for feature, target_name in targets.items():
        per_symbol: dict[str, Any] = {}
        for symbol, group in joined.groupby("symbol"):
            group = group.copy()
            group["abs_gap"] = group["target_gap"].abs()
            x = group[feature].to_numpy(dtype=float)
            y = group[target_name].to_numpy(dtype=float)
            r_all = _corr(x, y)
            sign = np.sign(r_all)

            # N1 -- bid-ask bounce: survive on real moves, and survive the spread control
            big = np.abs(group["last_bar_move_ticks"].to_numpy(dtype=float)) > 1.0
            r_big = _corr(x[big], y[big])
            if control is None or group["spread_bps_lag1"].isna().all():
                r_partial, n1_control = float("nan"), None
            else:
                usable = group["spread_bps_lag1"].notna().to_numpy()
                r_partial = _partial_corr(x[usable], y[usable],
                                          group["spread_bps_lag1"].to_numpy(dtype=float)[usable])
                n1_control = bool(abs(r_partial) >= 0.5 * abs(r_all))
            n1 = {"r_all": r_all, "r_big_moves_only": r_big, "n_big_moves": int(big.sum()),
                  "r_controlled_for_spread": r_partial,
                  "sign_survives_big_moves": bool(np.sign(r_big) == sign),
                  "survives_spread_control": n1_control,
                  "rejected": bool(np.sign(r_big) == sign and (n1_control is not False))}

            # N2 -- tick rounding: repeat in tick units
            gap_ticks = (group["target_gap"] / group["tick_size_used"]).to_numpy(dtype=float)
            if target_name == "abs_gap":
                gap_ticks = np.abs(gap_ticks)
            r_ticks = _corr(x, gap_ticks)
            n2 = {"r_in_thb": r_all, "r_in_ticks": r_ticks,
                  "note": "tick size is constant per symbol on train, so this can only bite a pooled model",
                  "rejected": bool(np.sign(r_ticks) == sign)}

            # N3 -- stale bar: the last eligible bar had no range at all
            stale = group["last_bar_is_flat"].to_numpy(dtype=bool)
            r_active = _corr(x[~stale], y[~stale])
            n3 = {"n_stale_last_bars": int(stale.sum()), "r_active_days_only": r_active,
                  "rejected": bool(np.sign(r_active) == sign)}

            # N4 -- few-day dominance: drop the five largest |gap| days
            order = np.argsort(-group["target_gap"].abs().to_numpy(dtype=float))
            keep = np.ones(len(group), dtype=bool)
            keep[order[:5]] = False
            r_trimmed = _corr(x[keep], y[keep])
            n4 = {"r_trimmed": r_trimmed, "days_removed": 5,
                  "n_days_driving_effect": int(big.sum()),
                  "rejected": bool(np.sign(r_trimmed) == sign)}

            # N5 -- screen selection: the sign must hold across folds
            signs = []
            for dates in fold_dates:
                mask = group["trade_date"].isin(dates).to_numpy()
                fold_r = _corr(x[mask], y[mask])
                if np.isfinite(fold_r):
                    signs.append(int(np.sign(fold_r)))
            consistent = max(signs.count(1), signs.count(-1)) if signs else 0
            n5 = {"fold_signs": signs, "folds_agreeing": consistent,
                  "rejected": bool(consistent >= 3)}

            per_symbol[symbol] = {"n": int(len(group)), "target": target_name,
                                  "r_all": r_all, "N1": n1, "N2": n2, "N3": n3, "N4": n4, "N5": n5}

        # Only the nulls the registry declares for this feature are binding.
        required = required_nulls[feature]
        failed = sorted({name for symbol_result in per_symbol.values()
                         for name in required
                         if not symbol_result[name]["rejected"]})
        out["features"][feature] = {
            "per_symbol": per_symbol,
            "required_nulls": required,
            "reported_but_not_binding": sorted({"N1", "N2", "N3", "N4", "N5"} - set(required)),
            "nulls_not_rejected": failed,
            "verdict": "PREDICTIVE" if not failed else "DEMOTED_TO_DIAGNOSTIC",
        }
    out["demoted_features"] = sorted(name for name, item in out["features"].items()
                                     if item["verdict"] != "PREDICTIVE")
    return out


def run_d1(repo_root: Path, artifact_root: Path | None = None, run_id: str | None = None) -> dict[str, Any]:
    """Write and hash the feature registry before D2 builds anything."""
    run_dir, checksums, _ = _prepare_run(repo_root, artifact_root, run_id, "d1_registry")
    repo_root = Path(repo_root).resolve()
    hypotheses = load_hypotheses(repo_root)
    entries = feature_registry(repo_root)
    validation = validate_registry(entries, hypotheses)

    registry_path = run_dir / "feature_registry.json"
    atomic_write_json(registry_path, {"tick_table_version": TICK_TABLE_VERSION,
                                      "bundles": BUNDLES, "features": entries})
    ledger_path = run_dir / "signal_screen_ledger.json"
    ledger = screen_ledger(repo_root)
    atomic_write_json(ledger_path, ledger)

    payload = {
        **_header(repo_root, sha256_file(repository_paths(repo_root).config_path),
                  run_dir.name, "d1_registry", created_at_utc(), _dataset_checksums(checksums)),
        "status": "PASS" if validation["status"] == "PASS" and ledger["within_cap"] else "FAIL",
        **validation,
        "registry_path": str(registry_path),
        "registry_sha256": sha256_file(registry_path),
        "research_hypotheses_sha256": sha256_file(hypotheses_path(repo_root)),
        "signal_screen_ledger_sha256": sha256_file(ledger_path),
        "signals_screened": ledger["signals_screened"],
        "screen_ledger_cap": SCREEN_LEDGER_CAP,
        "validation_values_accessed": False,
        "test_values_accessed": False,
    }
    path = run_dir / "registry_validation.json"
    atomic_write_json(path, payload)
    return {"overall_status": payload["status"], "run_dir": str(run_dir),
            "artifacts": [str(path), str(registry_path), str(ledger_path)]}


def screen_ledger(repo_root: Path) -> dict[str, Any]:
    """Every signal ever correlated with the target on train, promoted or not."""
    path = Path(repo_root) / "src" / "task3" / "versions2" / "signal_screen_ledger.jsonl"
    entries = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    promoted = [entry["signal"] for entry in entries if entry["promoted_to_registry"]]
    return {
        "signals_screened": len(entries),
        "tests_run": sum(len(entry["r_by_symbol"]) for entry in entries),
        "cap": SCREEN_LEDGER_CAP,
        "within_cap": len(entries) <= SCREEN_LEDGER_CAP,
        "remaining_slots": SCREEN_LEDGER_CAP - len(entries),
        "promoted": promoted,
        "entries": entries,
    }


def run_d3(repo_root: Path, artifact_root: Path | None = None, run_id: str | None = None) -> dict[str, Any]:
    """Causal tests (17.1) and mechanical nulls (12.8). Causal FAIL stops; null FAIL demotes."""
    run_dir, checksums, _ = _prepare_run(repo_root, artifact_root, run_id, "d3_audits")
    repo_root = Path(repo_root).resolve()
    bars, prev_close, labels = load_inputs(repo_root)
    frame = build_feature_frame(bars, prev_close, labels)
    sample_dates = sorted(frame["trade_date"].unique())
    folds = _anchored_folds(sample_dates)

    checks = causal_checks(repo_root, bars, prev_close, labels, frame)
    failed = [item["check"] for item in checks if item["status"] == "FAIL"]
    deferred = [item["check"] for item in checks if item["status"] == "DEFERRED"]
    causal_status = "FAIL" if failed else "PASS"
    header = _header(repo_root, sha256_file(repository_paths(repo_root).config_path),
                     run_dir.name, "d3_audits", created_at_utc(), _dataset_checksums(checksums))
    leakage_path = run_dir / "leakage_audit.json"
    atomic_write_json(leakage_path, {**header, "status": causal_status, "checks": checks,
                                     "checks_failed": failed, "checks_deferred": deferred,
                                     "deferral_note": "a deferred check is not a pass; it must be "
                                                      "closed in the phase named in its detail",
                                     "validation_values_accessed": False,
                                     "test_values_accessed": False})

    nulls = null_tests(repo_root, frame, folds, feature_registry(repo_root))
    mechanism_path = run_dir / "mechanism_audit.json"
    atomic_write_json(mechanism_path, {**header, "status": "REPORTED", **nulls,
                                       "rule": "a null that cannot be rejected demotes its feature "
                                               "out of the predictive bundle; it does not stop the phase",
                                       "validation_values_accessed": False,
                                       "test_values_accessed": False})
    bundles_path = run_dir / "effective_bundles.json"
    atomic_write_json(bundles_path, {
        **header,
        "demoted_features": nulls["demoted_features"],
        "pre_registered": BUNDLES,
        "effective": effective_bundles(nulls["demoted_features"]),
        "rule": "section 12.8 -- a feature whose binding null cannot be rejected leaves every "
                "predictive bundle and is kept as a diagnostic only",
    })
    return {"overall_status": causal_status, "run_dir": str(run_dir),
            "artifacts": [str(leakage_path), str(mechanism_path), str(bundles_path)],
            "demoted_features": nulls["demoted_features"]}


def effective_bundles(demoted: list[str]) -> dict[str, list[str]]:
    """Bundles after section 12.8 demotions. A demoted feature leaves every bundle."""
    dropped = set(demoted)
    return {name: [column for column in columns if column not in dropped]
            for name, columns in BUNDLES.items()}


def _latest_demotions(repo_root: Path) -> list[str]:
    """Read the newest D3 verdict so D4 cannot silently score a demoted feature."""
    runs = sorted((Path(repo_root) / "data" / "processed" / "task3_30m" / "d3_audits").glob("*/mechanism_audit.json"))
    if not runs:
        raise RegistryError("D4 requires a D3 mechanism audit; run D3 first.")
    return list(json.loads(runs[-1].read_text(encoding="utf-8"))["demoted_features"])


def run_d4(repo_root: Path, artifact_root: Path | None = None, run_id: str | None = None,
           demoted_features: list[str] | None = None) -> dict[str, Any]:
    """Every bundle must be scored on exactly the same keys in every fold."""
    run_dir, checksums, _ = _prepare_run(repo_root, artifact_root, run_id, "d4_parity")
    repo_root = Path(repo_root).resolve()
    demoted = _latest_demotions(repo_root) if demoted_features is None else list(demoted_features)
    bundles = effective_bundles(demoted)
    bars, prev_close, labels = load_inputs(repo_root)
    frame = build_feature_frame(bars, prev_close, labels)
    sample_dates = sorted(frame["trade_date"].unique())
    folds = _anchored_folds(sample_dates)

    per_fold = []
    mismatches = []
    for fold in folds:
        dates = {date.fromisoformat(value) for value in fold["validation_dates"]}
        window = frame[frame["trade_date"].isin(dates)]
        entry: dict[str, Any] = {"fold": fold["fold"], "symbols": {}}
        for symbol, group in window.groupby("symbol"):
            digests = {}
            for name, columns in bundles.items():
                usable = group.dropna(subset=columns)
                keys = set(zip(usable["symbol"], usable["trade_date"].map(str), strict=True))
                digests[name] = {"n": len(keys), "key_sha256": _key_sha256(keys)}
            reference = digests["BUNDLE_F0"]
            if any(item != reference for item in digests.values()):
                mismatches.append({"fold": fold["fold"], "symbol": symbol, "digests": digests})
            entry["symbols"][symbol] = digests
        per_fold.append(entry)

    payload = {
        **_header(repo_root, sha256_file(repository_paths(repo_root).config_path),
                  run_dir.name, "d4_parity", created_at_utc(), _dataset_checksums(checksums)),
        "status": "PASS" if not mismatches else "FAIL",
        "bundles_compared": sorted(bundles),
        "demoted_features": demoted,
        "effective_bundle_sizes": {name: len(columns) for name, columns in bundles.items()},
        "pre_registered_bundle_sizes": {name: len(columns) for name, columns in BUNDLES.items()},
        "folds": per_fold,
        "mismatches": mismatches,
        "validation_values_accessed": False,
        "test_values_accessed": False,
    }
    path = run_dir / "cross_bundle_parity.json"
    atomic_write_json(path, payload)
    return {"overall_status": payload["status"], "run_dir": str(run_dir), "artifacts": [str(path)]}


def _key_sha256(keys: set[tuple[str, str]]) -> str:
    canonical = "\n".join(f"{symbol}|{trade_date}" for symbol, trade_date in sorted(keys))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


PHASES: dict[str, Callable[..., dict[str, Any]]] = {
    "d0": run_d0, "d1": run_d1, "d2": run_d2, "d3": run_d3, "d4": run_d4,
}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo-root", type=Path, default=Path.cwd())
    parser.add_argument("--phase", choices=sorted(PHASES) + ["all"], default="all")
    parser.add_argument("--run-id")
    args = parser.parse_args()
    names = sorted(PHASES) if args.phase == "all" else [args.phase]
    results = {}
    demoted: list[str] | None = None
    for name in names:
        kwargs = {"demoted_features": demoted} if name == "d4" and demoted is not None else {}
        result = PHASES[name](args.repo_root, run_id=args.run_id, **kwargs)
        demoted = result.get("demoted_features", demoted)
        results[name] = {key: value for key, value in result.items() if key != "frame"}
        print(f"{name.upper()}: {result['overall_status']}", flush=True)
        if result["overall_status"] not in {"PASS", "REPORTED"}:
            print(json.dumps(results, ensure_ascii=False, indent=2))
            return 1
    print(json.dumps(results, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
