"""Conditional paired moving-block diagnostics for equal-window statistics."""
from __future__ import annotations

import numpy as np


def paired_intervals(folds: list[dict], cfg: dict) -> dict:
    """Resample aligned date blocks and recompute equal-window paired margins."""
    settings = cfg["bootstrap"]
    names = sorted(set.intersection(*(set(f["baselines"]) for f in folds)))
    paired = [name for name in names if all("decisions" in f["baselines"][name] for f in folds)]
    results = {}
    for length in settings["block_lengths"]:
        rng = np.random.default_rng(settings["seed"])
        replicas = settings["iterations"]
        candidate_ba, candidate_acc, baseline_ba, baseline_acc = [], [], [], []
        valid_replicas = np.ones(replicas, dtype=bool)
        for fold in folds:
            y = np.asarray(fold["truth"], dtype=int)
            p = np.asarray(fold["scores"]) >= fold["threshold"]
            n, block = len(y), min(length, len(y))
            starts = rng.integers(0, n - block + 1, size=(replicas, (n + block - 1) // block))
            indices = (starts[:, :, None] + np.arange(block)).reshape(replicas, -1)[:, :n]
            truth = y[indices]
            pos, neg = truth.sum(axis=1), n - truth.sum(axis=1)
            valid_replicas &= (pos > 0) & (neg > 0)
            def metrics(prediction):
                decisions = prediction[indices]
                tp = (decisions & (truth == 1)).sum(axis=1)
                tn = (~decisions & (truth == 0)).sum(axis=1)
                ba = .5 * (tp / np.maximum(1, pos) + tn / np.maximum(1, neg))
                return ba, (tp + tn) / n
            ba, acc = metrics(p)
            candidate_ba.append(ba)
            candidate_acc.append(acc)
            pairs = [metrics(np.asarray(fold["baselines"][name]["decisions"], dtype=bool)) for name in paired]
            baseline_ba.append([r[0] for r in pairs])
            baseline_acc.append([r[1] for r in pairs])
        if not valid_replicas.any() or not paired:
            results[str(length)] = {"status": "unavailable", "degenerate_replicates": int((~valid_replicas).sum())}
            continue
        candidate_mean_ba = np.mean(candidate_ba, axis=0)
        candidate_mean_accuracy = np.mean(candidate_acc, axis=0)
        baseline_mean_ba = np.mean(baseline_ba, axis=0).max(axis=0)
        baseline_mean_accuracy = np.mean(baseline_acc, axis=0).max(axis=0)
        tail = (1 - settings["confidence"]) / 2
        def interval(values):
            return np.quantile(values[valid_replicas], [tail, 1 - tail]).tolist()
        results[str(length)] = {"status": "computed", "replicates": replicas,
                                "degenerate_replicates": int((~valid_replicas).sum()),
                                "mean_balanced_accuracy": interval(candidate_mean_ba), "mean_accuracy": interval(candidate_mean_accuracy),
                                "balanced_accuracy_margin": interval(candidate_mean_ba - baseline_mean_ba),
                                "accuracy_margin": interval(candidate_mean_accuracy - baseline_mean_accuracy)}
    return {"method": "noncircular moving blocks within outer windows; equal-window means; paired baseline maximum recomputed",
            "scope": "conditional development diagnostic; no training/selection/multiplicity correction; not independent confirmation",
            "paired_baselines": paired, "unpaired_baselines": sorted(set(names) - set(paired)),
            "seed": settings["seed"], "confidence": settings["confidence"], "blocks": results}
