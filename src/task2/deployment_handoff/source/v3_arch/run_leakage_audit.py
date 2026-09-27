"""CLI for the real-data structural leakage gate."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import pandas as pd

from .config import get_section, load_config
from .leakage_audit import audit_raw_symbol


def run(config_path: str, symbol: str) -> dict:
    cfg = load_config(config_path)
    data_cfg = get_section(cfg, "data")
    split = pd.read_parquet(Path(data_cfg["split_dir"]) / data_cfg["split_files"]["valid"])
    development_end = pd.to_datetime(
        split.loc[split["symbol"] == symbol, "trade_date"]
    ).max()
    raw = pd.read_parquet(Path(data_cfg["master_dir"]) / data_cfg["master_files"][symbol])
    raw = raw[
        (raw["symbol"] == symbol)
        & (pd.to_datetime(raw["trade_date"]) <= development_end)
    ].copy()
    report = audit_raw_symbol(raw, symbol)
    report["development_end"] = str(development_end.date())
    out = Path(cfg["comparison_outputs"]["mlp_dir"]) / "reports" / f"leakage_audit_{symbol}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    markdown = [
        f"# Structural Leakage Audit: {symbol}", "",
        f"**Result:** {'PASS' if report['pass'] else 'FAIL'}", "",
        f"Development data ends on {report['development_end']}.", "",
        "| Gate | Result |", "|---|---|",
        f"| Post-cutoff feature invariance | {report.get('post_cutoff_feature_invariant')} |",
        f"| Pre-cutoff feature sensitivity control | {report.get('pre_cutoff_feature_sensitive')} |",
        f"| Post-cutoff target sensitivity | {report.get('post_cutoff_target_sensitive')} |",
        f"| Target occurs after features | {report.get('target_occurs_after_features')} |",
        f"| Target date alignment | {report.get('target_alignment')} |",
        f"| Latest feature-source raw minute | {report.get('max_feature_source_minute')} |",
        f"| Target latest raw minute | {report.get('max_target_source_minute')} |",
        "", "## Violations", "",
    ]
    markdown.extend([f"- {value}" for value in report["violations"]] or ["- None"])
    out.with_suffix(".md").write_text("\n".join(markdown) + "\n", encoding="utf-8")
    if not report["pass"]:
        raise RuntimeError(f"structural leakage audit failed for {symbol}: {report['violations']}")
    return report


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Task 2 structural leakage audit")
    parser.add_argument("--config", default=str(Path(__file__).with_name("config_task2_comparison.yaml")))
    parser.add_argument("--symbol", required=True, choices=["KBANK", "ADVANC"])
    args = parser.parse_args(argv)
    report = run(args.config, args.symbol)
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
