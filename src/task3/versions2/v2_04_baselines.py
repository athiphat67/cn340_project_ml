"""F8 baselines and metric freeze for Task 3 V2."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pyarrow.parquet as parquet
from sklearn.linear_model import Ridge
from sklearn.metrics import r2_score
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import RobustScaler

from .v2_00_config import repository_paths
from .v2_01_contract import _header
from .v2_02_split import _anchored_folds, _dataset_checksums, _prepare_run, assert_pretest_value_window
from .v2_03_eda import TRAIN_END, build_train_snapshots, _read_train_bars, _read_train_labels
from .v2_utils import atomic_write_json, created_at_utc, sha256_file


F0_COLUMNS = ["last_eligible_close", "prev_official_close", "anchor_minus_prev_close"]


def _float_values(values: pd.Series | np.ndarray) -> np.ndarray:
    return np.asarray(values, dtype=float)


def _mae(actual: pd.Series | np.ndarray, predicted: pd.Series | np.ndarray) -> float:
    return float(np.mean(np.abs(_float_values(actual) - _float_values(predicted))))


def _rmse(actual: pd.Series | np.ndarray, predicted: pd.Series | np.ndarray) -> float:
    error = _float_values(predicted) - _float_values(actual)
    return float(np.sqrt(np.mean(np.square(error))))


def _mase(model_mae: float, scale: float) -> float:
    if scale <= 0:
        raise ValueError("MASE scale must be positive")
    return float(model_mae / scale)


def _r2(actual: pd.Series | np.ndarray, predicted: pd.Series | np.ndarray) -> float:
    return float(r2_score(_float_values(actual), _float_values(predicted)))


def _skill(model_mae: float, baseline_mae: float) -> float:
    return float(1.0 - model_mae / baseline_mae) if baseline_mae else 0.0


def _shifted_rolling_gap_median(frame: pd.DataFrame) -> pd.Series:
    """Compute B3 using the twenty prior symbol observations, excluding today."""
    previous_gap = frame.groupby("symbol", sort=False)["target_gap"].shift(1)
    return (
        previous_gap.groupby(frame["symbol"], sort=False)
        .rolling(20, min_periods=20)
        .median()
        .reset_index(level=0, drop=True)
        .reindex(frame.index)
    )


def _daily_previous_close_map(repo_root: Path) -> pd.DataFrame:
    """Return previous-trading-date close from the daily master, before materialization."""
    assert_pretest_value_window(TRAIN_END)
    daily = parquet.read_table(
        repository_paths(repo_root).label_path,
        columns=["trade_date", "symbol", "close"],
        filters=[("trade_date", "<", TRAIN_END)],
    ).to_pandas()
    daily["trade_date"] = pd.to_datetime(daily["trade_date"]).dt.date
    daily["official_close_daily"] = pd.to_numeric(daily.pop("close"), errors="raise").astype(float)
    daily = daily.sort_values(["symbol", "trade_date"], kind="mergesort").reset_index(drop=True)
    grouped = daily.groupby("symbol", sort=False)
    daily["previous_trade_date"] = grouped["trade_date"].shift(1)
    daily["prev_official_close"] = grouped["official_close_daily"].shift(1)
    daily["prev_gap_days"] = (
        pd.to_datetime(daily["trade_date"]) - pd.to_datetime(daily["previous_trade_date"])
    ).dt.days.astype(float)
    return daily[
        [
            "symbol",
            "trade_date",
            "official_close_daily",
            "previous_trade_date",
            "prev_official_close",
            "prev_gap_days",
        ]
    ]


def _prepare_baseline_frame(
    repo_root: Path,
) -> tuple[pd.DataFrame, dict[str, Any], dict[str, float], dict[str, int]]:
    frame = build_train_snapshots(_read_train_bars(repo_root), _read_train_labels(repo_root))
    mase_scale = {
        symbol: float(group["target_gap"].abs().mean())
        for symbol, group in frame.groupby("symbol")
    }
    mase_scale_rows = {
        symbol: int(len(group)) for symbol, group in frame.groupby("symbol")
    }
    frame = frame.sort_values(["symbol", "trade_date"], kind="mergesort").reset_index(drop=True)
    frame = frame.merge(
        _daily_previous_close_map(repo_root),
        on=["symbol", "trade_date"],
        how="left",
        validate="one_to_one",
    )
    frame["anchor_minus_prev_close"] = frame["last_eligible_close"] - frame["prev_official_close"]
    frame["roll_gap_median_20"] = _shifted_rolling_gap_median(frame)
    frame = frame[frame["trade_date"] >= pd.Timestamp("2025-06-05").date()].copy()
    frame = frame.dropna(subset=F0_COLUMNS + ["roll_gap_median_20", "previous_trade_date", "prev_gap_days"]).reset_index(drop=True)
    mismatch = ~np.isclose(
        frame["official_close"].to_numpy(dtype=float),
        frame["official_close_daily"].to_numpy(dtype=float),
        rtol=0.0,
        atol=1e-12,
    )
    proof = {
        "source": "daily master previous available trade date",
        "daily_master_path": str(repository_paths(repo_root).label_path),
        "matched_rows": int(len(frame)),
        "mismatch_count": int(mismatch.sum()),
        "previous_date_strictly_before_current": bool(
            (pd.to_datetime(frame["previous_trade_date"]) < pd.to_datetime(frame["trade_date"])).all()
        ),
        "prev_gap_days_distribution": {
            str(int(key)): int(value)
            for key, value in frame["prev_gap_days"].value_counts().sort_index().items()
        },
    }
    return frame, proof, mase_scale, mase_scale_rows


def _key_sha256(keys: set[tuple[str, str]]) -> str:
    canonical = "\n".join(f"{symbol}|{trade_date}" for symbol, trade_date in sorted(keys))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def run_f8(repo_root: Path, artifact_root: Path | None = None, run_id: str | None = None) -> dict[str, Any]:
    """Evaluate B1--B4 on shared anchored folds and freeze metrics."""
    run_dir, checksums, _ = _prepare_run(repo_root, artifact_root, run_id, "f8_baselines")
    paths = repository_paths(repo_root)
    frame, previous_close_proof, mase_scale, mase_scale_rows = _prepare_baseline_frame(repo_root)
    dates = sorted(frame["trade_date"].unique())
    folds = _anchored_folds(dates)
    records: list[dict[str, Any]] = []
    parity_checks: list[dict[str, Any]] = []
    for fold in folds:
        fit_dates = set(fold["fit_dates"])
        val_dates = set(fold["validation_dates"])
        # The fold helper stores ISO strings to keep its artifact JSON serializable.
        fit_dates = {pd.Timestamp(value).date() for value in fit_dates}
        val_dates = {pd.Timestamp(value).date() for value in val_dates}
        for symbol in ("KBANK", "ADVANC"):
            fit = frame[(frame["symbol"] == symbol) & frame["trade_date"].isin(fit_dates)]
            val = frame[(frame["symbol"] == symbol) & frame["trade_date"].isin(val_dates)]
            if val.empty:
                continue
            predictions = {
                "B1": val["last_eligible_close"].to_numpy(dtype=float),
                "B2": val["prev_official_close"].to_numpy(dtype=float),
                "B3": (val["last_eligible_close"] + val["roll_gap_median_20"]).to_numpy(dtype=float),
            }
            model = Pipeline(
                [
                    ("scale", RobustScaler()),
                    ("ridge", Ridge(alpha=1.0, fit_intercept=False)),
                ]
            )
            model.fit(fit[F0_COLUMNS], fit["target_gap"])
            predictions["B4"] = (val["last_eligible_close"] + model.predict(val[F0_COLUMNS])).astype(float)
            actual = val["official_close"].to_numpy(dtype=float)
            expected_keys = {
                (row.symbol, row.trade_date.isoformat())
                for row in val[["symbol", "trade_date"]].itertuples(index=False)
            }
            baseline_keys = {
                baseline: {
                    (row.symbol, row.trade_date.isoformat())
                    for row, keep in zip(
                        val[["symbol", "trade_date"]].itertuples(index=False),
                        np.isfinite(predicted),
                        strict=True,
                    )
                    if keep
                }
                for baseline, predicted in predictions.items()
            }
            parity_checks.append(
                {
                    "fold": fold["fold"],
                    "symbol": symbol,
                    "expected_n": len(expected_keys),
                    "expected_key_sha256": _key_sha256(expected_keys),
                    "baseline_n": {name: len(keys) for name, keys in baseline_keys.items()},
                    "baseline_key_sha256": {name: _key_sha256(keys) for name, keys in baseline_keys.items()},
                    "all_equal": all(keys == expected_keys for keys in baseline_keys.values()),
                }
            )
            for baseline, predicted in predictions.items():
                mae = _mae(actual, predicted)
                b1_mae = _mae(actual, predictions["B1"])
                records.append(
                    {
                        "fold": fold["fold"],
                        "symbol": symbol,
                        "baseline": baseline,
                        "n": int(len(val)),
                        "mae_level": mae,
                        "rmse_level": _rmse(actual, predicted),
                        "mase": _mase(mae, mase_scale[symbol]),
                        "r2_level": _r2(actual, predicted),
                        "skill_vs_b1": _skill(mae, b1_mae),
                    }
                )

    metrics_by_baseline: dict[str, Any] = {}
    for baseline in ("B1", "B2", "B3", "B4"):
        metrics_by_baseline[baseline] = {}
        for symbol in ("KBANK", "ADVANC"):
            selected = [item for item in records if item["baseline"] == baseline and item["symbol"] == symbol]
            b1_selected = [item for item in records if item["baseline"] == "B1" and item["symbol"] == symbol]
            metrics_by_baseline[baseline][symbol] = {
                "fold_count": len({item["fold"] for item in selected}),
                "n": int(sum(item["n"] for item in selected)),
                "mean_fold_mae_level": float(np.mean([item["mae_level"] for item in selected])),
                "mean_fold_rmse_level": float(np.mean([item["rmse_level"] for item in selected])),
                "mean_fold_mase": float(np.mean([item["mase"] for item in selected])),
                "mean_fold_r2_level": float(np.mean([item["r2_level"] for item in selected])),
                "median_fold_skill_vs_b1": float(np.median([item["skill_vs_b1"] for item in selected])),
                "folds": selected,
            }
    b4_gate = all(metrics_by_baseline["B4"][symbol]["median_fold_skill_vs_b1"] > -0.10 for symbol in ("KBANK", "ADVANC"))
    parity_passed = len(parity_checks) == 8 and all(item["all_equal"] for item in parity_checks)
    previous_close_passed = (
        previous_close_proof["matched_rows"] == len(frame)
        and previous_close_proof["mismatch_count"] == 0
        and previous_close_proof["previous_date_strictly_before_current"]
    )
    foundation_gate = b4_gate and parity_passed and previous_close_passed
    header = _header(repo_root, sha256_file(paths.config_path), run_dir.name, "f8_baselines", created_at_utc(), _dataset_checksums(checksums))
    metrics_payload = {
        **header,
        "status": "PASS" if foundation_gate else "FAIL",
        "baseline_definitions": {
            "B1": {"formula": "last_eligible_close_t"},
            "B2": {"formula": "official_close on the previous daily-master trade date"},
            "B3": {"formula": "last_eligible_close_t + median(target_gap[t-20:t-1])"},
            "B4": {
                "formula": "last_eligible_close_t + Ridge(F0 -> target_gap_t)",
                "params": {"alpha": 1.0, "fit_intercept": False, "scaler": "RobustScaler"},
                "rationale": "A baseline-centered gap control must shrink toward gap=0 (B1); an unpenalized intercept would not shrink toward the primary baseline.",
            },
        },
        "baselines": metrics_by_baseline,
        "previous_close_proof": previous_close_proof,
        "sample_key_parity": {
            "status": "PASS" if parity_passed else "FAIL",
            "all_equal": parity_passed,
            "checks": parity_checks,
        },
        "sample_rows": int(len(frame)),
        "sample_symbol_day_counts": {symbol: int((frame["symbol"] == symbol).sum()) for symbol in ("KBANK", "ADVANC")},
        "mase_scale": mase_scale,
        "mase_scale_rows": mase_scale_rows,
        "mase_scale_source": "all 359 train target_gap rows before warm-up exclusion",
        "b4_gate": {"skill_greater_than_minus_0_10": b4_gate},
        "validation_values_accessed": False,
        "test_values_accessed": False,
    }
    metric_freeze = {
        **header,
        "status": "FROZEN" if foundation_gate else "NOT_FROZEN",
        "mase_scale": mase_scale,
        "mase_scale_rows": mase_scale_rows,
        "mase_scale_source": "all 359 train target_gap rows before warm-up exclusion; computed once and frozen",
        "metric_formulas": {
            "mae_level": "mean(abs(predicted_close - official_close))",
            "rmse_level": "sqrt(mean((predicted_close - official_close)^2))",
            "mase": "mae_level / mean(abs(target_gap)) on train",
            "r2_level": "1 - sum((official_close - predicted_close)^2) / sum((official_close - mean(official_close))^2)",
            "skill_vs_b1": "1 - mae_model / mae_B1 on the same keys",
        },
        "metric_roles": {
            "mae_level": "primary",
            "rmse_level": "secondary",
            "mase": "secondary",
            "r2_level": "diagnostic_only",
            "skill_vs_b1": "acceptance_decision",
        },
        "implementation_file": str(Path(__file__)),
        "implementation_sha256": sha256_file(Path(__file__)),
        "validation_values_accessed": False,
        "test_values_accessed": False,
    }
    atomic_write_json(run_dir / "baseline_metrics.json", metrics_payload)
    atomic_write_json(run_dir / "metric_freeze.json", metric_freeze)
    return {"overall_status": metrics_payload["status"], "run_dir": str(run_dir), "artifacts": [str(run_dir / "baseline_metrics.json"), str(run_dir / "metric_freeze.json")]}
