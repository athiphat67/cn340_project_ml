"""M8 point estimates for Task 3 v3 (protocol section 8)."""

from __future__ import annotations

import math
from typing import Any, Mapping

import numpy as np
import pandas as pd

from ..errors import ContractError
from ..schemas import SCORE_FRAME

STATUS_OK = "OK"
NA_EMPTY = "NA_EMPTY"
NA_DENOM_ZERO = "NA_DENOM_ZERO"
NA_CONSTANT = "NA_CONSTANT"


def _values(frame: pd.DataFrame, column: str) -> np.ndarray:
    return frame[column].astype("float64").to_numpy()


def _rmse(values: np.ndarray) -> float:
    return float(math.sqrt(float(np.mean(np.square(values)))))


def _r2_os(frame: pd.DataFrame) -> tuple[float | None, str]:
    error = _values(frame, "error")
    b0_error = _values(frame, "P") - _values(frame, "P_hat_B0")
    denominator = float(np.sum(np.square(b0_error)))
    if denominator == 0.0:
        return None, NA_DENOM_ZERO
    return float(1.0 - float(np.sum(np.square(error))) / denominator), STATUS_OK


def base_metrics(scores: pd.DataFrame) -> dict[str, Any]:
    """Return the five mandatory metrics for one whole population or slice."""
    SCORE_FRAME.validate(scores)
    if scores.empty:
        return {
            "n": 0,
            "status": NA_EMPTY,
            "rmse_raw": None,
            "mae": None,
            "bias": None,
            "r2_os": None,
            "r2_os_status": NA_EMPTY,
        }
    _assert_error_definition(scores)
    error = _values(scores, "error")
    r2_os, r2_status = _r2_os(scores)
    return {
        "n": int(len(scores)),
        "status": STATUS_OK,
        "rmse_raw": _rmse(error),
        "mae": float(np.mean(np.abs(error))),
        "bias": float(np.mean(error)),
        "r2_os": r2_os,
        "r2_os_status": r2_status,
    }


def _identity(scores: pd.DataFrame) -> dict[str, str]:
    columns = ["symbol", "config_id", "model_variant", "run_id"]
    identities = scores.loc[:, columns].drop_duplicates()
    if len(identities) != 1:
        raise ContractError(
            "metric panel requires one score identity",
            first_bad_key="score_identity",
            expected=1,
            actual=int(len(identities)),
        )
    return {name: str(identities.iloc[0][name]) for name in columns}


def _assert_error_definition(scores: pd.DataFrame) -> None:
    expected = _values(scores, "P") - _values(scores, "P_hat_raw")
    actual = _values(scores, "error")
    if not np.array_equal(actual, expected):
        mismatch = int(np.flatnonzero(actual != expected)[0])
        row = scores.iloc[mismatch]
        raise ContractError(
            "stored score error is not P - P_hat_raw",
            first_bad_key=[str(row["symbol"]), str(row["trade_date"])],
            expected=float(expected[mismatch]),
            actual=float(actual[mismatch]),
        )
    b0_error = _values(scores, "P") - _values(scores, "P_hat_B0")
    expected_losses = {
        "squared_error": np.square(expected),
        "absolute_error": np.abs(expected),
        "b0_squared_error": np.square(b0_error),
        "loss_diff_B0": np.square(expected) - np.square(b0_error),
    }
    for column, wanted in expected_losses.items():
        found = _values(scores, column)
        if not np.array_equal(found, wanted):
            mismatch = int(np.flatnonzero(found != wanted)[0])
            row = scores.iloc[mismatch]
            raise ContractError(
                "stored row loss does not match its paired score definition",
                first_bad_key=[str(row["symbol"]), str(row["trade_date"]), column],
                expected=float(wanted[mismatch]),
                actual=float(found[mismatch]),
            )


def _magnitude(error: np.ndarray) -> dict[str, float]:
    absolute = np.abs(error)
    return {
        "rmse_raw": _rmse(error),
        "mae": float(np.mean(absolute)),
        "median_absolute_error": float(np.quantile(absolute, 0.50, method="linear")),
        "bias": float(np.mean(error)),
        "p90_absolute_error": float(np.quantile(absolute, 0.90, method="linear")),
        "p95_absolute_error": float(np.quantile(absolute, 0.95, method="linear")),
        "max_absolute_error": float(np.max(absolute)),
    }


def _tick_diagnostics(scores: pd.DataFrame, error: np.ndarray) -> dict[str, Any]:
    actual = _values(scores, "P")
    snapped = _values(scores, "P_hat_snap")
    tick = _values(scores, "tick")
    snap_error = actual - snapped
    absolute_snap = np.abs(snap_error)
    normalized = error / tick
    by_tick: dict[str, Any] = {}
    for value in sorted(set(tick.tolist())):
        selected = tick == value
        by_tick[f"TICK_{value:.2f}"] = {
            "n": int(np.sum(selected)),
            "rmse_ticks": _rmse(normalized[selected]),
            "mae_ticks": float(np.mean(np.abs(normalized[selected]))),
        }
    return {
        "rmse_snap": _rmse(snap_error),
        "rmse_ticks": _rmse(normalized),
        "mae_ticks": float(np.mean(np.abs(normalized))),
        "exact_tick_accuracy": float(np.mean(absolute_snap == 0.0)),
        "within_one_tick_accuracy": float(np.mean(absolute_snap <= tick)),
        "within_two_ticks_accuracy": float(np.mean(absolute_snap <= 2.0 * tick)),
        "by_tick_band": by_tick,
    }


def _association(scores: pd.DataFrame) -> dict[str, Any]:
    predicted = _values(scores, "P_hat_raw") - _values(scores, "L")
    actual = _values(scores, "y")
    if np.ptp(predicted) == 0.0 or np.ptp(actual) == 0.0:
        return {
            "n": int(len(scores)),
            "status": NA_CONSTANT,
            "pearson": None,
            "spearman": None,
        }
    pearson = float(np.corrcoef(predicted, actual)[0, 1])
    predicted_rank = pd.Series(predicted).rank(method="average").to_numpy()
    actual_rank = pd.Series(actual).rank(method="average").to_numpy()
    spearman = float(np.corrcoef(predicted_rank, actual_rank)[0, 1])
    return {
        "n": int(len(scores)),
        "status": STATUS_OK,
        "pearson": pearson,
        "spearman": spearman,
    }


def _direction(scores: pd.DataFrame) -> dict[str, Any]:
    tick = _values(scores, "tick")
    threshold = tick / 2.0
    actual_gap = _values(scores, "y")
    predicted_gap = _values(scores, "P_hat_raw") - _values(scores, "L")

    def classify(values: np.ndarray) -> np.ndarray:
        return np.where(values > threshold, 1, np.where(values < -threshold, -1, 0))

    actual = classify(actual_gap)
    predicted = classify(predicted_gap)
    labels = (-1, 0, 1)
    confusion = {
        str(left): {
            str(right): int(np.sum((actual == left) & (predicted == right)))
            for right in labels
        }
        for left in labels
    }
    nonflat = actual != 0
    return {
        "three_class_accuracy": float(np.mean(actual == predicted)),
        "confusion_matrix": confusion,
        "actual_flat_rate": float(np.mean(actual == 0)),
        "two_class_nonflat_n": int(np.sum(nonflat)),
        "two_class_accuracy": (
            float(np.mean(actual[nonflat] == predicted[nonflat]))
            if np.any(nonflat)
            else None
        ),
    }


def metric_panel(
    scores: pd.DataFrame,
    *,
    expected_rows: int = 510,
    s1_eligible_rows: int = 1121,
    s1_label_covered_rows: int = 1124,
    imputation_rates: Mapping[str, float] | None = None,
    peer_xd_proxy_rows: int | None = None,
) -> dict[str, Any]:
    """Compute the pre-registered M8 point-estimate panel for one OOF run."""
    SCORE_FRAME.validate(scores)
    identity = _identity(scores)
    if len(scores) != int(expected_rows):
        raise ContractError(
            "metric panel received the wrong OOF population",
            first_bad_key=identity["symbol"],
            expected=int(expected_rows),
            actual=int(len(scores)),
        )
    _assert_error_definition(scores)
    error = _values(scores, "error")
    r2_os, r2_status = _r2_os(scores)
    fallback = scores["fallback_flag"].astype(str)
    rates = {str(key): float(value) for key, value in (imputation_rates or {}).items()}
    operational = {
        "prediction_coverage": float(len(scores) / expected_rows),
        "fallback_rate": float(fallback.ne("").mean()),
        "fallback_rw_rate": float(fallback.eq("FALLBACK_RW").mean()),
        "fallback_previous_close_rate": float(
            fallback.eq("FALLBACK_PREVCLOSE").mean()
        ),
        "xd_unknown_coverage": (
            float(scores["XD_UNKNOWN"].astype(bool).mean())
            if "XD_UNKNOWN" in scores.columns
            else None
        ),
        "imputation_rates_by_split": {"S1_GOLD_DEV": rates},
        "imputation_over_20pct": sorted(
            key for key, value in rates.items() if value > 0.20
        ),
        "peer_xd_proxy_rows": peer_xd_proxy_rows,
    }
    return {
        "identity": identity,
        "population": {
            "n": int(len(scores)),
            "expected_oof_rows": int(expected_rows),
            "s1_eligible_rows": int(s1_eligible_rows),
            "s1_label_covered_rows": int(s1_label_covered_rows),
            "oof_window_coverage": float(len(scores) / s1_eligible_rows),
            "label_lineage_coverage": float(len(scores) / s1_label_covered_rows),
        },
        "magnitude": _magnitude(error),
        "relative_skill": {"r2_os": r2_os, "status": r2_status},
        "percentage": {
            "mape": float(np.mean(np.abs(error / _values(scores, "P"))) * 100.0)
        },
        "tick_diagnostics": _tick_diagnostics(scores, error),
        "gap_association": _association(scores),
        "direction": _direction(scores),
        "operational_quality": operational,
    }
