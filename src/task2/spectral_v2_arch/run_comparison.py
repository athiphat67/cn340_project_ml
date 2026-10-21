"""Explicitly run the input audit, smoke verification or approved full campaign."""
from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from cnn_arch.comparison import write_json
from v3_arch.config import load_config
from .config import default_config,smoke_config,validate_config
from .audit import audit_inputs
from .comparison import run_experiment
from .reporting import comparison_report
from .benchmark import profile_runtime
from .runtime import resolve_device


def _job(arguments):
    cfg,symbol,audit = arguments
    return run_experiment(cfg,symbol,output_dir=cfg['outputs']['reports_dir'],audit_receipt=audit)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config',type=Path)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--audit-only',action='store_true')
    mode.add_argument('--smoke',action='store_true')
    mode.add_argument('--full',action='store_true',help='4000 new trials; requires explicit full-campaign approval')
    parser.add_argument('--jobs',type=int,default=1,choices=[1,2])
    parser.add_argument('--device',choices=['cpu','cuda','auto'])
    args = parser.parse_args()
    cfg = load_config(args.config) if args.config else default_config()
    if args.device:
        cfg['training']['device'] = args.device
    device = resolve_device(cfg)
    if device.type=='cuda' and args.jobs!=1:
        parser.error('CUDA uses one worker on this single GPU; choose --jobs 1')
    for key in ('reports_dir','artifacts_dir'):
        cfg['outputs'][key] = str(Path(cfg['outputs'][key])/device.type)
    summary = Path(cfg['outputs']['summary_path'])
    cfg['outputs']['summary_path'] = str(summary.with_name(f'{summary.stem}_{device.type}{summary.suffix}'))
    if args.smoke:
        cfg = smoke_config(cfg)
    validate_config(cfg)
    audit = audit_inputs(cfg)
    root = Path(cfg['outputs']['reports_dir'])
    write_json(root/'input_audit.json',audit)
    if args.audit_only:
        print('All new representations preserve original rows, folds and cutoff contracts',flush=True)
        return
    jobs = [(cfg,symbol,audit) for symbol in cfg['data']['symbols']]
    if args.jobs==1:
        results = [_job(job) for job in jobs]
    else:
        with ProcessPoolExecutor(max_workers=args.jobs) as executor:
            results = list(executor.map(_job,jobs))
    benchmark = profile_runtime(cfg,audit) if args.smoke else None
    if benchmark:
        write_json(root/'runtime_profile.json',benchmark)
    comparison_report(results,cfg['outputs']['summary_path'],audit,benchmark)
    print(f"Summary: {cfg['outputs']['summary_path']}",flush=True)


if __name__=='__main__':
    main()
