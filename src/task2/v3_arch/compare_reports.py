"""v3 comparison report: per-symbol/model validation summary from leaderboard_v3.csv.

Usage::

    python -m v3_arch.compare_reports --config v3_arch/config_task2_v3.yaml

Writes ``comparison_v3.md`` in ``paths.reports_dir`` summarising the most recent
run per (symbol, model) with its train/validation metrics, marking the best on
validation balanced accuracy. When ``--both`` is passed and a ``leaderboard_v2.csv``
exists in the same directory, a v2-vs-v3 cross-pipeline table is included.
"""

from __future__ import annotations

import argparse
import csv
from pathlib import Path

import pandas as pd

from v3_arch.config import get_section, load_config

NUMERIC_COLS = (
    "train_balanced_accuracy", "train_accuracy", "train_f1_up",
    "val_balanced_accuracy", "val_accuracy", "val_f1_up", "val_threshold", "seed",
)


def _load_leaderboard(reports_dir: Path, version: str) -> pd.DataFrame:
    path = reports_dir / f"leaderboard_{version}.csv"
    if not path.is_file():
        return None
    with open(path, newline="", encoding="utf-8") as handle:
        rows = list(csv.reader(handle))
    header, data = rows[0], rows[1:]
    frame = pd.DataFrame(data, columns=header)
    for col in NUMERIC_COLS:
        if col in frame.columns:
            frame[col] = pd.to_numeric(frame[col], errors="coerce")
    return frame


def _latest_per_run(frame: pd.DataFrame) -> pd.DataFrame:
    frame = frame.sort_values("run_ts")
    return frame.groupby(["symbol", "model"], as_index=False).tail(1)


def _fmt(v, digits: int = 4) -> str:
    return "-" if pd.isna(v) else f"{float(v):.{digits}f}"


def _render_section(symbol: str, combined: pd.DataFrame) -> list[str]:
    lines = [f"### {symbol}", ""]
    lines.append(
        "| Model | Train bal-acc | Train acc | Train F1-up | "
        "Val bal-acc | Val acc | Val F1-up | Val thr | Seed |"
    )
    lines.append("|---|---|---:|---:|---:|---:|---:|---:|---:|")
    sub = combined[combined["symbol"] == symbol].sort_values("model", kind="stable")
    best = sub.loc[sub["val_balanced_accuracy"].idxmax()] if len(sub) else None
    for _, row in sub.iterrows():
        mark = " *" if best is not None and row.name == best.name else ""
        lines.append(
            f"| {row['model']}{mark} | "
            f"{_fmt(row['train_balanced_accuracy'])} | {_fmt(row['train_accuracy'])} | "
            f"{_fmt(row['train_f1_up'])} | {_fmt(row['val_balanced_accuracy'])} | "
            f"{_fmt(row['val_accuracy'])} | {_fmt(row['val_f1_up'])} | "
            f"{_fmt(row['val_threshold'], 2)} | {_fmt(row['seed'], 0)} |"
        )
    lines.append("")
    lines.append("")
    return lines


def build_comparison(config_path: str | Path, out: str | Path | None = None, both: bool = False) -> Path:
    cfg = load_config(config_path)
    reports_dir = Path(get_section(cfg, "paths")["reports_dir"])
    v3 = _load_leaderboard(reports_dir, "v3")
    if v3 is None or v3.empty:
        raise ValueError("no leaderboard_v3.csv runs; retrain before comparing")
    combined = _latest_per_run(v3)

    out_path = Path(out) if out is not None else reports_dir / "comparison_v3.md"
    lines = [
        "# Task 2 v3 Comparison (train/val only)",
        "",
        "Validation is used for model/threshold/HPO selection; the test split is "
        "never touched. Train metrics are shown for overfitting context only. "
        "* marks the best validated model per symbol.",
        "",
    ]
    for symbol in sorted(combined["symbol"].unique()):
        lines.extend(_render_section(symbol, combined))

    if both:
        v2_reports_dir = reports_dir.parent.parent / "v2_arch" / "reports"
        v2 = _load_leaderboard(v2_reports_dir, "v2")
        if v2 is not None and not v2.empty:
            lines.append("## v2 vs v3 cross-pipeline (validation balanced accuracy)")
            lines.append("")
            rows = []
            for _, r in _latest_per_run(v2).iterrows():
                rows.append((r["symbol"], "v2", r["model"], r.get("val_balanced_accuracy")))
            for _, r in combined.iterrows():
                rows.append((r["symbol"], "v3", r["model"], r.get("val_balanced_accuracy")))
            lines.append("| Symbol | Pipeline | Model | Val bal-acc |")
            lines.append("|---|---|---|---:|")
            for symbol, pipe, model, val in sorted(rows, key=lambda x: (x[0], x[1], str(x[2]))):
                lines.append(f"| {symbol} | {pipe} | {model} | {_fmt(val)} |")
            lines.append("")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(lines), encoding="utf-8")
    return out_path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Write the v3 comparison report")
    parser.add_argument("--config", default=None)
    parser.add_argument("--both", action="store_true", help="include v2 leaderboard if present")
    args = parser.parse_args(argv)
    config_path = args.config or str(Path(__file__).with_name("config_task2_v3.yaml"))
    out = build_comparison(config_path, both=args.both)
    print(f"comparison report: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())