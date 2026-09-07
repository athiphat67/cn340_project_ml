"""Metrics, slices and uncertainty (protocol §9, D08).

Two rules decide every number here. Daily OOF errors are pooled per symbol and
the metric is computed once on the pool — fold RMSEs are never averaged. And
every spec is scored on the same population: a day that any spec cannot predict
leaves the population of all of them at the same time (S25), so the paired
comparisons and the skill denominators line up.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Sequence

import numpy as np


@dataclass(frozen=True)
class Prediction:
    symbol: str
    day: object
    fold: str
    block_id: str
    spec: str
    feature_set: str
    origin: float
    y_true: float
    gap_hat: float
    price_hat_raw: float
    price_hat_2dp: float
    price_true: float
    seed_spread: float | None = None

    @property
    def error_2dp(self) -> float:
        return self.price_hat_2dp - self.price_true

    @property
    def error_raw(self) -> float:
        return self.price_hat_raw - self.price_true


def round_half_even(value: float, decimals: int = 2) -> float:
    """S25 — IEEE-754 half-to-even, the behaviour of ``numpy.round``."""
    return float(np.round(value, decimals))


def metrics(errors: Sequence[float], raw_errors: Sequence[float] | None = None) -> dict[str, Any]:
    if not errors:
        return {"n": 0}
    array = np.asarray(errors, dtype=float)
    absolute = np.abs(array)
    out = {
        "n": int(array.size),
        "rmse": float(np.sqrt((array ** 2).mean())),
        "mae": float(absolute.mean()),
        "median_ae": float(np.median(absolute)),
        "bias": float(array.mean()),
        "p90_ae": float(np.percentile(absolute, 90)),
        "p95_ae": float(np.percentile(absolute, 95)),
    }
    if raw_errors is not None and len(raw_errors):
        raw = np.asarray(raw_errors, dtype=float)
        out["rmse_raw"] = float(np.sqrt((raw ** 2).mean()))
        out["mae_raw"] = float(np.abs(raw).mean())
    return out


def skill(candidate: Sequence[float], baseline: Sequence[float]) -> dict[str, Any]:
    """Squared- and absolute-error skill against B0 on the same days (§9)."""
    cand, base = np.asarray(candidate, dtype=float), np.asarray(baseline, dtype=float)
    sse_base, sae_base = float((base ** 2).sum()), float(np.abs(base).sum())
    return {
        "squared_error_skill": (None if sse_base == 0.0
                                else 1.0 - float((cand ** 2).sum()) / sse_base),
        "absolute_error_skill": (None if sae_base == 0.0
                                 else 1.0 - float(np.abs(cand).sum()) / sae_base),
    }


def paired_block_bootstrap(loss_candidate: Sequence[float], loss_baseline: Sequence[float],
                           block_length: int, replicates: int, seed: int) -> dict[str, Any]:
    """Percentile CI of the mean paired loss difference, resampling whole blocks.

    The block length is the fit-block length (S25): the model is frozen for a
    whole block, so errors are dependent inside one by construction.
    """
    difference = np.asarray(loss_candidate, dtype=float) - np.asarray(loss_baseline, dtype=float)
    n = difference.size
    if n == 0:
        return {"mean_difference": None, "ci_low": None, "ci_high": None, "replicates": 0}
    starts = np.arange(0, n, block_length)
    blocks = [difference[start:start + block_length] for start in starts]
    rng = np.random.default_rng(seed)
    draws = np.empty(replicates, dtype=float)
    for index in range(replicates):
        picked = rng.integers(0, len(blocks), size=len(blocks))
        draws[index] = float(np.concatenate([blocks[choice] for choice in picked]).mean())
    return {
        "mean_difference": float(difference.mean()),
        "ci_low": float(np.percentile(draws, 2.5)),
        "ci_high": float(np.percentile(draws, 97.5)),
        "replicates": replicates,
        "block_length": block_length,
        "seed": seed,
        "interpretation": "development evidence that has passed through model selection, "
                          "not an untouched-test confirmation",
    }


def score_symbol(predictions: dict[str, list[Prediction]], evaluation: dict[str, Any],
                 block_length: int) -> dict[str, Any]:
    """Every metric for one symbol, on the population the specs share."""
    specs = sorted(predictions)
    baseline = predictions["B0_RW"]
    keys = [(item.day, item.spec) for item in baseline]
    assert len(keys) == len(set(keys)), "OOF keys are not unique (L-D08)"

    out: dict[str, Any] = {"population": len(baseline), "specs": {}}
    base_errors = [item.error_2dp for item in baseline]
    for spec in specs:
        items = predictions[spec]
        errors = [item.error_2dp for item in items]
        raw = [item.error_raw for item in items]
        entry: dict[str, Any] = {"pooled": metrics(errors, raw), **skill(errors, base_errors)}

        entry["by_fold"] = {}
        for fold in sorted({item.fold for item in items}):
            fold_errors = [item.error_2dp for item in items if item.fold == fold]
            entry["by_fold"][fold] = metrics(fold_errors)
        entry["leave_one_fold_out"] = {
            fold: metrics([item.error_2dp for item in items if item.fold != fold])
            for fold in sorted({item.fold for item in items})
        }
        entry["slices"] = {
            "gap_zero": metrics([item.error_2dp for item in items if item.y_true == 0.0]),
            "gap_moved": metrics([item.error_2dp for item in items if item.y_true != 0.0]),
        }
        entry["by_year"] = {
            str(year): metrics([item.error_2dp for item in items if item.day.year == year])
            for year in sorted({item.day.year for item in items})
        }
        spreads = [item.seed_spread for item in items if item.seed_spread is not None]
        if spreads:
            entry["seed_spread_mean"] = float(np.mean(spreads))
        if spec != "B0_RW":
            entry["vs_B0_squared_loss"] = paired_block_bootstrap(
                [error ** 2 for error in errors], [error ** 2 for error in base_errors],
                block_length, int(evaluation["uncertainty"]["replicates"]),
                int(evaluation["uncertainty"]["seed"]))
        if "B1_DRIFT" in predictions and spec != "B1_DRIFT":
            drift_errors = [item.error_2dp for item in predictions["B1_DRIFT"]]
            entry["vs_B1_squared_loss"] = paired_block_bootstrap(
                [error ** 2 for error in errors], [error ** 2 for error in drift_errors],
                block_length, int(evaluation["uncertainty"]["replicates"]),
                int(evaluation["uncertainty"]["seed"]))
        out["specs"][spec] = entry
    out["ranking"] = rank(out["specs"], evaluation)
    return out


def rank(scores: dict[str, Any], evaluation: dict[str, Any]) -> dict[str, Any]:
    """Apply the pinned eligibility and tie-break rules (D08)."""
    drift = scores.get("B1_DRIFT", {}).get("pooled", {}).get("rmse")
    eligible = [
        spec for spec, entry in scores.items()
        if spec not in ("B0_RW", "B1_DRIFT")
        and drift is not None and entry["pooled"].get("rmse", math.inf) < drift
    ]
    order = ["B0_RW", "B1_DRIFT", "B2_OLS_F0", "RIDGE", "ET_ENS5"]
    ranked = sorted(
        eligible,
        key=lambda spec: (round(scores[spec]["pooled"]["rmse"], 12),
                          round(scores[spec]["pooled"]["mae"], 12),
                          order.index(spec) if spec in order else len(order)),
    )
    tolerance = float(evaluation["mae_non_inferiority_tolerance"]["value"])
    best_mae = min((scores[spec]["pooled"]["mae"] for spec in eligible), default=None)
    winner = ranked[0] if ranked else None
    return {
        "eligibility_rule": evaluation["eligibility"],
        "eligible": ranked,
        "winner": winner,
        "no_candidate_passed": winner is None,
        "mae_tradeoff": (winner is not None and best_mae is not None
                         and scores[winner]["pooled"]["mae"] - best_mae > tolerance),
    }
