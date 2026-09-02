"""M9 dependent inference and deterministic development selection.

All statistics are computed from paired row losses.  Development resampling is
fold-local, preserving the 170/170/170 fold sizes; no model is refitted here.
"""

from __future__ import annotations

import math
from statistics import NormalDist
from typing import Any, Iterable, Mapping, Sequence

import numpy as np
import pandas as pd

from ..errors import ContractError

DEFAULT_REPLICATIONS = 10_000
DEFAULT_BLOCK_LENGTH = 22
MAX_ATTEMPT_MULTIPLIER = 2
PRACTICAL_R2 = 0.02
TIE_TOLERANCE = 1e-6


def _losses(scores: pd.DataFrame) -> tuple[np.ndarray, np.ndarray]:
    missing = [
        name for name in ("squared_error", "b0_squared_error") if name not in scores.columns
    ]
    if missing:
        raise ContractError(
            "inference score frame is missing paired row loss",
            first_bad_key=missing[0],
            expected=["squared_error", "b0_squared_error"],
            actual=sorted(str(name) for name in scores.columns),
        )
    candidate = scores["squared_error"].astype("float64").to_numpy()
    baseline = scores["b0_squared_error"].astype("float64").to_numpy()
    if (
        len(candidate) == 0
        or not np.isfinite(candidate).all()
        or not np.isfinite(baseline).all()
        or np.any(candidate < 0.0)
        or np.any(baseline < 0.0)
    ):
        raise ContractError(
            "inference requires finite non-negative paired row losses",
            first_bad_key="row_losses",
            expected="finite non-empty squared-loss arrays",
            actual=len(candidate),
        )
    return candidate, baseline


def r2_os(scores: pd.DataFrame) -> float | None:
    candidate, baseline = _losses(scores)
    denominator = float(baseline.sum())
    if denominator == 0.0:
        return None
    return float(1.0 - candidate.sum() / denominator)


def delta_rmse(scores: pd.DataFrame) -> float:
    candidate, baseline = _losses(scores)
    return float(math.sqrt(float(baseline.mean())) - math.sqrt(float(candidate.mean())))


def _stationary_draw(size: int, *, probability: float, rng: np.random.Generator) -> np.ndarray:
    if size < 1:
        raise ContractError(
            "stationary bootstrap received an empty sequence",
            first_bad_key="size",
            expected=">= 1",
            actual=size,
        )
    output = np.empty(size, dtype="int64")
    current = int(rng.integers(0, size))
    for position in range(size):
        if position == 0 or float(rng.random()) < probability:
            current = int(rng.integers(0, size))
        else:
            current = (current + 1) % size
        output[position] = current
    return output


def stationary_bootstrap_indices(
    fold_ids: Sequence[Any] | np.ndarray,
    *,
    replications: int = DEFAULT_REPLICATIONS,
    expected_block_length: int = DEFAULT_BLOCK_LENGTH,
    random_state: int,
) -> np.ndarray:
    """Return fold-local stationary-bootstrap indices in original row order."""
    folds = np.asarray(fold_ids, dtype=object)
    if replications < 1 or expected_block_length < 1:
        raise ContractError(
            "bootstrap replication and block counts must be positive",
            first_bad_key="bootstrap_policy",
            expected={"replications": ">=1", "expected_block_length": ">=1"},
            actual={"replications": replications, "expected_block_length": expected_block_length},
        )
    groups: list[np.ndarray] = []
    for value in dict.fromkeys(folds.tolist()):
        positions = np.flatnonzero(folds == value)
        if len(positions):
            groups.append(positions)
    if not groups or sum(len(group) for group in groups) != len(folds):
        raise ContractError(
            "bootstrap fold identities do not cover the score rows",
            first_bad_key="fold_id",
            expected=len(folds),
            actual=sum(len(group) for group in groups),
        )
    rng = np.random.default_rng(int(random_state))
    probability = 1.0 / float(expected_block_length)
    output = np.empty((replications, len(folds)), dtype="int64")
    for replication in range(replications):
        cursor = 0
        for positions in groups:
            local = _stationary_draw(len(positions), probability=probability, rng=rng)
            output[replication, cursor : cursor + len(positions)] = positions[local]
            cursor += len(positions)
    return output


def paired_bootstrap(
    scores: pd.DataFrame,
    *,
    replications: int = DEFAULT_REPLICATIONS,
    expected_block_length: int = DEFAULT_BLOCK_LENGTH,
    random_state: int,
    fold_local: bool = True,
) -> dict[str, Any]:
    """Bootstrap paired R2_OS and RMSE improvement from row losses."""
    if replications < 1 or expected_block_length < 1:
        raise ContractError(
            "bootstrap replication and block counts must be positive",
            first_bad_key="bootstrap_policy",
            expected={"replications": ">=1", "expected_block_length": ">=1"},
            actual={
                "replications": replications,
                "expected_block_length": expected_block_length,
            },
        )
    candidate, baseline = _losses(scores)
    if fold_local:
        if "fold_id" not in scores.columns:
            raise ContractError(
                "development bootstrap requires fold identity",
                first_bad_key="fold_id",
                expected="one of F1/F2/F3 per row",
                actual="missing",
            )
        fold_ids = scores["fold_id"].astype(str).to_numpy(dtype=object)
    else:
        fold_ids = np.repeat(np.array(["ALL"], dtype=object), len(scores))

    observed_denominator = float(baseline.sum())
    if observed_denominator == 0.0:
        return {
            "status": "INCONCLUSIVE_DENOM_ZERO",
            "method": "paired_stationary_bootstrap",
            "replications": int(replications),
            "valid_replications": 0,
            "attempts": 0,
            "expected_block_length": int(expected_block_length),
            "restart_probability": 1.0 / float(expected_block_length),
            "fold_local": bool(fold_local),
            "random_state": int(random_state),
            "r2_os": {"point": None, "ci95": [None, None]},
            "delta_rmse": {
                "point": delta_rmse(scores),
                "ci95": [None, None],
            },
        }

    rng = np.random.default_rng(int(random_state))
    probability = 1.0 / float(expected_block_length)
    groups = [np.flatnonzero(fold_ids == value) for value in dict.fromkeys(fold_ids.tolist())]
    r2_draws: list[float] = []
    rmse_draws: list[float] = []
    attempts = 0
    max_attempts = int(replications) * MAX_ATTEMPT_MULTIPLIER
    while len(r2_draws) < int(replications) and attempts < max_attempts:
        attempts += 1
        parts = [
            positions[_stationary_draw(len(positions), probability=probability, rng=rng)]
            for positions in groups
        ]
        draw = np.concatenate(parts)
        denominator = float(baseline[draw].sum())
        if denominator == 0.0:
            continue
        r2_draws.append(float(1.0 - candidate[draw].sum() / denominator))
        rmse_draws.append(
            float(
                math.sqrt(float(baseline[draw].mean()))
                - math.sqrt(float(candidate[draw].mean()))
            )
        )
    if len(r2_draws) != int(replications):
        raise ContractError(
            "bootstrap could not produce the required valid replications",
            first_bad_key="valid_replications",
            expected=int(replications),
            actual=len(r2_draws),
        )
    r2_array = np.asarray(r2_draws, dtype="float64")
    rmse_array = np.asarray(rmse_draws, dtype="float64")
    point_r2 = r2_os(scores)
    if point_r2 is None:
        raise ContractError(
            "observed B0 loss denominator is zero",
            first_bad_key="b0_squared_error",
            expected="> 0",
            actual=0.0,
        )
    return {
        "status": "OK",
        "method": "paired_stationary_bootstrap",
        "replications": int(replications),
        "valid_replications": len(r2_draws),
        "attempts": attempts,
        "expected_block_length": int(expected_block_length),
        "restart_probability": probability,
        "fold_local": bool(fold_local),
        "random_state": int(random_state),
        "r2_os": {
            "point": float(point_r2),
            "ci95": [float(value) for value in np.quantile(r2_array, [0.025, 0.975])],
        },
        "delta_rmse": {
            "point": delta_rmse(scores),
            "ci95": [float(value) for value in np.quantile(rmse_array, [0.025, 0.975])],
        },
    }


def fold_r2_os(scores: pd.DataFrame) -> dict[str, float | None]:
    if "fold_id" not in scores.columns:
        raise ContractError(
            "fold stability needs fold identity",
            first_bad_key="fold_id",
            expected="fold_id column",
            actual="missing",
        )
    return {
        str(fold_id): r2_os(group)
        for fold_id, group in scores.groupby(scores["fold_id"].astype(str), sort=True)
    }


def development_decision(
    scores: pd.DataFrame, *, bootstrap: Mapping[str, Any]
) -> dict[str, Any]:
    """Apply all four pre-registered development eligibility conditions."""
    pooled = r2_os(scores)
    folds = fold_r2_os(scores)
    if set(folds) != {"F1", "F2", "F3"}:
        raise ContractError(
            "development decision requires the three registered folds",
            first_bad_key="fold_id",
            expected=["F1", "F2", "F3"],
            actual=sorted(folds),
        )
    finite_folds = {name: value for name, value in folds.items() if value is not None}
    positive_folds = sum(float(value) > 0.0 for value in finite_folds.values())
    if finite_folds:
        best_fold = max(finite_folds, key=lambda name: (float(finite_folds[name]), name))
        leave_best = r2_os(scores.loc[scores["fold_id"].astype(str).ne(best_fold)])
    else:
        best_fold = None
        leave_best = None
    lower_value = dict(bootstrap["r2_os"])["ci95"][0]
    lower = None if lower_value is None else float(lower_value)
    checks = {
        "pooled_r2_at_least_0_02": pooled is not None and pooled >= PRACTICAL_R2,
        "bootstrap_lower_above_zero": lower is not None and lower > 0.0,
        "positive_in_at_least_two_folds": positive_folds >= 2,
        "leave_best_fold_out_positive": leave_best is not None and leave_best > 0.0,
    }
    if all(checks.values()):
        status = "DEV_ELIGIBLE"
    elif pooled is None or (pooled is not None and pooled > 0.0):
        status = "INCONCLUSIVE"
    else:
        status = "NOT_SUPPORTED"
    return {
        "status": status,
        "checks": checks,
        "pooled_r2_os": pooled,
        "fold_r2_os": folds,
        "positive_folds": positive_folds,
        "best_fold": best_fold,
        "leave_best_fold_out_r2_os": leave_best,
        "bootstrap_lower_r2_os": lower,
    }


def select_champion(results: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    """Rank eligible candidates by RMSE, then fixed ladder order/config ID."""
    eligible = [dict(row) for row in results if str(row.get("status")) == "DEV_ELIGIBLE"]
    if not eligible:
        return {
            "config_id": "C00",
            "algorithm": "B0_RW",
            "status": "FALLBACK_NO_ELIGIBLE_CANDIDATE",
        }
    best_rmse = min(float(row["rmse_raw"]) for row in eligible)
    tied = [row for row in eligible if float(row["rmse_raw"]) - best_rmse <= TIE_TOLERANCE]
    order = {config_id: index for index, config_id in enumerate([f"C{n:02d}" for n in range(20)])}
    return min(tied, key=lambda row: (order.get(str(row["config_id"]), 10_000), str(row["config_id"])))


def dm_hln(scores: pd.DataFrame, *, horizon: int = 1) -> dict[str, Any]:
    """One-sided DM diagnostic with Newey-West/Bartlett and HLN correction."""
    candidate, baseline = _losses(scores)
    differential = baseline - candidate  # positive means candidate is better
    n = len(differential)
    if n <= horizon:
        raise ContractError(
            "DM-HLN needs more rows than its forecast horizon",
            first_bad_key="n",
            expected=f"> {horizon}",
            actual=n,
        )
    lag = int(math.floor(4.0 * (n / 100.0) ** (2.0 / 9.0)))
    centred = differential - float(differential.mean())
    gamma0 = float(np.dot(centred, centred) / n)
    long_run = gamma0
    for offset in range(1, lag + 1):
        covariance = float(np.dot(centred[offset:], centred[:-offset]) / n)
        weight = 1.0 - offset / float(lag + 1)
        long_run += 2.0 * weight * covariance
    if long_run <= 0.0:
        return {
            "status": "INCONCLUSIVE_ZERO_VARIANCE",
            "n": n,
            "hac_lag": lag,
            "statistic": None,
            "p_value_one_sided": None,
        }
    statistic = float(differential.mean()) / math.sqrt(long_run / n)
    correction = math.sqrt((n + 1 - 2 * horizon + horizon * (horizon - 1) / n) / n)
    corrected = statistic * correction
    p_value = 1.0 - NormalDist().cdf(corrected)
    return {
        "status": "OK",
        "n": n,
        "horizon": int(horizon),
        "hac_lag": lag,
        "mean_loss_advantage": float(differential.mean()),
        "statistic": corrected,
        "p_value_one_sided": float(p_value),
    }


def holm_adjust(p_values: Mapping[str, float]) -> dict[str, float]:
    """Holm step-down adjusted p-values, keyed like the input mapping."""
    ordered = sorted((float(value), str(name)) for name, value in p_values.items())
    count = len(ordered)
    adjusted: dict[str, float] = {}
    running = 0.0
    for index, (value, name) in enumerate(ordered):
        running = max(running, min(1.0, (count - index) * value))
        adjusted[name] = running
    return {str(name): adjusted[str(name)] for name in p_values}
