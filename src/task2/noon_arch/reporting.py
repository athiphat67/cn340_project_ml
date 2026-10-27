"""Persist observable campaign evidence and rank development metrics only."""
from __future__ import annotations

import csv
import json
from pathlib import Path

import numpy as np


def _json_value(value):
    if isinstance(value, np.ndarray):
        return value.tolist()
    if isinstance(value, np.generic):
        return value.item()
    return str(value)


def write_json(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, indent=2, default=_json_value, allow_nan=False) + "\n", encoding="utf-8")
    temporary.replace(path)


def ranking_key(record: dict) -> tuple[float, float, float]:
    return record["mean_balanced_accuracy"], record["mean_accuracy"], -record["std_balanced_accuracy"]


def write_summary(folder: Path, records: list[dict], mode: str) -> None:
    columns = ["symbol", "interval", "model", "mean_balanced_accuracy", "mean_accuracy",
               "std_balanced_accuracy", "worst_balanced_accuracy", "restoration_verified"]
    ordered = sorted(records, key=lambda row: (row["symbol"], *(-value for value in ranking_key(row))))
    with (folder / "SUMMARY.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(ordered)
    lines = ["# Next-session morning direction after today's close", "",
             f"Mode: {mode}. Historical test scored: false.", "",
             "Up means next observed session's 12:29 close exceeds its first eligible morning open.",
             "Today's completed closing records are inputs; tomorrow's prices are labels only.", "",
             "Rank: arithmetic mean fold balanced accuracy, then mean accuracy, then lower BA standard deviation.",
             "Results compare whole pipelines with different default training recipes and search budgets.", "",
             "| Stock | Minutes | Model | Mean BA | Mean accuracy | BA SD | Worst BA | Restored |",
             "|---|---:|---|---:|---:|---:|---:|---|"]
    for row in ordered:
        lines.append(f"| {row['symbol']} | {row['interval']} | {row['model']} | "
                     f"{row['mean_balanced_accuracy']:.4f} | {row['mean_accuracy']:.4f} | "
                     f"{row['std_balanced_accuracy']:.4f} | {row['worst_balanced_accuracy']:.4f} | "
                     f"{row['restoration_verified']} |")
    lines.extend(["", "## Pooled out-of-fold metrics (not the ranking criterion)", "",
                  "| Stock | Minutes | Model | Pooled BA | Pooled accuracy |",
                  "|---|---:|---|---:|---:|"])
    for row in ordered:
        pooled = row["pooled_metrics"]
        lines.append(f"| {row['symbol']} | {row['interval']} | {row['model']} | "
                     f"{pooled['balanced_accuracy']:.4f} | {pooled['accuracy']:.4f} |")
    lines.extend(["", "## Baselines and fold details", "",
                  "Per-model JSON records include train-majority and last resolved morning-direction baselines,",
                  "per-fold predictions, class counts, F1/confusion matrices, identities and selected settings.",
                  "CNN records additionally include their same-input Logistic Regression comparator.", "",
                  "## Limitations", "",
                  "Development periods have been viewed repeatedly; these are descriptive selection results.",
                  "MT5 opening prices and volume are source proxies, not certified SET auction prices or share volume.",
                  "Original timezone provenance and absent-trade versus missing-record causes are unverified.",
                  "Auction-window gaps remain on the trading clock; partial-boundary candle durations are recorded.",
                  "Smoke mode verifies execution only and does not satisfy the full campaign budget.", ""])
    for symbol in sorted({row["symbol"] for row in records}):
        candidates = [row for row in ordered if row["symbol"] == symbol]
        best = candidates[0]
        tied = [f"{row['model']}@{row['interval']}m" for row in candidates if ranking_key(row) == ranking_key(best)]
        lines.extend([f"{symbol} current best (completed candidates only): {', '.join(tied)}.", ""])
    (folder / "SUMMARY.md").write_text("\n".join(lines), encoding="utf-8")
