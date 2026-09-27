"""Run and summarize the complete three-model expanding comparison."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from .comparison import _output_root, run_candidate, write_combined_report
from .config import load_config


def run_all(config_path: str, device: str | None = None, trials: int | None = None, controls: bool = True):
    cfg = load_config(config_path)
    symbols = list(cfg["data"]["symbols"])
    records = []
    for model in ("mlp", "logreg", "histgb"):
        for symbol in symbols:
            print(f"[{symbol}/{model}] selection, tuning, expanding evaluation")
            records.append(run_candidate(config_path, symbol, model, device, trials, controls))
    report_path = Path(cfg["comparison_outputs"]["mlp_dir"]) / "reports" / "comparison_expanding.md"
    write_combined_report(records, report_path)
    print(f"wrote {report_path}")
    return records


def render_existing(config_path: str):
    """Regenerate the combined summary from the six machine-readable records."""
    cfg = load_config(config_path)
    records = []
    for model in ("mlp", "logreg", "histgb"):
        for symbol in cfg["data"]["symbols"]:
            record_path = _output_root(cfg, model) / "reports" / f"comparison_{symbol}_{model}.json"
            records.append(json.loads(record_path.read_text(encoding="utf-8")))
    report_path = Path(cfg["comparison_outputs"]["mlp_dir"]) / "reports" / "comparison_expanding.md"
    write_combined_report(records, report_path)
    print(f"wrote {report_path}")
    return records


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Run all Task 2 expanding comparisons")
    parser.add_argument("--config", default=str(Path(__file__).with_name("config_task2_comparison.yaml")))
    parser.add_argument("--device", default=None)
    parser.add_argument("--trials", type=int, default=None)
    parser.add_argument("--skip-controls", action="store_true")
    parser.add_argument("--report-only", action="store_true")
    args = parser.parse_args(argv)
    if args.report_only:
        render_existing(args.config)
    else:
        run_all(args.config, args.device, args.trials, not args.skip_controls)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
