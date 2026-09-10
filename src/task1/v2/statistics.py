"""Metrics and dependence-aware statistical diagnostics for Task 1 V2."""

from __future__ import annotations

from collections.abc import Callable

import numpy as np
import pandas as pd
from sklearn.metrics import (
    accuracy_score,
    balanced_accuracy_score,
    brier_score_loss,
    f1_score,
    log_loss,
    matthews_corrcoef,
    precision_score,
    recall_score,
    roc_auc_score,
)


def classification_metrics(
    target: np.ndarray | pd.Series,
    probability_odd: np.ndarray | pd.Series,
    *,
    threshold: float | np.ndarray | pd.Series,
) -> dict[str, float]:
    y = np.asarray(target, dtype=int)
    probability = np.clip(np.asarray(probability_odd, dtype=float), 1e-9, 1 - 1e-9)
    prediction = (probability >= np.asarray(threshold, dtype=float)).astype(int)
    return {
        "accuracy": float(accuracy_score(y, prediction)),
        "balanced_accuracy": float(balanced_accuracy_score(y, prediction)),
        "f1": float(f1_score(y, prediction, zero_division=0)),
        "precision": float(precision_score(y, prediction, zero_division=0)),
        "recall": float(recall_score(y, prediction, zero_division=0)),
        "mcc": float(matthews_corrcoef(y, prediction)),
        "roc_auc": float(roc_auc_score(y, probability)),
        "log_loss": float(log_loss(y, probability, labels=[0, 1])),
        "brier_score": float(brier_score_loss(y, probability)),
    }


def holm_adjust(p_values: np.ndarray) -> np.ndarray:
    """Holm step-down family-wise error correction."""

    values = np.asarray(p_values, dtype=float)
    order = np.argsort(values)
    adjusted = np.empty_like(values)
    running = 0.0
    total = len(values)
    for rank, index in enumerate(order):
        candidate = min(1.0, (total - rank) * values[index])
        running = max(running, candidate)
        adjusted[index] = running
    return adjusted


def _sample_moving_blocks(
    length: int, block_rows: int, rng: np.random.Generator
) -> np.ndarray:
    blocks_needed = int(np.ceil(length / block_rows))
    starts = rng.integers(0, length, size=blocks_needed)
    indices = np.concatenate(
        [(start + np.arange(block_rows)) % length for start in starts]
    )
    return indices[:length]


def moving_block_bootstrap_difference(
    target: np.ndarray,
    candidate_probability: np.ndarray,
    baseline_probability: np.ndarray,
    *,
    candidate_threshold: float | np.ndarray,
    baseline_threshold: float | np.ndarray,
    metric: str,
    repeats: int,
    block_rows: int,
    random_seed: int,
) -> dict[str, float]:
    """Paired OOF delta, block-bootstrap CI, and block-randomization p-value."""

    y = np.asarray(target, dtype=int)
    candidate = np.asarray(candidate_probability, dtype=float)
    baseline = np.asarray(baseline_probability, dtype=float)
    if not (len(y) == len(candidate) == len(baseline)):
        raise ValueError("Paired bootstrap inputs must have equal lengths")
    if metric not in {"balanced_accuracy", "accuracy"}:
        raise ValueError(f"Unsupported bootstrap metric: {metric}")

    scorer: Callable[[np.ndarray, np.ndarray], float]
    scorer = balanced_accuracy_score if metric == "balanced_accuracy" else accuracy_score
    candidate_prediction = (
        candidate >= np.asarray(candidate_threshold, dtype=float)
    ).astype(int)
    baseline_prediction = (
        baseline >= np.asarray(baseline_threshold, dtype=float)
    ).astype(int)
    observed = float(
        scorer(y, candidate_prediction) - scorer(y, baseline_prediction)
    )
    rng = np.random.default_rng(random_seed)
    differences = np.empty(repeats, dtype=float)
    for repeat in range(repeats):
        indices = _sample_moving_blocks(len(y), block_rows, rng)
        differences[repeat] = scorer(
            y[indices], candidate_prediction[indices]
        ) - scorer(y[indices], baseline_prediction[indices])

    # Under the null that the two methods are exchangeable, swap their paired
    # predictions in contiguous blocks. This preserves local time dependence
    # while generating a null distribution centered on no method advantage.
    randomization_rng = np.random.default_rng(random_seed + 1_000_003)
    null_differences = np.empty(repeats, dtype=float)
    block_starts = list(range(0, len(y), block_rows))
    for repeat in range(repeats):
        candidate_null = candidate_prediction.copy()
        baseline_null = baseline_prediction.copy()
        for start in block_starts:
            end = min(len(y), start + block_rows)
            if randomization_rng.random() < 0.5:
                candidate_null[start:end] = baseline_prediction[start:end]
                baseline_null[start:end] = candidate_prediction[start:end]
        null_differences[repeat] = scorer(y, candidate_null) - scorer(
            y, baseline_null
        )
    return {
        "difference": observed,
        "ci_lower_95": float(np.quantile(differences, 0.025)),
        "ci_upper_95": float(np.quantile(differences, 0.975)),
        "bootstrap_probability_nonpositive": float(
            (1 + np.count_nonzero(differences <= 0.0)) / (repeats + 1)
        ),
        "p_value_one_sided": float(
            (1 + np.count_nonzero(null_differences >= observed)) / (repeats + 1)
        ),
    }


def _block_permutation(
    values: np.ndarray, block_rows: int, rng: np.random.Generator
) -> np.ndarray:
    blocks = [values[start : start + block_rows] for start in range(0, len(values), block_rows)]
    order = rng.permutation(len(blocks))
    return np.concatenate([blocks[index] for index in order])


def univariate_feature_diagnostics(
    frame: pd.DataFrame,
    feature_columns: tuple[str, ...],
    *,
    permutations: int,
    block_rows: int,
    random_seed: int,
) -> pd.DataFrame:
    """Measure univariate AUC effect with block-permutation and Holm correction."""

    target = frame["target"].to_numpy(dtype=int)
    rng = np.random.default_rng(random_seed)
    rows: list[dict[str, float | str | int]] = []
    for column in feature_columns:
        values = frame[column].to_numpy(dtype=float)
        unique = int(np.unique(values).size)
        if unique < 2:
            auc = 0.5
            effect = 0.0
            p_value = 1.0
            correlation = 0.0
        else:
            auc = float(roc_auc_score(target, values))
            effect = abs(auc - 0.5)
            correlation = float(np.corrcoef(values, target)[0, 1])
            null = np.empty(permutations, dtype=float)
            for repeat in range(permutations):
                permuted = _block_permutation(target, block_rows, rng)
                null[repeat] = abs(float(roc_auc_score(permuted, values)) - 0.5)
            p_value = float(
                (1 + np.count_nonzero(null >= effect)) / (permutations + 1)
            )
        rows.append(
            {
                "feature": column,
                "rows": len(frame),
                "unique_values": unique,
                "auc": auc,
                "absolute_auc_effect": effect,
                "point_biserial_correlation": correlation,
                "p_value_block_permutation": p_value,
            }
        )
    result = pd.DataFrame(rows)
    result["p_value_holm"] = holm_adjust(
        result["p_value_block_permutation"].to_numpy(dtype=float)
    )
    result["significant_holm_0_05"] = result["p_value_holm"] <= 0.05
    return result.sort_values(
        ["p_value_holm", "absolute_auc_effect"],
        ascending=[True, False],
        kind="stable",
    ).reset_index(drop=True)
