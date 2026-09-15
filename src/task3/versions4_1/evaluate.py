"""Metrics and pre-registered GO/STOP decision for the v4.1 PoC."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Sequence

import numpy as np

from src.task3.versions4.pipeline.m2.evaluate import paired_block_bootstrap

from .config import DecisionRule


CLASSIFIERS = ("MULTINOMIAL_LOGIT", "ORDINAL_LOGIT")


@dataclass(frozen=True)
class Prediction:
    symbol: str
    day: object
    fold: str
    block_id: str
    model: str
    origin: float
    price_true: float
    price_hat_raw: float
    price_hat_2dp: float
    true_tick: int
    tick_hat: float
    tick_hat_rounded: int
    k: int
    bucket_true: int | None = None
    bucket_hat: int | None = None
    ranked_probability_score: float | None = None
    probabilities: str | None = None

    @property
    def error(self) -> float:
        return self.price_hat_2dp - self.price_true


def _basic(items: Sequence[Prediction]) -> dict[str, Any]:
    if not items:
        return {"n": 0}
    errors = np.asarray([item.error for item in items], dtype=float)
    absolute = np.abs(errors)
    tick_error = np.asarray([item.tick_hat - item.true_tick for item in items], dtype=float)
    rounded = np.asarray([item.tick_hat_rounded for item in items], dtype=int)
    true = np.asarray([item.true_tick for item in items], dtype=int)
    out = {
        "n": len(items),
        "rmse": float(np.sqrt(np.mean(errors ** 2))),
        "mae": float(np.mean(absolute)),
        "p95_ae": float(np.percentile(absolute, 95)),
        "bias": float(np.mean(errors)),
        "tick_mae": float(np.mean(np.abs(tick_error))),
        "exact_tick_accuracy": float(np.mean(rounded == true)),
        "within_1_tick_accuracy": float(np.mean(np.abs(rounded - true) <= 1)),
    }
    tail = [item for item in items if abs(item.true_tick) > item.k]
    out["tail"] = {
        "n": len(tail),
        "tick_mae": (None if not tail else float(np.mean([
            abs(item.tick_hat - item.true_tick) for item in tail]))),
        "mae": (None if not tail else float(np.mean([abs(item.error) for item in tail]))),
    }
    rps = [item.ranked_probability_score for item in items
           if item.ranked_probability_score is not None]
    if rps:
        out["ranked_probability_score"] = float(np.mean(rps))
        out["bucket_accuracy"] = float(np.mean([
            item.bucket_hat == item.bucket_true for item in items]))
    return out


def score(predictions: dict[str, list[Prediction]], rule: DecisionRule,
          block_length: int) -> dict[str, Any]:
    reference_days = [item.day for item in predictions["B0"]]
    for model, items in predictions.items():
        if [item.day for item in items] != reference_days:
            raise ValueError(f"common-population failure for {model}")

    output: dict[str, Any] = {"population": len(reference_days), "models": {}}
    for model, items in predictions.items():
        entry = _basic(items)
        entry["by_fold"] = {
            fold: _basic([item for item in items if item.fold == fold])
            for fold in sorted({item.fold for item in items})
        }
        output["models"][model] = entry

    ridge = output["models"]["RIDGE"]
    b0 = output["models"]["B0"]
    for model in CLASSIFIERS:
        candidate = output["models"][model]
        items = predictions[model]
        ridge_items = predictions["RIDGE"]
        bootstrap = paired_block_bootstrap(
            [item.error ** 2 for item in items],
            [item.error ** 2 for item in ridge_items],
            block_length,
            rule.bootstrap_replicates,
            rule.bootstrap_seed,
        )
        fold_deltas = {
            fold: candidate["by_fold"][fold]["rmse"] - ridge["by_fold"][fold]["rmse"]
            for fold in candidate["by_fold"]
        }
        fold_wins = sum(delta < 0.0 for delta in fold_deltas.values())
        candidate_tail = candidate["tail"]["tick_mae"]
        ridge_tail = ridge["tail"]["tick_mae"]
        tail_delta = (None if candidate_tail is None or ridge_tail is None
                      else candidate_tail - ridge_tail)
        tail_evidence_available = candidate_tail is not None and ridge_tail is not None
        checks = {
            "beats_B0_RMSE": candidate["rmse"] < b0["rmse"],
            "beats_RIDGE_RMSE": candidate["rmse"] < ridge["rmse"],
            "fold_wins": fold_wins >= rule.fold_wins_required,
            "no_material_fold_regression": max(fold_deltas.values(), default=math.inf)
            <= rule.maximum_fold_regression_thb,
            "MAE_non_inferior": candidate["mae"] - ridge["mae"]
            <= rule.mae_non_inferiority_thb,
            "tail_tick_MAE_non_inferior": (not tail_evidence_available)
            or tail_delta <= rule.tail_tick_mae_non_inferiority,
            "bootstrap_CI_below_zero": bootstrap["ci_high"] is not None
            and bootstrap["ci_high"] < 0.0,
            "same_coverage": len(items) == len(ridge_items) == len(predictions["B0"]),
        }
        output["models"][model]["vs_RIDGE"] = {
            "rmse_delta": candidate["rmse"] - ridge["rmse"],
            "mae_delta": candidate["mae"] - ridge["mae"],
            "tail_tick_mae_delta": tail_delta,
            "tail_evidence": ("AVAILABLE" if tail_evidence_available
                              else "NO_VALIDATION_TAIL_ROWS"),
            "fold_rmse_deltas": fold_deltas,
            "fold_wins": fold_wins,
            "paired_squared_loss_bootstrap": bootstrap,
            "checks": checks,
            "decision": "GO" if all(checks.values()) else "STOP",
        }
    output["decision"] = (
        "GO" if any(output["models"][name]["vs_RIDGE"]["decision"] == "GO"
                    for name in CLASSIFIERS) else "STOP"
    )
    return output


def ranked_probability_score(probabilities: np.ndarray, codes: Sequence[int],
                             truth_code: int) -> float:
    cdf = np.cumsum(probabilities)[:-1]
    truth = np.asarray([1.0 if truth_code <= code else 0.0 for code in codes[:-1]])
    return float(np.mean((cdf - truth) ** 2))
