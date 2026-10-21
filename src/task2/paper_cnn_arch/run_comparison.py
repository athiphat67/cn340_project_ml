"""Explicit audit, smoke or full run on a single GPU; no implicit campaign."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
from pathlib import Path
import re

import optuna
import torch

from cnn_arch.comparison import write_json
from cnn_arch.data import original_history
from spectral_v2_arch.runtime import resolve_device, runtime_info
from v3_arch.config import config_hash, load_config

from .comparison import implementation_hash, run_model
from .config import default_config, smoke_config, validate_config
from .data import audit_inputs, prepare_data
from .reporting import comparison_report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--audit-only", action="store_true")
    mode.add_argument("--smoke", action="store_true")
    mode.add_argument("--full", action="store_true", help="960 tuning fits plus 144 seeded outer fits; separately authorize the run")
    parser.add_argument("--device", choices=["cuda", "cpu"], default=None)
    parser.add_argument("--run-name", help="fresh output directory name; existing runs are never overwritten")
    args = parser.parse_args()
    cfg = load_config(args.config) if args.config else default_config()
    if args.device:
        cfg["training"]["device"] = args.device
    cfg["run_mode"] = "audit" if args.audit_only else "full"
    if args.smoke:
        cfg = smoke_config(cfg)
    validate_config(cfg)
    device = resolve_device(cfg)
    torch.set_num_threads(cfg["training"]["torch_threads"])
    name = args.run_name or f"{cfg['run_mode']}-{datetime.now(timezone.utc):%Y%m%dT%H%M%S%fZ}"
    if not re.fullmatch(r"[A-Za-z0-9_-]+", name):
        parser.error("run-name must be a simple directory name")
    reports = Path(cfg["outputs"]["reports_dir"]) / device.type / name
    artifacts = Path(cfg["outputs"]["artifacts_dir"]) / device.type / name
    if reports.exists() or artifacts.exists():
        parser.error("run directory exists; choose a fresh run-name")
    source_hash = implementation_hash()
    print(f"Device: {device}; mode: {cfg['run_mode']}; building development inputs", flush=True)
    combined, hashes = original_history(cfg)
    datasets, audits = {}, []
    for symbol in cfg["data"]["symbols"]:
        datasets[symbol] = prepare_data(combined, symbol, cfg)
        audits.append(audit_inputs(datasets[symbol], combined, cfg))
        print(f"{symbol}: {len(datasets[symbol].y)} development rows; cutoff/future mutation audit passed", flush=True)
    reports.mkdir(parents=True)
    artifacts.mkdir(parents=True)
    manifest = {"configuration": cfg, "config_hash": config_hash(cfg), "implementation_hash": source_hash,
                "input_hashes": hashes, "runtime": runtime_info(cfg), "audits": audits,
                "test_scored": False, "complete": False, "run_mode": cfg["run_mode"]}
    write_json(reports / "manifest.json", manifest)
    if args.audit_only:
        print(f"Audit: {reports / 'manifest.json'}", flush=True)
        return
    optuna.logging.set_verbosity(optuna.logging.WARNING)
    results = []
    for symbol, data in datasets.items():
        for architecture in cfg["comparison"]["architectures"]:
            print(f"Training {symbol} / {architecture} on {device}", flush=True)
            results.append(run_model(data, architecture, cfg, reports, artifacts, hashes))
            print(f"Finished {symbol} / {architecture}; saved-model restoration passed", flush=True)
    if implementation_hash() != source_hash:
        raise RuntimeError("source changed during campaign; completion not recorded")
    # Re-read hashes without any model/test scoring to prove input immutability.
    from cnn_arch.data import file_hash
    reference = load_config(cfg["reference_config_path"])
    for split, filename in reference["data"]["split_files"].items():
        if file_hash(Path(reference["data"]["split_dir"]) / filename) != hashes[split]:
            raise RuntimeError("original dataset changed during campaign")
    comparison_report(results, reports / "SUMMARY.md", cfg)
    manifest.update(complete=all(r["complete"] for r in results), execution_finished=True,
                    input_hashes_verified_after_run=True, results=[f"{r['symbol']}_{r['architecture']}.json" for r in results])
    write_json(reports / "manifest.json", manifest)
    print(f"Summary: {reports / 'SUMMARY.md'}", flush=True)


if __name__ == "__main__":
    main()
