"""Post-outer diagnostic of confidence, coverage, and model agreement.

This module is deliberately not part of model selection. It reads existing
outer predictions and labels every output exploratory.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd


ROOT = Path(__file__).resolve().parents[3]
RUN = ROOT / "result/task1/task1-pooled-flip-v3"
COVERAGES = (1.0, 0.75, 0.5, 1 / 3, 0.2, 0.1)


def _wilson(successes: int, total: int, z: float = 1.959963984540054) -> tuple[float, float]:
    if total == 0:
        return np.nan, np.nan
    rate = successes / total
    scale = 1 + z * z / total
    centre = (rate + z * z / (2 * total)) / scale
    radius = z * np.sqrt(rate * (1 - rate) / total + z * z / (4 * total * total)) / scale
    return centre - radius, centre + radius


def build() -> pd.DataFrame:
    source = pd.read_csv(RUN / "oof_predictions.csv", parse_dates=["trade_date"])
    scenarios = source.loc[~source.scenario.isin(["baseline_cutoff", "nested_joint"])].copy()
    wide = scenarios.pivot(index=["symbol", "fold", "trade_date", "target"],
                           columns="scenario", values="probability_odd").reset_index()
    probability_columns = [c for c in wide.columns if c not in {"symbol", "fold", "trade_date", "target"}]
    wide["ensemble_mean"] = wide[probability_columns].mean(axis=1)
    wide["ensemble_median"] = wide[probability_columns].median(axis=1)
    frames = []
    for method in ["nested_joint", *probability_columns]:
        frame = source.loc[source.scenario == method,
                           ["symbol", "fold", "trade_date", "target", "probability_odd"]].copy()
        frame["method"] = method
        frames.append(frame)
    for method in ["ensemble_mean", "ensemble_median"]:
        frame = wide[["symbol", "fold", "trade_date", "target", method]].rename(
            columns={method: "probability_odd"})
        frame["method"] = method
        frames.append(frame)
    all_predictions = pd.concat(frames, ignore_index=True)
    all_predictions["confidence"] = (all_predictions.probability_odd - 0.5).abs()
    all_predictions["correct"] = ((all_predictions.probability_odd >= 0.5).astype(int)
                                   == all_predictions.target.astype(int))
    rows = []
    for (symbol, method), group in all_predictions.groupby(["symbol", "method"]):
        group = group.sort_values(["confidence", "trade_date"], ascending=[False, True])
        for requested in COVERAGES:
            count = max(1, int(np.floor(len(group) * requested)))
            chosen = group.iloc[:count]
            successes = int(chosen.correct.sum())
            lower, upper = _wilson(successes, count)
            fold_accuracy = chosen.groupby("fold").correct.mean()
            rows.append({
                "status": "EXPLORATORY_POST_OUTER_ONLY",
                "symbol": symbol,
                "method": method,
                "requested_coverage": requested,
                "rows": count,
                "coverage": count / len(group),
                "accuracy": successes / count,
                "wilson_lower_95": lower,
                "wilson_upper_95": upper,
                "positive_folds_at_70": int((fold_accuracy >= 0.70).sum()),
                "represented_folds": int(len(fold_accuracy)),
                "minimum_fold_rows": int(chosen.groupby("fold").size().min()),
                "confidence_cutoff": float(chosen.confidence.min()),
            })
    return pd.DataFrame(rows)


def main() -> None:
    result = build()
    result.to_csv(RUN / "selective_confidence_audit.csv", index=False)
    best = result.sort_values(["accuracy", "coverage", "rows"], ascending=False).groupby(
        "symbol", as_index=False).head(5)
    lines = [
        "# Selective confidence audit",
        "",
        "This is a post-outer diagnostic and cannot be used as a confirmed 70% result.",
        "No threshold in this file was used to produce the locked outer predictions.",
        "",
        "| Symbol | Method | Coverage | Rows | Accuracy | Wilson lower 95% | Folds >=70% |",
        "|---|---|---:|---:|---:|---:|---:|",
    ]
    for row in best.itertuples():
        lines.append(f"| {row.symbol} | {row.method} | {row.coverage:.1%} | {row.rows} | "
                     f"{row.accuracy:.2%} | {row.wilson_lower_95:.2%} | "
                     f"{row.positive_folds_at_70}/{row.represented_folds} |")
    (RUN / "SELECTIVE_AUDIT.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(best.to_string(index=False))


if __name__ == "__main__":
    main()
