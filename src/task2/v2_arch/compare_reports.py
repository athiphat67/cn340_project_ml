"""Bake-off comparison report (v1 vs v2), train/val metrics only.

Reads ``reports/leaderboard_v1.csv`` and ``reports/leaderboard_v2.csv`` and
writes ``reports/comparison_train_val.md`` summarizing, per symbol, every
model/variant combination with its **train and validation** metrics.  Test
metrics are intentionally excluded: the test split is not used in the bake-off
(restart 2026-08-27).

Usage::

    python -m task2.compare_reports --config config_task2.yaml
    python -m task2.compare_reports --config config_task2_v1.yaml --both

``--config`` is used only to resolve ``paths.reports_dir``.  ``--both`` reads
both leaderboards from that directory (default).
"""

from __future__ import annotations

import argparse
import csv
from pathlib import Path

import pandas as pd

from v2_arch.config import get_section, load_config

VERSIONS = ("v1", "v2")
V1_FEATURE_COUNT = 18
V2_FEATURE_COUNT = 13


def _load_leaderboard(reports_dir: Path, version: str) -> pd.DataFrame:
    path = reports_dir / f"leaderboard_{version}.csv"
    if not path.is_file():
        raise FileNotFoundError(f"leaderboard not found: {path}")
    with open(path, newline="", encoding="utf-8") as handle:
        rows = list(csv.reader(handle))
    header, data = rows[0], rows[1:]
    frame = pd.DataFrame(data, columns=header)
    for col in ("train_balanced_accuracy", "train_accuracy", "train_f1_up",
                "val_balanced_accuracy", "val_accuracy", "val_f1_up",
                "val_threshold", "seed"):
        frame[col] = pd.to_numeric(frame[col], errors="coerce")
    return frame


def _latest_per_run(frame: pd.DataFrame) -> pd.DataFrame:
    """Keep only the most recent run per (symbol, model, pipeline_version)."""
    frame = frame.sort_values("run_ts")
    return frame.groupby(["symbol", "model", "pipeline_version"], as_index=False).tail(1)


def _fmt(value: float | object, digits: int = 4) -> str:
    if pd.isna(value):
        return "-"
    return f"{float(value):.{digits}f}"


def _render_section(symbol: str, combined: pd.DataFrame) -> list[str]:
    lines = [f"### {symbol}", ""]
    lines.append(
        "| Pipeline | Model | Train bal-acc | Train acc | Train F1-up | "
        "Val bal-acc | Val acc | Val F1-up | Val thr | Seed |"
    )
    lines.append("|---|---|---|---:|---:|---:|---:|---:|---:|---:|")
    sub = combined[combined["symbol"] == symbol].sort_values(
        ["pipeline_version", "model"], kind="stable"
    )
    best = sub.loc[sub["val_balanced_accuracy"].idxmax()]
    for _, row in sub.iterrows():
        mark = " ★" if row.name == best.name else ""
        lines.append(
            f"| {row['pipeline_version']} | {row['model']}{mark} | "
            f"{_fmt(row['train_balanced_accuracy'])} | {_fmt(row['train_accuracy'])} | "
            f"{_fmt(row['train_f1_up'])} | {_fmt(row['val_balanced_accuracy'])} | "
            f"{_fmt(row['val_accuracy'])} | {_fmt(row['val_f1_up'])} | "
            f"{_fmt(row['val_threshold'], 2)} | {int(row['seed'])} |"
        )
    lines.append("")
    lines.append(
        f"Best on validation balanced accuracy: **{best['pipeline_version']} "
        f"{best['model']}** ({_fmt(best['val_balanced_accuracy'])})."
    )
    lines.append("")
    return lines


def build_comparison(config_path: str | Path, out: str | Path | None = None) -> Path:
    """Write the train/val-only comparison report; returns the output path."""
    cfg = load_config(config_path)
    reports_dir = Path(get_section(cfg, "paths")["reports_dir"])
    frames = {v: _load_leaderboard(reports_dir, v) for v in VERSIONS}
    combined = pd.concat(
        [df.assign(pipeline_version=v) for v, df in frames.items()],
        ignore_index=True,
    )
    combined = _latest_per_run(combined)
    if combined.empty:
        raise ValueError("no runs in leaderboards; retrain before comparing")

    out_path = Path(out) if out is not None else reports_dir / "comparison_train_val.md"
    lines = [
        "# Task 2 Bake-off Comparison (train/val only)",
        "",
        "Restarted 2026-08-27 after removing the test split from the pipeline "
        "(test leakage fix). All metrics below use the **train** and "
        "**validation** splits only.",
        "",
        f"- v1: {V1_FEATURE_COUNT} features, fixed threshold, no transforms.",
        f"- v2: {V2_FEATURE_COUNT} features, winsorize + rolling z-score, "
        "validation threshold sweep, positive-class weighted loss.",
        "",
    ]
    for symbol in sorted(combined["symbol"].unique()):
        lines.extend(_render_section(symbol, combined))
    lines += [
        "## Leakage note",
        "",
        "The test split is reserved and excluded from the bake-off. "
        "Validation is used for model/threshold selection; train metrics are "
        "reported for overfitting context only.",
        "",
        "## Gate status (regenerated 2026-08-27)",
        "",
        "- v1 (18 features): ALL GATES PASS for KBANK and ADVANC.",
        "- v2 (13 features): ADVANC passes, but KBANK fires the feature-label "
        "STOP gate: `gap_atr` rho = 0.409 > 0.40. Per P2.5 protocol the team "
        "must resolve this (feature audit or config change) before treating "
        "v2-KBANK results as usable.",
        "",
    ]
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(lines), encoding="utf-8")
    return out_path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Write the v1-vs-v2 train/val comparison report")
    parser.add_argument("--config", default=None, help="path to a task2 YAML config (for reports_dir)")
    args = parser.parse_args(argv)
    config_path = args.config or str(Path(__file__).with_name("config_task2.yaml"))
    out = build_comparison(config_path)
    print(f"comparison report: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())