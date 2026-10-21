"""Run the configured-target comparison and write its latest predictions."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import pandas as pd

from v3_arch.config import load_config

from .comparison import (
    MODELS,
    choose_winners,
    deployment_gates,
    run_candidate,
    write_combined_report,
)
from .leakage_audit import audit_raw_symbols
from .predict import predict_winners
from .target import configured_target


DEFAULT_CONFIG = Path(__file__).with_name("config_task2_next_day.yaml")


def _audit(cfg: dict, symbol: str) -> dict:
    data_cfg = cfg["data"]
    raw_by_symbol = {
        source_symbol: pd.read_parquet(
            Path(data_cfg["master_dir"]) / data_cfg["master_files"][source_symbol]
        )
        for source_symbol in data_cfg["symbols"]
    }
    report = audit_raw_symbols(raw_by_symbol, symbol, target_name=configured_target(cfg))
    path = Path(cfg["outputs"]["reports_dir"]) / f"leakage_audit_{symbol}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    markdown = [
        f"# Structural Leakage Audit: {symbol} ({configured_target(cfg)})",
        "",
        f"**Result:** {'PASS' if report['pass'] else 'FAIL'}",
        "",
        "| Gate | Result |",
        "|---|---|",
        f"| Post-cutoff feature invariance | {report['post_cutoff_feature_invariant']} |",
        f"| Per-source cutoff invariance | {report['post_cutoff_feature_invariant_by_source']} |",
        f"| Official close visible one session later | {report['official_close_visible_next_session_by_source']} |",
        f"| Target final-close sensitivity | {report['target_close_sensitive']} |",
        f"| Next-session opening-price sensitivity | {report['future_open_target_sensitive']} |",
        f"| Current close excluded from next-session target | {report['current_close_target_invariant']} |",
        f"| Future prices excluded from current inputs | {report['future_price_features_invariant']} |",
        f"| Configured outcome date alignment | {report['target_alignment']} |",
        f"| Closing label follows feature cutoff | {report['target_close_after_feature_cutoff']} |",
        "",
        "## Violations",
        "",
        *([f"- {item}" for item in report["violations"]] or ["- None"]),
    ]
    path.with_suffix(".md").write_text("\n".join(markdown) + "\n", encoding="utf-8")
    if not report["pass"]:
        raise RuntimeError(f"leakage audit failed for {symbol}: {report['violations']}")
    return report


def run_all(
    config_path: str | Path,
    device: str | None = None,
    trials: int | None = None,
    controls: bool = True,
) -> list[dict]:
    cfg = load_config(config_path)
    for symbol in cfg["data"]["symbols"]:
        print(f"[{symbol}] structural leakage audit: {configured_target(cfg)}")
        _audit(cfg, symbol)

    records = []
    for model in MODELS:
        for symbol in cfg["data"]["symbols"]:
            print(f"[{symbol}/{model}] selection, tuning, eight expanding folds, test, refit")
            records.append(
                run_candidate(config_path, symbol, model, device, trials, controls)
            )

    report_path = Path(cfg["outputs"]["comparison_report_path"])
    write_combined_report(records, report_path)
    winners = choose_winners(records)
    winner_path = Path(cfg["outputs"]["winner_manifest_path"])
    winner_path.write_text(json.dumps(winners, indent=2), encoding="utf-8")
    gates = deployment_gates(records, winners)
    deployment_path = winner_path.with_name("deployment_gate.json")
    deployment_path.write_text(json.dumps(gates, indent=2), encoding="utf-8")
    predictions = predict_winners(config_path, winners, gates)
    prediction_path = Path(cfg["outputs"]["predictions_path"])
    prediction_path.parent.mkdir(parents=True, exist_ok=True)
    predictions.to_csv(prediction_path, index=False)
    print(f"wrote {report_path}")
    print(f"wrote {prediction_path}")
    return records


def render_existing(config_path: str | Path) -> list[dict]:
    cfg = load_config(config_path)
    reports_dir = Path(cfg["outputs"]["reports_dir"])
    records = [
        json.loads((reports_dir / f"comparison_{symbol}_{model}.json").read_text(encoding="utf-8"))
        for model in MODELS
        for symbol in cfg["data"]["symbols"]
    ]
    if any(record.get("target") != configured_target(cfg) for record in records):
        raise ValueError("saved report target differs from the requested target; retrain first")
    write_combined_report(records, cfg["outputs"]["comparison_report_path"])
    return records


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Task 2 target-configured expanding comparison")
    parser.add_argument("--config", default=str(DEFAULT_CONFIG))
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
