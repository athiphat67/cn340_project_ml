"""Small reviewable summaries; detailed predictions and weights stay ignored."""
from __future__ import annotations

from pathlib import Path
from next_day_arch.target import configured_target, target_description


def comparison_report(results: list[dict], path: Path, cfg: dict) -> None:
    partial = cfg.get("run_mode") != "full"
    confidence = f"{100 * cfg['bootstrap']['confidence_level']:g}%"
    lines = ["# Three paper-inspired CNN comparison", "",
             target_description(configured_target(cfg)), "",
             f"Status: {'partial GPU smoke verification; not an accuracy experiment' if partial else 'complete development campaign'}.", "",
             "All models predict Next-session Up with unweighted BCE and a fixed 0.5 score threshold. "
             "The existing outcome-date folds and purge are preserved. The historical test is not scored.", "",
             "Inputs differ across pipelines, so scores compare complete pipelines, not architecture alone. "
             "Jia uses cutoff-visible intraday prices; Tatane uses cutoff OHLCV; the proposed grid uses official closes through d-1. "
             "Reported intervals are descriptive development intervals after repeated research; they are not fresh confirmation or multiplicity adjusted.", "",
             f"| Stock | Model | Folds | Mean fold BA | Worst BA | Pooled BA | Pooled {confidence} interval | Single-class folds | Complete |",
             "|---|---|---:|---:|---:|---:|---|---:|---|"]
    for r in results:
        lower, upper = r["uncertainty"]["interval"]
        lines.append(f"| {r['symbol']} | {r['architecture']} | {len(r['folds'])} | {r['mean_fold_ba']:.4f} | "
                     f"{r['worst_fold_ba']:.4f} | {r['uncertainty']['estimate']:.4f} | [{lower:.4f}, {upper:.4f}] | "
                     f"{r['single_class_folds']} | {r['complete']} |")
    lines += ["", "The confidence interval describes pooled predictions, not the mean-fold statistic. "
              f"Block length: {cfg['bootstrap']['block_length']}; iterations: {cfg['bootstrap']['iterations']}.", "",
              "## Paired pooled improvement", "",
              f"| Stock | CNN | Baseline | BA difference | {confidence} paired interval |",
              "|---|---|---|---:|---|"]
    for r in results:
        for name, record in r["uncertainty"]["paired_improvement"].items():
            lower, upper = record["interval"]
            lines.append(f"| {r['symbol']} | {r['architecture']} | {name} | {record['estimate']:.4f} | [{lower:.4f}, {upper:.4f}] |")
    lines += ["", "## GPU training and restoration", "",
              "| Stock | Model | Input | Parameters | Selected epochs per fold | Largest allocated MiB | Restore checked |",
              "|---|---|---|---:|---|---:|---|"]
    for r in results:
        traces = [trace for fold in r["folds"] for trace in fold["refit_traces"]]
        peak = max((t["peak_allocated_bytes"] or 0 for t in traces), default=0) / 1024 ** 2
        epochs = ", ".join(str(f["selected_epochs"]) for f in r["folds"])
        lines.append(f"| {r['symbol']} | {r['architecture']} | {r['folds'][0]['input_shape']} | "
                     f"{r['folds'][0]['model_parameters']} | {epochs} | {peak:.2f} | "
                     f"{all(f['restoration_verified'] for f in r['folds'])} |")
    lines += ["", "Peak allocation is PyTorch memory, not total GPU/process memory. "
              "Full configuration, input/source hashes, trial traces, seeds, selected indicator names, "
              "normalization, predictions and bundle checksums are in the matching ignored run directory. "
              "Sigmoid scores are not asserted to be calibrated probabilities. No deployment gate is changed.", ""]
    path.write_text("\n".join(lines), encoding="utf-8")
