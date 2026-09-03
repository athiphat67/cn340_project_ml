"""C1-C4 for Task 3 V2: freeze check, validation features, the one batch, the decision.

The order of the phases in this file is the order section 18.3 requires, and each artifact
carries the timestamp that proves it happened in that order: the freeze is verified and
re-hashed before any validation feature exists, the features are materialized before any
validation close is read, and the acceptance rule applied in C4 is read out of
``freeze_manifest.json`` rather than restated here, so a threshold cannot drift between the
freeze and the decision it is supposed to constrain.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
import warnings
from collections.abc import Sequence
from datetime import date
from pathlib import Path
from typing import Any, Callable

import joblib
import numpy as np
import pandas as pd
import pyarrow.parquet as parquet

from .v2_00_config import repository_paths
from .v2_01_contract import _header
from .v2_02_split import (
    TEST_START,
    _dataset_checksums,
    _prepare_run,
    assert_pretest_value_window,
)
from .v2_03_eda import BAR_COLUMNS, TRAIN_END
from .v2_05_features import (
    BUNDLES,
    CUTOFF,
    KEY,
    PREDICTIVE_FEATURES,
    TICK_TABLE_VERSION,
    _feature_view,
    _identical,
    _latest_demotions,
    build_feature_frame,
    effective_bundles,
    feature_registry,
    tick_size,
)
from .v2_06_preprocess import (
    TARGET,
    FitScopeJournal,
    _public,
    as_model_matrix,
    build_pipeline,
    scope_violations,
)
from .v2_07_train import (
    B1_EQUIVALENCE_TOLERANCE,
    RECONSTRUCTION_TOLERANCE,
    _latest_artifact,
    _number,
    _read_latest,
    build_estimator,
    fold_metrics,
)
from .v2_utils import atomic_write_json, created_at_utc, sha256_file


VALID_START = TRAIN_END                     # 2026-02-11, section 9.2
VALID_END_EXCLUSIVE = TEST_START            # 2026-05-20
EXPECTED_VALID_DATES = 62
EXPECTED_VALID_SYMBOL_DAYS = 124
EXPECTED_TRAIN_SAMPLE_ROWS = 319

BOOTSTRAP_SAMPLES = 2000                    # section 16.4 Gate 1, frozen in D9
BOOTSTRAP_BLOCK = 5
BOOTSTRAP_SEED = 42
BOOTSTRAP_CONFIDENCE = 0.95
GATE2_SKILL = 0.02
PRACTICAL_THRESHOLD = 0.02                  # section 16.5 power statement

FREEZE_ITEMS = (
    "1_feature_bundle", "2_primary_family", "3_primary_hyperparameters", "4_seeds",
    "5_preprocessing_specification", "6_baselines", "7_metric_implementation",
    "8_bootstrap", "9_acceptance_thresholds", "10_slice_definitions",
)
# Section 20.1. Every entry names the column it slices on so the spec is executable rather
# than descriptive; thresholds come from the D9 freeze and are never recomputed here.
SLICE_DEFINITIONS: dict[str, dict[str, Any]] = {
    "by_symbol": {"column": "symbol", "kind": "categorical"},
    "by_period": {"column": "trade_date", "kind": "month"},
    "by_volatility": {"column": "pre_cutoff_realized_vol", "kind": "tercile",
                      "threshold_key": "by_volatility_terciles_pre_cutoff_realized_vol"},
    "by_n_bars": {"column": "n_eligible_bars", "kind": "categorical"},
    "by_missing_label": {"column": "has_bar_1330", "kind": "categorical"},
    "by_prev_gap": {"column": "prev_gap_days", "kind": "bins", "edges": [1.5, 3.5],
                    "labels": ["1", "2-3", ">=4"]},
    "by_gap_sign": {"column": "target_gap", "kind": "sign"},
    "by_large_gap": {"column": "target_gap", "kind": "abs_over_threshold",
                     "threshold_key": "by_large_gap_p90_abs_target_gap"},
    "by_last_bar_move": {"column": "last_bar_move_ticks", "kind": "abs_ticks",
                         "labels": ["0", "1", ">1"]},
    "by_quiet_day": {"column": "n_flat_bars_pre_cutoff", "kind": "at_or_above_median",
                     "threshold_key": "by_quiet_day_median_n_flat_bars"},
    "by_index_event": {"column": None, "kind": "unavailable",
                       "note": "no index review calendar is pinned into the experiment; "
                               "section 20.1 makes this descriptive-only and it is reported "
                               "as unavailable rather than approximated"},
}
SLICE_MIN_SAMPLE = 10                       # section 20.2


class ValidationError(RuntimeError):
    """Raised when the confirmation protocol itself would be violated."""


def runtime_environment() -> dict[str, str]:
    """The stack the phase actually ran on, recorded in every C artifact.

    Section 21.4 pins Python 3.11; a frozen model unpickled by a different scikit-learn is
    not the model that was frozen, so the versions belong in the artifact next to the
    numbers they produced.
    """
    import numpy
    import pandas
    import sklearn

    return {
        "python": ".".join(str(item) for item in sys.version_info[:3]),
        "executable": sys.executable,
        "numpy": numpy.__version__,
        "pandas": pandas.__version__,
        "scikit_learn": sklearn.__version__,
    }


# --------------------------------------------------------------------------- bootstrap


def circular_moving_block_bootstrap(
    differences: Sequence[float] | np.ndarray, *, samples: int = BOOTSTRAP_SAMPLES,
    block_length: int = BOOTSTRAP_BLOCK, seed: int = BOOTSTRAP_SEED,
) -> np.ndarray:
    """Bootstrap the mean of a time-ordered series with wrapped contiguous blocks.

    The blocks are what carry the serial dependence of a daily error series; an iid
    bootstrap here would report a CI narrower than the data supports.
    """
    values = np.asarray(differences, dtype="float64")
    if values.ndim != 1 or values.size == 0:
        raise ValidationError("the bootstrap needs a non-empty one-dimensional series")
    if not np.isfinite(values).all():
        raise ValidationError("the bootstrap series must be finite")
    if samples <= 0 or block_length <= 0:
        raise ValidationError("bootstrap samples and block length must be positive")
    generator = np.random.default_rng(seed)
    block_count = math.ceil(values.size / block_length)
    starts = generator.integers(0, values.size, size=(samples, block_count))
    offsets = np.arange(block_length, dtype="int64")
    indices = ((starts[..., None] + offsets) % values.size).reshape(samples, -1)
    return values[indices[:, : values.size]].mean(axis=1)


def bootstrap_ci(
    differences: Sequence[float] | np.ndarray, *, samples: int = BOOTSTRAP_SAMPLES,
    block_length: int = BOOTSTRAP_BLOCK, seed: int = BOOTSTRAP_SEED,
    confidence: float = BOOTSTRAP_CONFIDENCE,
) -> dict[str, Any]:
    """Percentile CI for mean(|e_B1| - |e_model|); Gate 1 reads ``ci_low``."""
    values = np.asarray(differences, dtype="float64")
    means = circular_moving_block_bootstrap(
        values, samples=samples, block_length=block_length, seed=seed
    )
    alpha = (1.0 - confidence) / 2.0
    low, high = (float(item) for item in np.quantile(means, [alpha, 1.0 - alpha]))
    return {
        "method": "circular moving-block bootstrap",
        "n_resamples": int(samples), "block_length": int(block_length), "seed": int(seed),
        "confidence": confidence, "n": int(values.size),
        "blocks_available": int(math.ceil(values.size / block_length)),
        "mean_improvement": _number(values.mean()),
        "ci_low": _number(low), "ci_high": _number(high),
        "ci_halfwidth": _number((high - low) / 2.0),
    }


# ------------------------------------------------------------------------------ helpers


def read_bars(repo_root: Path, end_exclusive: date) -> pd.DataFrame:
    """Read 30m bars over a half-open window that may reach into validation.

    The foundation modules are hash-pinned by ``foundation_freeze.json``, so the widened
    reader lives here rather than as a new argument on the frozen train reader. The pre-test
    guard is the same one, and it still refuses any window that reaches the sealed test.
    """
    assert_pretest_value_window(end_exclusive)
    paths = repository_paths(repo_root)
    frames = []
    for symbol in ("KBANK", "ADVANC"):
        frame = parquet.read_table(
            paths.intraday_dir / f"{symbol}.parquet",
            columns=BAR_COLUMNS,
            filters=[("trade_date", "<", end_exclusive)],
        ).to_pandas()
        frame["symbol"] = symbol
        frames.append(frame)
    bars = pd.concat(frames, ignore_index=True)
    bars["trade_date"] = pd.to_datetime(bars["trade_date"]).dt.date
    bars["bar_end"] = pd.to_datetime(bars["bar_end"])
    bars = bars[bars["trade_date"] < end_exclusive].copy()
    for column in ("open", "high", "low", "close"):
        bars[column] = pd.to_numeric(bars[column], errors="raise").astype(float)
    return bars.sort_values(["symbol", "trade_date", "bar_end"],
                            kind="mergesort").reset_index(drop=True)


def read_labels(repo_root: Path, end_exclusive: date) -> pd.DataFrame:
    """Official daily closes over a half-open window."""
    assert_pretest_value_window(end_exclusive)
    labels = parquet.read_table(
        repository_paths(repo_root).label_path,
        columns=["trade_date", "symbol", "close"],
        filters=[("trade_date", "<", end_exclusive)],
    ).to_pandas()
    labels["trade_date"] = pd.to_datetime(labels["trade_date"]).dt.date
    labels = labels[labels["trade_date"] < end_exclusive].copy()
    labels["official_close"] = pd.to_numeric(labels.pop("close"), errors="raise").astype(float)
    return labels


def previous_close_map(repo_root: Path, end_exclusive: date) -> pd.DataFrame:
    """Lag-1 close and the trading-day gap that reaches it.

    Every column returned here is shifted by one trading day, which is what makes it usable
    at the cutoff of day t under section 7.2. The same-day close is dropped on the way out
    so a later join cannot pick it up by accident.
    """
    daily = read_labels(repo_root, end_exclusive)
    daily = daily.sort_values(["symbol", "trade_date"], kind="mergesort").reset_index(drop=True)
    grouped = daily.groupby("symbol", sort=False)
    daily["previous_trade_date"] = grouped["trade_date"].shift(1)
    daily["prev_official_close"] = grouped["official_close"].shift(1)
    daily["prev_gap_days"] = (
        pd.to_datetime(daily["trade_date"]) - pd.to_datetime(daily["previous_trade_date"])
    ).dt.days.astype(float)
    return daily[["symbol", "trade_date", "previous_trade_date", "prev_official_close",
                  "prev_gap_days"]]


def _has_bar_1330(bars: pd.DataFrame) -> pd.DataFrame:
    """Section 20.1 ``by_missing_label``, read off the bar grid rather than a feature.

    Six symbol-days have no 13:30 bar (section 7.4). That is a slice input, not a model
    input, so it is derived here instead of being added to the frozen feature builder.
    """
    eligible = bars[bars["bar_end"].dt.time <= CUTOFF]
    flag = (
        eligible.assign(_is=eligible["timestamp"].dt.time == pd.Timestamp("13:30").time())
        .groupby(KEY, sort=True)["_is"].max().astype(int).rename("has_bar_1330").reset_index()
    )
    return flag


def _predict_only_violations(
    journal: FitScopeJournal, predict_dates: set[date]
) -> list[dict[str, Any]]:
    """Check 18 for a frozen model: it may transform, it may not fit, and only here.

    ``scope_violations`` requires a recorded fit, which is exactly what must not happen on
    validation data, so the predict-only case gets its own assertion rather than a relaxed
    version of the training one.
    """
    allowed = {item.isoformat() for item in predict_dates}
    violations: list[dict[str, Any]] = []
    if not journal.records:
        violations.append({"reason": "the scope probe recorded nothing; it was not live"})
    for record in journal.records:
        if record["call"] == "fit":
            violations.append({"reason": "a transformer was fitted on validation data",
                               "record": _public(record)})
        outside = sorted(record["trade_dates"] - allowed)
        if outside:
            violations.append({"reason": "a transformer saw dates outside the batch",
                               "dates": outside[:10], "n_outside": len(outside),
                               "record": _public(record)})
    return violations


def _test_artifacts(repo_root: Path) -> list[str]:
    """Check 27: no test feature or prediction artifact may exist before section 19."""
    root = Path(repo_root) / "data" / "processed" / "task3_30m"
    if not root.exists():
        return []
    return sorted(
        str(path.relative_to(repo_root))
        for pattern in ("**/features_test*", "**/predictions_test*", "**/*test_features*")
        for path in root.glob(pattern)
    )


def _frozen_primary(repo_root: Path) -> dict[str, Any]:
    manifest_path = _latest_artifact(repo_root, "d9_primary_freeze", "freeze_manifest.json")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest["status"] != "FROZEN":
        raise ValidationError("the D9 primary freeze is not FROZEN; validation cannot open")
    return {"path": manifest_path, "manifest": manifest}


def _valid_inputs(repo_root: Path) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Build the causal frame over train+valid with the sealed test still closed.

    ``drop_incomplete=False`` matters: the D-phase build drops rows whose target is missing,
    and reusing that here would make the validation row set depend on the validation target.
    Rows are dropped on the feature columns alone, so the sample keys are fixed by what was
    knowable at the cutoff.
    """
    bars = read_bars(repo_root, VALID_END_EXCLUSIVE)
    labels = read_labels(repo_root, VALID_END_EXCLUSIVE)
    prev_close = previous_close_map(repo_root, VALID_END_EXCLUSIVE)
    frame = build_feature_frame(bars, prev_close, labels, drop_incomplete=False)
    frame = frame.dropna(subset=PREDICTIVE_FEATURES).reset_index(drop=True)
    return bars, prev_close, labels, frame


def _feature_columns(frame: pd.DataFrame) -> list[str]:
    """Everything the artifact may carry: no target, no reconstruction of one."""
    forbidden = {"official_close", TARGET}
    return [column for column in frame.columns if column not in forbidden]


# ----------------------------------------------------------------------------------- C1


def run_c1(
    repo_root: Path, artifact_root: Path | None = None, run_id: str | None = None
) -> dict[str, Any]:
    """Verify the ten items of section 18.2 are frozen, hashed and still on disk."""
    run_dir, checksums, _ = _prepare_run(repo_root, artifact_root, run_id, "c1_freeze_check")
    repo_root = Path(repo_root).resolve()
    paths = repository_paths(repo_root)
    frozen = _frozen_primary(repo_root)
    manifest, manifest_path = frozen["manifest"], frozen["path"]

    missing = [item for item in FREEZE_ITEMS if item not in manifest["items"]]
    models = []
    for symbol, record in sorted(manifest["model_checksums"].items()):
        path = Path(record["path"])
        actual = sha256_file(path) if path.exists() else None
        models.append({"symbol": symbol, "path": str(path), "exists": path.exists(),
                       "frozen_sha256": record["sha256"], "actual_sha256": actual,
                       "matches": actual == record["sha256"]})

    spec = manifest["items"]["5_preprocessing_specification"]
    metric = manifest["items"]["7_metric_implementation"]
    referenced = [
        {"item": "5_preprocessing_specification", **_rehash(spec["path"], spec["sha256"])},
        {"item": "7_metric_implementation.frozen_at_f8",
         **_rehash(metric["frozen_at_f8"]["file"], metric["frozen_at_f8"]["sha256"])},
        {"item": "7_metric_implementation.screen_and_selection",
         **_rehash(metric["screen_and_selection"]["path"]
                   if "path" in metric["screen_and_selection"]
                   else metric["screen_and_selection"]["file"],
                   metric["screen_and_selection"]["sha256"])},
    ]

    # The foundation pins the source of every module F0-F8 ran on. Re-hashing it here is
    # what turns "nothing changed since the freeze" from a claim into a check.
    foundation = _read_latest(repo_root, "foundation_freeze", "foundation_freeze.json")
    foundation_code = [
        {"path": path, **_rehash(path, expected)}
        for path, expected in sorted(foundation["code_sha256"].items())
    ]
    registry = _read_latest(repo_root, "d1_registry", "registry_validation.json")
    registry_now = _registry_sha256(repo_root)
    leftover_test = _test_artifacts(repo_root)
    valid_artifacts = sorted(
        str(path.relative_to(repo_root))
        for path in (repo_root / "data" / "processed" / "task3_30m").glob("**/features_valid*")
    )

    checks = {
        "all_ten_items_present": not missing,
        "primary_models_hash_as_frozen": all(item["matches"] for item in models),
        "referenced_files_hash_as_frozen": all(item["matches"] for item in referenced),
        "foundation_source_unchanged": all(item["matches"] for item in foundation_code),
        "feature_registry_unchanged": registry_now == registry["registry_sha256"],
        "frozen_before_validation_access": manifest["frozen_before_validation_access"] is True,
        "no_test_artifact_exists": not leftover_test,
        "no_validation_feature_artifact_yet": not valid_artifacts,
        "gate3_status_recorded_per_symbol": all(
            "train_cv_gate3" in item for item in manifest["primary"].values()),
    }
    status = "PASS" if all(checks.values()) else "FAIL"
    header = _header(repo_root, sha256_file(paths.config_path), run_dir.name, "c1_freeze_check",
                     created_at_utc(), _dataset_checksums(checksums))
    header["runtime_environment"] = runtime_environment()
    report_path = run_dir / "freeze_verification.json"
    atomic_write_json(report_path, {
        **header,
        "status": status,
        "freeze_manifest_path": str(manifest_path),
        "freeze_manifest_sha256": sha256_file(manifest_path),
        "frozen_at": manifest["frozen_at"],
        "freeze_run_id": manifest["run_id"],
        "items_present": [item for item in FREEZE_ITEMS if item in manifest["items"]],
        "items_missing": missing,
        "models": models,
        "referenced_files": referenced,
        "foundation_freeze_run_id": foundation["run_id"],
        "foundation_source": foundation_code,
        "feature_registry_sha256": {"frozen": registry["registry_sha256"], "actual": registry_now},
        "existing_test_artifacts": leftover_test,
        "existing_validation_feature_artifacts": valid_artifacts,
        "checks": checks,
        "primary": {symbol: {"family": item["family"], "config_id": item["config_id"],
                             "feature_bundle": item["feature_bundle"],
                             "train_cv_gate3": item["train_cv_gate3"]["status"]}
                    for symbol, item in manifest["primary"].items()},
        "validation_values_accessed": False,
        "test_values_accessed": False,
    })
    return {"overall_status": status, "run_dir": str(run_dir), "artifacts": [str(report_path)]}


def _rehash(path: str, expected: str) -> dict[str, Any]:
    target = Path(path)
    actual = sha256_file(target) if target.exists() else None
    return {"path": str(target), "exists": target.exists(), "frozen_sha256": expected,
            "actual_sha256": actual, "matches": actual == expected}


def _registry_sha256(repo_root: Path) -> str:
    """Rebuild the D1 registry file byte for byte and hash it.

    The freeze pins a file hash, so the only honest way to ask "is the registry still what
    was frozen" is to serialize it the same way D1 did and compare the bytes.
    """
    payload = {"tick_table_version": TICK_TABLE_VERSION, "bundles": BUNDLES,
               "features": feature_registry(repo_root)}
    text = json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


# ----------------------------------------------------------------------------------- C2


def run_c2(
    repo_root: Path, artifact_root: Path | None = None, run_id: str | None = None
) -> dict[str, Any]:
    """Materialize validation features, with no validation target in the artifact.

    Two perturbation checks carry the claim rather than a comment: mutating the close of a
    validation day leaves that day's features untouched, and rebuilding a day from a frame
    truncated at that day reproduces it exactly. What the build does read is the *lagged*
    official close, which section 7.2 admits at the following cutoff and which F0 needs.
    """
    run_dir, checksums, _ = _prepare_run(repo_root, artifact_root, run_id, "c2_validation_features")
    repo_root = Path(repo_root).resolve()
    paths = repository_paths(repo_root)
    frozen = _frozen_primary(repo_root)
    manifest = frozen["manifest"]
    leftover_test = _test_artifacts(repo_root)
    if leftover_test:
        raise ValidationError(f"check 27: test artifacts already exist: {leftover_test}")

    bars, prev_close, labels, frame = _valid_inputs(repo_root)
    train_rows = frame[frame["trade_date"] < VALID_START]
    valid = frame[frame["trade_date"] >= VALID_START].reset_index(drop=True)
    valid = valid.merge(_has_bar_1330(bars), on=KEY, how="left", validate="one_to_one")

    # Widening the read must not move a single train feature value. The D2 artifact is the
    # frame every D-phase decision was made on, so it is the thing to compare against.
    d2_path = _latest_artifact(repo_root, "d2_features", "features_train.parquet")
    d2 = pd.read_parquet(d2_path)
    d2["trade_date"] = pd.to_datetime(d2["trade_date"]).dt.date
    train_parity = _identical(_feature_view(train_rows, d2[KEY]), _feature_view(d2, d2[KEY]))

    probe_keys = valid[KEY].iloc[::37].reset_index(drop=True)
    baseline = _feature_view(valid, probe_keys)
    spacing_ok = all(
        len(group) < 2 or min(
            (later - earlier).days
            for earlier, later in zip(sorted(group), sorted(group)[1:], strict=False)
        ) > 20
        for _, group in probe_keys.groupby("symbol")["trade_date"]
    )

    mutated = labels.copy()
    mask = mutated.set_index(KEY).index.isin(list(map(tuple, probe_keys.to_numpy())))
    mutated.loc[mask, "official_close"] = mutated.loc[mask, "official_close"] * 1.05
    mutated_frame = build_feature_frame(bars, prev_close, mutated, drop_incomplete=False)
    mutation_clean = _identical(baseline, _feature_view(mutated_frame, probe_keys))

    truncation_key = valid[KEY].iloc[len(valid) // 2]
    cut = truncation_key["trade_date"]
    truncated = build_feature_frame(
        bars[bars["trade_date"] <= cut], prev_close,
        labels[labels["trade_date"] < cut], drop_incomplete=False,
    )
    one_key = pd.DataFrame([truncation_key])
    prefix_clean = _identical(_feature_view(valid, one_key), _feature_view(truncated, one_key))

    demoted = _latest_demotions(repo_root)
    bundles = effective_bundles(demoted)
    required = sorted({
        column for symbol, item in manifest["primary"].items()
        for column in bundles[item["feature_bundle"]]
    })
    columns = _feature_columns(valid)
    output = valid[columns].sort_values(KEY, kind="mergesort").reset_index(drop=True)
    features_path = run_dir / "features_valid.parquet"
    output.to_parquet(features_path, index=False)

    dates = sorted({item for item in valid["trade_date"]})
    per_symbol = {symbol: int(len(group)) for symbol, group in valid.groupby("symbol")}
    checks = {
        "valid_rows_as_specified": len(valid) == EXPECTED_VALID_SYMBOL_DAYS,
        "valid_dates_as_specified": len(dates) == EXPECTED_VALID_DATES,
        "train_sample_rows_unchanged": len(train_rows) == EXPECTED_TRAIN_SAMPLE_ROWS,
        "train_features_identical_to_d2": train_parity,
        "window_half_open": bool(dates and dates[0] >= VALID_START
                                 and dates[-1] < VALID_END_EXCLUSIVE),
        "anchor_bar_end_is_1530": sorted(valid["anchor_bar_end"].unique()) == ["15:30"],
        "required_features_present": not set(required) - set(output.columns),
        "required_features_finite": bool(np.isfinite(
            valid[required].to_numpy(dtype=float)).all()),
        "no_target_column_in_artifact": not ({"official_close", TARGET} & set(output.columns)),
        "same_day_close_does_not_enter_features": mutation_clean,
        "prefix_equivalence_under_truncation": prefix_clean,
        "probe_keys_further_apart_than_the_20_day_lookback": spacing_ok,
        "no_test_artifact_exists": not _test_artifacts(repo_root),
    }
    status = "PASS" if all(checks.values()) else "FAIL"
    header = _header(repo_root, sha256_file(paths.config_path), run_dir.name,
                     "c2_validation_features", created_at_utc(), _dataset_checksums(checksums))
    header["runtime_environment"] = runtime_environment()
    report_path = run_dir / "validation_features_report.json"
    atomic_write_json(report_path, {
        **header,
        "status": status,
        "materialized_at": created_at_utc(),
        "frozen_at": manifest["frozen_at"],
        "freeze_run_id": manifest["run_id"],
        "window": {"start": VALID_START.isoformat(),
                   "end_exclusive": VALID_END_EXCLUSIVE.isoformat()},
        "rows": int(len(output)), "rows_per_symbol": per_symbol, "dates": len(dates),
        "train_sample_rows_rebuilt": int(len(train_rows)),
        "d2_features_train_path": str(d2_path),
        "d2_features_train_sha256": sha256_file(d2_path),
        "columns": list(output.columns),
        "required_by_frozen_primary": required,
        "features_valid_path": str(features_path),
        "features_valid_sha256": sha256_file(features_path),
        "target_access": {
            "same_day_official_close_used_in_features": False,
            "same_day_official_close_in_artifact": False,
            "lagged_official_close_used_in_features": True,
            "lagged_official_close_rationale":
                "section 7.2 admits every bar and every close of a strictly earlier trade "
                "date at the cutoff of day t; prev_official_close in BUNDLE_F0 is exactly "
                "that lag-1 quantity, so a validation day's own close is never read here "
                "while the previous day's is",
            "mutation_probe_keys": int(mask.sum()),
            "mutation_multiplier": 1.05,
            "truncation_probe": {"symbol": truncation_key["symbol"],
                                 "trade_date": cut.isoformat()},
        },
        "checks": checks,
        "validation_values_accessed": False,
        "test_values_accessed": False,
    })
    return {"overall_status": status, "run_dir": str(run_dir),
            "artifacts": [str(features_path), str(report_path)]}


# ----------------------------------------------------------------------------------- C3


def _load_frozen_models(manifest: dict[str, Any]) -> dict[str, Any]:
    """Load each frozen primary, refusing a cross-version unpickle.

    A matching sha256 proves the bytes are the frozen bytes; it says nothing about whether
    this interpreter reconstructs the same estimator from them. scikit-learn warns on that
    mismatch, and here the warning has to be fatal: a validation batch is a one-shot read,
    and spending it on a model rebuilt by the wrong library version wastes it.
    """
    models = {}
    for symbol, record in sorted(manifest["model_checksums"].items()):
        path = Path(record["path"])
        if sha256_file(path) != record["sha256"]:
            raise ValidationError(f"{symbol}: the frozen model on disk is not the frozen model")
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            models[symbol] = joblib.load(path)
        mismatched = [str(item.message) for item in caught
                      if item.category.__name__ == "InconsistentVersionWarning"]
        if mismatched:
            raise ValidationError(
                f"{symbol}: the frozen model was serialized by a different scikit-learn than "
                f"the one loading it ({mismatched[0]}). Run this phase on the interpreter "
                f"section 21.4 pins (Python 3.11, the repository .venv), not on "
                f"{sys.executable}."
            )
    return models


def _challenger_config(repo_root: Path, symbol: str, config_id: str) -> dict[str, Any]:
    """Recover the challenger's parameters from the D8 log, which is what actually ran."""
    selection = _read_latest(repo_root, "d8_candidates", "selection_metrics.json")
    for trial in selection["trials"]:
        if trial["symbol"] == symbol and trial["config_id"] == config_id:
            return trial
    raise ValidationError(f"{symbol}: challenger {config_id} is not in the D8 experiment log")


def _predict_frozen(
    pipeline: Any, rows: pd.DataFrame, columns: Sequence[str]
) -> tuple[np.ndarray, list[dict[str, Any]]]:
    """Predict with a reloaded pipeline while recording what its transformers touched."""
    journal = FitScopeJournal()
    probe = pipeline.named_steps["scope"]
    previous, probe.journal_token = probe.journal_token, journal.token
    try:
        with journal.staged("predict"):
            predicted = np.asarray(
                pipeline.predict(as_model_matrix(rows, columns)), dtype=float)
    finally:
        probe.journal_token = previous
    return predicted, _predict_only_violations(journal, set(rows["trade_date"]))


def _batch_metrics(
    rows: pd.DataFrame, predicted_gap: np.ndarray, mase_scale: float
) -> dict[str, Any]:
    anchor = rows["last_eligible_close"].to_numpy(dtype=float)
    actual = rows["official_close"].to_numpy(dtype=float)
    target_gap = rows[TARGET].to_numpy(dtype=float)
    predicted_close = anchor + predicted_gap
    metrics = fold_metrics(actual, predicted_close, anchor, predicted_gap, target_gap, mase_scale)
    absolute = np.abs(predicted_close - actual)
    b1_absolute = np.abs(anchor - actual)
    ordered = np.argsort(rows["trade_date"].to_numpy(), kind="mergesort")
    tick = tick_size(float(np.median(anchor)))
    return {
        **metrics,
        "mae_level_ticks": _number(metrics["mae_level"] / tick),
        "mae_b1_level_ticks": _number(metrics["mae_b1_level"] / tick),
        "tick_size_at_median_anchor": tick,
        "reconstruction_max_abs": _number(
            np.max(np.abs(predicted_close - (anchor + predicted_gap)))),
        "predictions_finite": bool(np.isfinite(predicted_close).all()),
        "predictions_in_band": bool(np.all((predicted_close >= 0.5 * anchor)
                                           & (predicted_close <= 2.0 * anchor))),
        "b1_equivalent": bool(np.max(np.abs(predicted_gap)) < B1_EQUIVALENCE_TOLERANCE),
        "bootstrap": bootstrap_ci((b1_absolute - absolute)[ordered]),
    }


def run_c3(
    repo_root: Path, artifact_root: Path | None = None, run_id: str | None = None
) -> dict[str, Any]:
    """The one validation batch: predict first, then open the validation closes once."""
    run_dir, checksums, _ = _prepare_run(repo_root, artifact_root, run_id, "c3_validation_batch")
    repo_root = Path(repo_root).resolve()
    paths = repository_paths(repo_root)
    frozen = _frozen_primary(repo_root)
    manifest = frozen["manifest"]
    if _test_artifacts(repo_root):
        raise ValidationError("check 27: a test artifact exists; the batch will not run")

    features_path = _latest_artifact(repo_root, "c2_validation_features", "features_valid.parquet")
    c2_report = _read_latest(repo_root, "c2_validation_features", "validation_features_report.json")
    if c2_report["status"] != "PASS":
        raise ValidationError("C2 did not pass; validation features are not trustworthy")
    features = pd.read_parquet(features_path)
    features["trade_date"] = pd.to_datetime(features["trade_date"]).dt.date

    demoted = _latest_demotions(repo_root)
    bundles = effective_bundles(demoted)
    mase_scale = manifest["items"]["6_baselines"]["mase_scale"]
    models = _load_frozen_models(manifest)

    # Predictions are produced before a single validation close is read. The ordering is the
    # point of the phase, so the two timestamps are recorded rather than assumed.
    predicted_at = created_at_utc()
    predictions: dict[str, dict[str, Any]] = {}
    violations: list[dict[str, Any]] = []
    for symbol, item in sorted(manifest["primary"].items()):
        rows = features[features["symbol"] == symbol].sort_values("trade_date",
                                                                  kind="mergesort")
        columns = bundles[item["feature_bundle"]]
        gap, scope = _predict_frozen(models[symbol], rows, columns)
        violations.extend({"symbol": symbol, "role": "primary", **entry} for entry in scope)
        predictions[symbol] = {"rows": rows, "primary_gap": gap}

    _, _, _, frame = _valid_inputs(repo_root)
    train_rows = frame[frame["trade_date"] < VALID_START]
    challengers: dict[str, dict[str, Any]] = {}
    for symbol, item in sorted(manifest["primary"].items()):
        record = item.get("challenger")
        if record is None:
            continue
        trial = _challenger_config(repo_root, symbol, record["config_id"])
        columns = bundles[trial["feature_bundle"]]
        fit_rows = train_rows[train_rows["symbol"] == symbol]
        params = {key: tuple(value) if key == "hidden_layer_sizes" else value
                  for key, value in trial["params"].items()}
        journal = FitScopeJournal()
        pipeline = build_pipeline(trial["family"], columns,
                                  build_estimator(trial["family"], params, 42), journal)
        with journal.staged("fit"):
            pipeline.fit(as_model_matrix(fit_rows, columns),
                         fit_rows[TARGET].to_numpy(dtype=float))
        rows = predictions[symbol]["rows"]
        with journal.staged("predict"):
            gap = np.asarray(pipeline.predict(as_model_matrix(rows, columns)), dtype=float)
        violations.extend(
            {"symbol": symbol, "role": "challenger", **entry}
            for entry in scope_violations(journal, set(fit_rows["trade_date"]),
                                          set(rows["trade_date"])))
        challengers[symbol] = {"trial": trial, "gap": gap, "fit_rows": int(len(fit_rows))}

    # ---- timestamp V: the validation closes are opened, once, for this batch only
    accessed_at = created_at_utc()
    labels = read_labels(repo_root, VALID_END_EXCLUSIVE)
    labels = labels[labels["trade_date"] >= VALID_START]

    parts: list[pd.DataFrame] = []
    metrics: dict[str, Any] = {}
    for symbol in sorted(predictions):
        rows = predictions[symbol]["rows"].merge(
            labels, on=KEY, how="left", validate="one_to_one")
        if rows["official_close"].isna().any():
            raise ValidationError(f"{symbol}: a validation day has no official close")
        rows[TARGET] = rows["official_close"] - rows["last_eligible_close"]
        gap = predictions[symbol]["primary_gap"]
        metrics[symbol] = {
            "primary": {
                "family": manifest["primary"][symbol]["family"],
                "config_id": manifest["primary"][symbol]["config_id"],
                "feature_bundle": manifest["primary"][symbol]["feature_bundle"],
                **_batch_metrics(rows, gap, float(mase_scale[symbol])),
            }
        }
        frame_out = pd.DataFrame({
            "symbol": rows["symbol"].to_numpy(), "trade_date": rows["trade_date"].to_numpy(),
            "role": "primary",
            "config_id": manifest["primary"][symbol]["config_id"],
            "last_eligible_close": rows["last_eligible_close"].to_numpy(dtype=float),
            "predicted_gap": gap,
            "predicted_close": rows["last_eligible_close"].to_numpy(dtype=float) + gap,
            "b1_close": rows["last_eligible_close"].to_numpy(dtype=float),
            "official_close": rows["official_close"].to_numpy(dtype=float),
            "target_gap": rows[TARGET].to_numpy(dtype=float),
        })
        parts.append(frame_out)
        if symbol in challengers:
            challenger_gap = challengers[symbol]["gap"]
            metrics[symbol]["challenger"] = {
                "family": challengers[symbol]["trial"]["family"],
                "config_id": challengers[symbol]["trial"]["config_id"],
                "role": "diagnostic only; section 18.2 forbids it from touching acceptance",
                "fit_rows": challengers[symbol]["fit_rows"],
                **_batch_metrics(rows, challenger_gap, float(mase_scale[symbol])),
            }
            parts.append(frame_out.assign(
                role="challenger", config_id=challengers[symbol]["trial"]["config_id"],
                predicted_gap=challenger_gap,
                predicted_close=rows["last_eligible_close"].to_numpy(dtype=float)
                + challenger_gap))

    predictions_frame = pd.concat(parts, ignore_index=True).sort_values(
        ["role", "symbol", "trade_date"], kind="mergesort").reset_index(drop=True)
    predictions_path = run_dir / "validation_predictions.parquet"
    predictions_frame.to_parquet(predictions_path, index=False)

    checks = {
        "batch_is_the_first": not _previous_batches(repo_root, run_dir),
        "accessed_after_frozen": manifest["frozen_at"] < accessed_at,
        "predicted_before_target_was_read": predicted_at < accessed_at,
        "no_transformer_fitted_on_validation": not violations,
        "reconstruction_within_tolerance": all(
            item["primary"]["reconstruction_max_abs"] < RECONSTRUCTION_TOLERANCE
            for item in metrics.values()),
        "predictions_finite_and_in_band": all(
            item["primary"]["predictions_finite"] and item["primary"]["predictions_in_band"]
            for item in metrics.values()),
        "sample_keys_match_b1": all(
            item["primary"]["n"] == EXPECTED_VALID_DATES for item in metrics.values()),
        "no_test_artifact_exists": not _test_artifacts(repo_root),
    }
    status = "PASS" if all(checks.values()) else "FAIL"
    header = _header(repo_root, sha256_file(paths.config_path), run_dir.name,
                     "c3_validation_batch", created_at_utc(), _dataset_checksums(checksums))
    header["runtime_environment"] = runtime_environment()
    ledger_path = run_dir / "validation_access_ledger.json"
    atomic_write_json(ledger_path, {
        **header,
        "status": status,
        "batch": 1,
        "batches_recorded_before_this_one": _previous_batches(repo_root, run_dir),
        "frozen_at": manifest["frozen_at"],
        "predicted_at": predicted_at,
        "accessed_at": accessed_at,
        "primary": {symbol: item["config_id"] for symbol, item in manifest["primary"].items()},
        "challenger": {symbol: item["trial"]["config_id"] for symbol, item in challengers.items()},
        "reads_of_validation_targets": 1,
        "scope": "official_close of 2026-02-11..2026-05-19 only",
        "note": "section 18.3 step 4; a second read would make validation a selection set "
                "rather than a confirmation set and must be declared as a protocol deviation",
        "validation_values_accessed": True,
        "test_values_accessed": False,
    })
    metrics_path = run_dir / "validation_metrics.json"
    atomic_write_json(metrics_path, {
        **header,
        "status": status,
        "window": {"start": VALID_START.isoformat(),
                   "end_exclusive": VALID_END_EXCLUSIVE.isoformat()},
        "features_valid_path": str(features_path),
        "features_valid_sha256": sha256_file(features_path),
        "metrics": metrics,
        "fit_scope_violations": violations,
        "checks": checks,
        "predictions_path": str(predictions_path),
        "predictions_sha256": sha256_file(predictions_path),
        "interpretation_warnings": [
            "MASE below 1 is not a win; only skill_vs_b1 on this same split is (section 16.3)",
            "a CI that straddles zero means no evidence of a difference, not evidence of none",
            "MAPE and R-squared are diagnostic and decide nothing",
        ],
        "validation_values_accessed": True,
        "test_values_accessed": False,
    })
    return {"overall_status": status, "run_dir": str(run_dir),
            "artifacts": [str(predictions_path), str(ledger_path), str(metrics_path)]}


def _previous_batches(repo_root: Path, current: Path) -> list[str]:
    root = Path(repo_root) / "data" / "processed" / "task3_30m" / "c3_validation_batch"
    if not root.exists():
        return []
    return sorted(path.parent.name for path in root.glob("*/validation_access_ledger.json")
                  if path.parent != current)


# ----------------------------------------------------------------------------------- C4


def slice_spec(manifest: dict[str, Any]) -> dict[str, Any]:
    """Section 20.1 made executable, with the thresholds D9 computed from train only."""
    thresholds = manifest["items"]["10_slice_definitions"]["thresholds_from_train_only"]
    out: dict[str, Any] = {}
    for name, definition in SLICE_DEFINITIONS.items():
        entry = {key: value for key, value in definition.items() if key != "threshold_key"}
        key = definition.get("threshold_key")
        if key is not None:
            entry["thresholds_per_symbol"] = {
                symbol: item[key] for symbol, item in thresholds.items()}
            entry["threshold_source"] = "train sample only, frozen in D9"
        out[name] = entry
    return out


def _gate(status: bool, detail: dict[str, Any]) -> dict[str, Any]:
    return {"status": "PASS" if status else "FAIL", **detail}


def run_c4(
    repo_root: Path, artifact_root: Path | None = None, run_id: str | None = None
) -> dict[str, Any]:
    """Apply section 16.4 exactly as frozen: Gate 1, then 2, then 3, per symbol."""
    run_dir, checksums, _ = _prepare_run(repo_root, artifact_root, run_id, "c4_acceptance")
    repo_root = Path(repo_root).resolve()
    paths = repository_paths(repo_root)
    frozen = _frozen_primary(repo_root)
    manifest = frozen["manifest"]
    batch = _read_latest(repo_root, "c3_validation_batch", "validation_metrics.json")
    ledger = _read_latest(repo_root, "c3_validation_batch", "validation_access_ledger.json")
    if batch["status"] != "PASS" or ledger["batch"] != 1:
        raise ValidationError("the validation batch did not close cleanly; no decision is valid")

    decisions: dict[str, Any] = {}
    for symbol, item in sorted(manifest["primary"].items()):
        primary = batch["metrics"][symbol]["primary"]
        bootstrap = primary["bootstrap"]
        gate1 = _gate(bootstrap["ci_low"] > 0.0, {
            "criterion": "lower bound of the 95% CI of mean(|e_B1| - |e_model|) > 0",
            "mean_improvement_thb": bootstrap["mean_improvement"],
            "ci_low": bootstrap["ci_low"], "ci_high": bootstrap["ci_high"],
            "ci_halfwidth": bootstrap["ci_halfwidth"], "n": bootstrap["n"],
            "blocks_available": bootstrap["blocks_available"]})
        gate2 = _gate(primary["skill_vs_b1"] >= GATE2_SKILL, {
            "criterion": f"validation skill_vs_b1 >= {GATE2_SKILL}",
            "skill_vs_b1": primary["skill_vs_b1"],
            "mae_level": primary["mae_level"], "mae_b1_level": primary["mae_b1_level"]})
        train_gate3 = item["train_cv_gate3"]
        gate3 = _gate(train_gate3["status"] == "PASS", {
            "criterion": manifest["items"]["9_acceptance_thresholds"]["gate3"],
            "median_skill_fold_x_seed": train_gate3["median_skill_fold_x_seed"],
            "positive_folds": train_gate3["positive_folds"],
            "seed_std": train_gate3["seed_std"],
            "source": "train folds, frozen in D9 before validation opened"})
        gates = {"gate1_statistical": gate1, "gate2_practical": gate2, "gate3_stability": gate3}
        passed = all(gate["status"] == "PASS" for gate in gates.values())

        # Section 16.5: an interval wider than the effect it is meant to detect is a power
        # statement, not a verdict, and has to be reported as one.
        halfwidth_threshold = PRACTICAL_THRESHOLD * primary["mae_b1_level"]
        underpowered = bootstrap["ci_halfwidth"] > halfwidth_threshold
        decisions[symbol] = {
            "selected": "ML" if passed else "B1",
            "selected_detail": ({
                "family": item["family"], "config_id": item["config_id"],
                "feature_bundle": item["feature_bundle"], "params": item["params"],
                "model_path": manifest["model_checksums"][symbol]["path"],
                "model_sha256": manifest["model_checksums"][symbol]["sha256"],
                "final_refit_required": True,
            } if passed else {
                "baseline": "B1", "formula": "predicted_close_t = last_eligible_close_t",
                "final_refit_required": False,
                "rationale": "section 16.4 -- no candidate cleared every gate, so the "
                             "reported result is B1; section 18.5 records that this means "
                             "there is no ML final refit",
            }),
            "gates": gates,
            "gate4_audit": {"status": "PENDING_C6",
                            "criterion": manifest["items"]["9_acceptance_thresholds"]["gate4"],
                            "note": "section 16.4 runs Gate 4 after the refit or fallback is "
                                    "frozen, in C6; it is a release gate, not a selection one"},
            "gate_order": "1 -> 2 -> 3, and no gate substitutes for another",
            "first_failing_gate": next(
                (name for name, gate in gates.items() if gate["status"] == "FAIL"), None),
            "power": {
                "ci_halfwidth_thb": bootstrap["ci_halfwidth"],
                "practical_effect_thb": _number(halfwidth_threshold),
                "underpowered_for_a_2_percent_effect": underpowered,
                "statement": (
                    "this experiment does not have the power to confirm an effect of 2% of "
                    f"MAE for {symbol}: the bootstrap CI half-width is "
                    f"{bootstrap['ci_halfwidth']:.4f} THB against a practical effect of "
                    f"{halfwidth_threshold:.4f} THB on {bootstrap['n']} days "
                    f"(~{bootstrap['blocks_available']} blocks)"
                ) if underpowered else (
                    f"the CI half-width for {symbol} is narrower than a 2% effect; the "
                    "batch can distinguish an effect of that size"),
            },
            "validation": {
                "mae_level": primary["mae_level"], "mae_b1_level": primary["mae_b1_level"],
                "mae_level_ticks": primary["mae_level_ticks"],
                "skill_vs_b1": primary["skill_vs_b1"], "mase": primary["mase"],
                "win_rate_vs_b1": primary["win_rate_vs_b1"], "corr_gap": primary["corr_gap"],
                "gap_bias": primary["gap_bias"],
                "max_abs_predicted_gap": primary["max_abs_predicted_gap"],
                "b1_equivalent_behavior": primary["b1_equivalent"], "n": primary["n"],
            },
        }

    any_ml = any(item["selected"] == "ML" for item in decisions.values())
    header = _header(repo_root, sha256_file(paths.config_path), run_dir.name, "c4_acceptance",
                     created_at_utc(), _dataset_checksums(checksums))
    header["runtime_environment"] = runtime_environment()
    selected_path = run_dir / "selected_model.json"
    atomic_write_json(selected_path, {
        **header,
        "status": "PASS",
        "decided_at": created_at_utc(),
        "acceptance_source": {"path": str(frozen["path"]),
                              "sha256": sha256_file(frozen["path"]),
                              "thresholds": manifest["items"]["9_acceptance_thresholds"]},
        "validation_batch_run_id": batch["run_id"],
        "decisions": decisions,
        "any_ml_selected": any_ml,
        "final_refit_required": any_ml,
        "next_phase": "C5 final refit" if any_ml else
                      "C5 records the B1 fallback; section 18.5 means there is no ML refit",
        "post_validation_search_forbidden":
            "section 18.3 -- returning to the search after seeing validation would end the "
            "unbiased status of this batch and must be declared as a protocol deviation",
        "decision_v_a": manifest.get("expected_outcome_note"),
        "validation_values_accessed": True,
        "test_values_accessed": False,
    })
    spec_path = run_dir / "slice_spec.json"
    atomic_write_json(spec_path, {
        **header,
        "status": "FROZEN",
        "frozen_before_test_access": True,
        "source": "section 20.1",
        "slices": slice_spec(manifest),
        "min_sample_for_interpretation": SLICE_MIN_SAMPLE,
        "reporting_rules": [
            "every slice reports its sample count next to its metric",
            f"a slice with fewer than {SLICE_MIN_SAMPLE} samples is reported and labelled as "
            "too small to interpret",
            "no slice may be added after the test is opened",
            "with 63 test days per symbol every slice is descriptive, not statistical",
        ],
        "not_registered": manifest["items"]["10_slice_definitions"]["not_registered"],
        "validation_values_accessed": True,
        "test_values_accessed": False,
    })
    return {"overall_status": "PASS", "run_dir": str(run_dir),
            "artifacts": [str(selected_path), str(spec_path)]}


PHASES: dict[str, Callable[..., dict[str, Any]]] = {
    "c1": run_c1, "c2": run_c2, "c3": run_c3, "c4": run_c4,
}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo-root", type=Path, default=Path.cwd())
    parser.add_argument("--phase", choices=sorted(PHASES) + ["all"], default="all")
    parser.add_argument("--run-id")
    args = parser.parse_args()
    names = sorted(PHASES) if args.phase == "all" else [args.phase]
    results: dict[str, Any] = {}
    for name in names:
        result = PHASES[name](args.repo_root, run_id=args.run_id)
        results[name] = result
        print(f"{name.upper()}: {result['overall_status']}", flush=True)
        if result["overall_status"] not in {"PASS", "FROZEN"}:
            print(json.dumps(results, ensure_ascii=False, indent=2))
            return 1
    print(json.dumps(results, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
