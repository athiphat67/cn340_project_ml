"""Run the audited campaign or an explicitly labeled smoke configuration."""

from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from v3_arch.config import load_config

from .audit import audit_inputs
from .comparison import run_experiment, write_json
from .config import default_config, validate_config
from .reporting import comparison_report


def _run_job(arguments: tuple) -> dict:
    cfg, symbol, architecture, audit = arguments
    return run_experiment(cfg, symbol, architecture, output_dir=cfg["outputs"]["reports_dir"], audit_receipt=audit)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path)
    parser.add_argument("--smoke", action="store_true", help="one trial, one fold, two epochs, one seed; never a full result")
    parser.add_argument("--audit-only", action="store_true")
    parser.add_argument("--jobs", type=int, default=1, choices=[1, 2, 3, 4])
    parser.add_argument("--device", choices=["cuda", "cpu"])
    args = parser.parse_args()
    cfg = load_config(args.config) if args.config else default_config()
    if args.device:
        cfg['training']['device'] = args.device
    if cfg['training']['device'] == 'cuda' and args.jobs != 1:
        parser.error('CUDA uses one worker on this single GPU; choose --jobs 1')
    if args.smoke:
        cfg["run_mode"] = "smoke"
        cfg["comparison"].update(n_trials=1, fold_limit=1)
        cfg["training"].update(max_epochs=2, patience=1)
        cfg["ensemble"]["seeds"] = [42]
        cfg["bootstrap"]["iterations"] = 100
        cfg["outputs"]["reports_dir"] = str(Path(cfg["outputs"]["reports_dir"]) / "smoke")
        cfg["outputs"]["summary_path"] = str(Path(cfg["outputs"]["reports_dir"]) / "SMOKE_REPORT.md")
        cfg["outputs"]["artifacts_dir"] = str(Path(cfg["outputs"]["artifacts_dir"]) / "smoke")
    validate_config(cfg)
    print("Verifying original dataset hashes, row identities, input availability and mutation gates", flush=True)
    audit = audit_inputs(cfg)
    write_json(Path(cfg["outputs"]["reports_dir"]) / "input_audit.json", audit)
    for symbol, record in audit["stocks"].items():
        print(f"{symbol}: {record['train_rows']} train + {record['valid_rows']} validation rows; all input gates passed", flush=True)
    if args.audit_only:
        return
    jobs = [(cfg, symbol, architecture, audit) for symbol in cfg["data"]["symbols"] for architecture in cfg["comparison"]["architectures"]]
    if args.jobs == 1:
        records = [_run_job(job) for job in jobs]
    else:
        with ProcessPoolExecutor(max_workers=args.jobs) as executor:
            records = list(executor.map(_run_job, jobs))
    comparison_report(records, cfg["outputs"]["summary_path"], audit)
    print(f"Summary: {cfg['outputs']['summary_path']}", flush=True)


if __name__ == "__main__":
    main()
