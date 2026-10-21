"""Independent research reporting; success does not grant deployment eligibility."""

from __future__ import annotations

from pathlib import Path

import numpy as np
from next_day_arch.target import NEXT_SESSION_TARGET, target_description


def rank_key(record: dict) -> tuple:
    """Match the established consistency-first development selection order."""
    return (record["worst_balanced_accuracy"], record["mean_balanced_accuracy"],
            -record["std_balanced_accuracy"], record["mean_roc_auc"] or 0.0,
            -np.mean([fold["model_parameters"] for fold in record["folds"]]),
            record["architecture"] == "compact")


def comparison_report(records: list[dict], path: str | Path, audit: dict) -> None:
    """Write a small source-reviewable summary with clearly scoped uncertainty."""
    full = len(records) == 4 and all(record["complete"] for record in records)
    targets = {record.get('target', NEXT_SESSION_TARGET) for record in records}
    if len(targets) != 1:
        raise ValueError('cannot combine CNN results for different targets')
    contract = target_description(targets.pop())
    lines = ["# Spectrogram-only Next-session Up CNN experiment", "",
             contract, "",
             f"Status: {'complete development campaign' if full else 'smoke / partial; not a full experiment'}", "",
             "Each stock uses only its own log-return log-power spectrogram. Original saved row identities and eight outer folds are preserved. Inner validation adds a one-row purge. The classification threshold is fixed at 0.5; metrics are unweighted.", "",
             "The historical test is not scored. Above-chance research success means the selected architecture's mean development balanced accuracy is strictly above 0.5. It does not imply statistical significance or trading eligibility.", "",
             f"Input audit passed: {audit['pass']}. Original split hashes: " + ", ".join(f"{key} `{value}`" for key, value in audit["input_hashes"].items()), "",
             "| Stock | Architecture | Folds | Mean BA | Worst BA | Std BA | Mean AUC | Pooled accuracy | Pooled F1-Up | Complete |", "|---|---|---:|---:|---:|---:|---:|---:|---:|---|"]
    for record in records:
        auc = f"{record['mean_roc_auc']:.4f}" if record["mean_roc_auc"] is not None else "n/a"
        lines.append(f"| {record['symbol']} | {record['architecture']} | {len(record['folds'])} | {record['mean_balanced_accuracy']:.4f} | {record['worst_balanced_accuracy']:.4f} | {record['std_balanced_accuracy']:.4f} | {auc} | {record['pooled_metrics']['accuracy']:.4f} | {record['pooled_metrics']['f1_up']:.4f} | {record['complete']} |")
    lines += ["", "## Per-stock selection", ""]
    for symbol in sorted({record["symbol"] for record in records}):
        candidates = [record for record in records if record["symbol"] == symbol]
        winner = max(candidates, key=rank_key)
        eligible = full and len(candidates) == 2
        success = winner["mean_balanced_accuracy"] > 0.5 if eligible else None
        lines.append(f"- {symbol}: {winner['architecture']} selected by worst fold, mean, variability, AUC and simplicity; observed research success: {success if eligible else 'not assessed (partial campaign)'}. Live orders: ineligible.")
    lines += ["", "## Fold evidence", "", "| Stock | Model | Fold | Train / inner train / inner valid / outer valid | Lookback | Epochs | Parameters | BA | TN / FP / FN / TP |", "|---|---|---:|---|---:|---:|---:|---:|---|"]
    for record in records:
        for fold in record["folds"]:
            matrix = fold["metrics"]["confusion_matrix"]
            counts = f"{matrix[0][0]} / {matrix[0][1]} / {matrix[1][0]} / {matrix[1][1]}"
            sizes = f"{fold['n_train']} / {fold['inner']['n_train']} / {fold['inner']['n_valid']} / {fold['n_valid']}"
            lines.append(f"| {record['symbol']} | {record['architecture']} | {fold['number']} | {sizes} | {fold['study']['best_params']['lookback']} | {fold['selected_epochs']} | {fold['model_parameters']} | {fold['metrics']['balanced_accuracy']:.4f} | {counts} |")
    lines += ["", "## Uncertainty and reproduction", ""]
    for record in records:
        interval = record["pooled_balanced_accuracy_interval"]
        if interval is not None:
            lines.append(f"- {record['symbol']} {record['architecture']}: pooled BA {interval['estimate']:.4f}, 95% moving-block interval [{interval['lower']:.4f}, {interval['upper']:.4f}], blocks {interval['block_length']}, {interval['valid_iterations']} bootstrap samples. This interval describes pooled chronological outer predictions, not mean fold BA.")
        lines.append(f"- {record['symbol']} {record['architecture']}: config `{record['provenance']['config_hash']}`, implementation `{record['provenance']['implementation_hash']}`, row identities `{record['provenance']['identity_hash']}`. Seed-level metrics, full settings, trial traces and prediction dates are in the matching local JSON record.")
    lines += ["", "Power spectra cannot distinguish global return sign inversion. These results compare spectral candidates; they do not establish that spectral inputs add value beyond the previous tabular experiment. The prior experiment remains unchanged.", ""]
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("\n".join(lines), encoding="utf-8")
