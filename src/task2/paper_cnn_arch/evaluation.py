"""Paired date-block intervals; descriptive development evidence only."""
from __future__ import annotations

import numpy as np
from sklearn.metrics import roc_auc_score

from v3_arch.evaluate import evaluate


def metrics(y, scores) -> dict:
    result = evaluate(y, scores, threshold=0.5)
    result["roc_auc"] = float(roc_auc_score(y, scores)) if len(np.unique(y)) == 2 else None
    result["predicted_up"] = int(np.count_nonzero(np.asarray(scores) >= 0.5))
    result["single_class_predictions"] = result["predicted_up"] in (0, len(y))
    return result


def _ba(truth: np.ndarray, predictions: np.ndarray) -> float:
    return float((predictions[truth == 1].mean() + (1 - predictions[truth == 0]).mean()) / 2)


def paired_intervals(truth, prediction, baselines: dict, settings: dict, seed: int) -> dict:
    truth, prediction = np.asarray(truth, dtype=int), np.asarray(prediction, dtype=int)
    baseline = {name: np.asarray(value, dtype=int) for name, value in baselines.items()}
    if len(truth) < 2 or len(np.unique(truth)) != 2 or len(prediction) != len(truth):
        raise ValueError("paired bootstrap needs aligned predictions and both classes")
    if any(len(value) != len(truth) for value in baseline.values()):
        raise ValueError("baseline predictions are not aligned")
    block, iterations = settings["block_length"], settings["iterations"]
    if not 1 <= block <= len(truth) or iterations < 1:
        raise ValueError("invalid block bootstrap budget")
    rng = np.random.default_rng(seed)
    scores, differences = [], {name: [] for name in baseline}
    attempts = 0
    while len(scores) < iterations and attempts < iterations * 20:
        starts = rng.integers(0, len(truth) - block + 1, size=int(np.ceil(len(truth) / block)))
        indices = (starts[:, None] + np.arange(block)).ravel()[:len(truth)]
        sampled = truth[indices]
        attempts += 1
        if len(np.unique(sampled)) != 2:
            continue
        value = _ba(sampled, prediction[indices])
        scores.append(value)
        for name, other in baseline.items():
            differences[name].append(value - _ba(sampled, other[indices]))
    if len(scores) != iterations:
        raise ValueError("could not obtain the requested valid bootstrap samples")
    alpha = (1 - settings["confidence_level"]) / 2
    interval = lambda values: [float(np.quantile(values, alpha)), float(np.quantile(values, 1 - alpha))]
    return {"statistic": "pooled outer balanced accuracy", "estimate": _ba(truth, prediction),
            "interval": interval(scores), "confidence_level": settings["confidence_level"],
            "block_length": block, "iterations": iterations, "seed": seed,
            "paired_improvement": {name: {"estimate": _ba(truth, prediction) - _ba(truth, other),
                                           "interval": interval(differences[name])} for name, other in baseline.items()},
            "interpretation": "descriptive development intervals; no search/multiple-comparison correction or fresh confirmation"}
