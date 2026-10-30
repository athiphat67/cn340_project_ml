"""Report descriptive success separately from campaign completion."""
from __future__ import annotations

import csv
from pathlib import Path

import numpy as np
from sklearn.metrics import roc_auc_score, log_loss

from .decision import metric_values, margins
from .uncertainty import paired_intervals


def extended_metrics(y, scores, threshold):
    values = metric_values(y, scores, threshold)
    values.update(roc_auc=float(roc_auc_score(y, scores)), log_loss=float(log_loss(y, scores, labels=[0, 1])))
    return values


def aggregate(record: dict, cfg: dict) -> dict:
    """Preserve equal-window acceptance separately from pooled descriptive metrics."""
    folds = record["folds"]
    ba = [f["metrics"]["balanced_accuracy"] for f in folds]
    acc = [f["metrics"]["accuracy"] for f in folds]
    names = set.intersection(*(set(f["baselines"]) for f in folds))
    means = {name: {metric: float(np.mean([f["baselines"][name]["metrics"][metric] for f in folds]))
                    for metric in ("balanced_accuracy", "accuracy")} for name in sorted(names)}
    metrics = {"balanced_accuracy": float(np.mean(ba)), "accuracy": float(np.mean(acc))}
    pooled_y = np.concatenate([f["truth"] for f in folds])
    pooled_pred = np.concatenate([np.asarray(f["scores"]) >= f["threshold"] for f in folds])
    record.update(mean_balanced_accuracy=metrics["balanced_accuracy"], mean_accuracy=metrics["accuracy"],
                  std_balanced_accuracy=float(np.std(ba)), worst_balanced_accuracy=float(min(ba)),
                  baseline_means=means, **margins(metrics, means),
                  pooled_metrics=metric_values(pooled_y, pooled_pred.astype(float)),
                  default_threshold_means={metric: float(np.mean([f["default_threshold_metrics"][metric] for f in folds]))
                                           for metric in ("balanced_accuracy", "accuracy")},
                  windows_passing_both=sum(f["passes"] for f in folds),
                  uncertainty=paired_intervals(folds, cfg), restoration_verified=True,
                  test_scored=False, mode=cfg["mode"])
    if "fixed_weight_controls" in folds[0]:
        record["fixed_weight_means"] = [{"weight": w, **{metric: float(np.mean([
            next(r for r in f["fixed_weight_controls"] if r["weight"] == w)["metrics"][metric] for f in folds]))
            for metric in ("balanced_accuracy", "accuracy")}} for w in cfg["blend_weights"]]
    return record


def ranking_key(row):
    return (row["passes"], row["minimum_margin"], row["mean_balanced_accuracy"], row["mean_accuracy"], -row["std_balanced_accuracy"])


def write_summary(folder: Path, records: list[dict], cfg: dict):
    """Publish distinct CNN/blend rankings without calling partial runs complete."""
    columns = ["stage", "symbol", "interval", "model", "passes", "mean_balanced_accuracy", "mean_accuracy",
               "balanced_accuracy_margin", "accuracy_margin", "binding_balanced_accuracy", "binding_accuracy",
               "std_balanced_accuracy", "windows_passing_both", "restoration_verified"]
    ordered = sorted(records, key=lambda r: (r["symbol"], r["model"].startswith("blend_"),
                                            *[-float(v) for v in ranking_key(r)]))
    with (folder / "SUMMARY.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(ordered)
    lines = ["# Next-session morning Up: dual-metric experiments", "", f"Mode: {cfg['mode']}. Historical test scored: false.", "",
             "Success requires both unrounded mean-window metrics to exceed every applicable frozen and refreshed baseline.",
             "Execution completion and descriptive performance success are separate. Previously viewed development dates are not independent confirmation.", ""]
    for blended in (False, True):
        lines += ["## " + ("CNN and tabular blends" if blended else "CNN candidates"), "",
                  "| Stock | Minutes | Model | Mean BA | Mean accuracy | BA margin (pp) | Accuracy margin (pp) | Pass | Windows |",
                  "|---|---:|---|---:|---:|---:|---:|---|---:|"]
        for r in ordered:
            if r["model"].startswith("blend_") != blended:
                continue
            lines.append(f"| {r['symbol']} | {r['interval']} | {r['model']} | {r['mean_balanced_accuracy']:.4f} | "
                         f"{r['mean_accuracy']:.4f} | {100*r['balanced_accuracy_margin']:+.3f} | "
                         f"{100*r['accuracy_margin']:+.3f} | {r['passes']} | {r['windows_passing_both']}/{len(r['folds'])} |")
        lines.append("")
    lines += ["## Controls and evidence", "",
              "Per-candidate JSON includes matching-input Logistic Regression, frozen references, aligned predictions, default-0.5 controls,",
              "class recalls, Up precision, ROC-AUC, log loss, partitions, trial histories, blend-weight controls and paired block diagnostics.",
              "Standalone historical tabular Logistic Regression is an additional whole-pipeline benchmark, not a matching-input baseline.", "",
              "Neural seed ensembles stay frozen after decision selection. No historical-test scoring, production refit or order is part of this campaign.",
              "Sources use opening/volume proxies; missing records and original timezone provenance retain their existing limitations.",
              "Conditional intervals do not account for all model selection, previous research or distribution shift.", ""]
    (folder / "SUMMARY.md").write_text("\n".join(lines), encoding="utf-8")
