"""Stage dispatch and exit codes (protocol 12.2, core_structure section 4).

One entry point, one stage per invocation:

    python -m src.task3.versions3.pipeline <stage> --config <frozen.yaml> [--run-id <RUN_ID>]

``runtime.enforce()`` is the first statement of :func:`main` and runs *before*
the stage module is imported, because the thread-count variables it pins are
only read by the BLAS backend at import time (core_structure section 8). That is
why this module imports nothing heavier than the standard library at the top.

Every deliberate stop maps to the exit code of its exception class
(``errors.py``): a caller can tell a pin mismatch (2) from a failed gate (3)
without parsing the message.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path
from typing import Sequence

from . import runtime as runtime_module
from .errors import ContractError, Task3Error, exit_code_for
from .paths import STAGES

IMPLEMENTED_STAGES: tuple[str, ...] = ("build", "audit", "develop")
STAGE_OWNER: dict[str, str] = {
    "confirm-predict": "M10",
    "confirm-score": "M10",
    "deploy-predict": "M10",
}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m src.task3.versions3.pipeline",
        description="Task 3 v3 pipeline — one stage per invocation (protocol 12.2).",
    )
    parser.add_argument("stage", choices=list(STAGES), help="stage of protocol 12.2")
    parser.add_argument("--config", required=True, help="path to frozen_task3_v3.yaml")
    parser.add_argument(
        "--run-id",
        default=None,
        help="RUN_ID to write; generated from the code hash when omitted",
    )
    parser.add_argument(
        "--parent-run-id", default=None, help="RUN_ID of the stage this one consumes"
    )
    parser.add_argument("--root", default=None, help="repository root (default: detected)")
    parser.add_argument(
        "--artifacts-root", default=None, help="artifact root (default: <root>/artifacts/task3/v3)"
    )
    parser.add_argument(
        "--symbol",
        action="append",
        dest="symbols",
        default=None,
        help="restrict the run to one symbol; repeatable",
    )
    parser.add_argument(
        "--feature-set", default="FS1", help="registered feature set to build (03a 5.5)"
    )
    parser.add_argument(
        "--max-trade-date",
        default=None,
        help="last trade date to read; defaults to the seal boundary (protocol 3.9)",
    )
    parser.add_argument("--trade-date", default=None, help="deploy-predict trade date")
    parser.add_argument(
        "--nc2-window-days",
        type=int,
        default=None,
        help="days at the end of the sample that NC2 perturbs (audit; default 30)",
    )
    parser.add_argument("--config-id", default=None, help="registered develop config, e.g. C05")
    parser.add_argument(
        "--model-variant", default=None, help="registered history variant for develop"
    )
    parser.add_argument("--actor", default=None, help="validation-ledger actor for develop")
    parser.add_argument("--reason", default=None, help="validation-ledger reason for develop")
    return parser


def _dispatch(args: argparse.Namespace, fingerprint: runtime_module.RuntimeFingerprint) -> dict:
    if args.stage not in IMPLEMENTED_STAGES:
        raise ContractError(
            "stage is not implemented yet",
            first_bad_key=args.stage,
            expected=list(IMPLEMENTED_STAGES),
            actual=f"{args.stage} arrives with module {STAGE_OWNER.get(args.stage, '?')}",
        )
    if args.stage == "audit":
        return _dispatch_audit(args, fingerprint)
    if args.stage == "develop":
        return _dispatch_develop(args, fingerprint)

    from .seal import SEAL_BOUNDARY
    from .stages import build as build_stage

    if args.parent_run_id is not None:
        raise ContractError(
            "stage build has no parent run",
            first_bad_key="--parent-run-id",
            expected="omitted for build (core_structure section 4)",
            actual=args.parent_run_id,
        )
    return build_stage.run(
        args.config,
        run_id=args.run_id,
        root=Path(args.root) if args.root else None,
        artifacts_root=Path(args.artifacts_root) if args.artifacts_root else None,
        symbols=args.symbols,
        feature_set=args.feature_set,
        max_trade_date=(
            date.fromisoformat(args.max_trade_date) if args.max_trade_date else SEAL_BOUNDARY
        ),
        fingerprint=fingerprint,
    )


def _dispatch_audit(
    args: argparse.Namespace, fingerprint: runtime_module.RuntimeFingerprint
) -> dict:
    """Stage ``audit`` consumes exactly one ``build`` run (core_structure 4)."""
    from .stages import audit as audit_stage

    if args.parent_run_id is None:
        raise ContractError(
            "stage audit needs the build run it audits",
            first_bad_key="--parent-run-id",
            expected="the RUN_ID of a build run",
            actual="missing",
        )
    if args.max_trade_date is not None:
        raise ContractError(
            "the audit window comes from the parent run, not from the command line",
            first_bad_key="--max-trade-date",
            expected="omitted for audit; the parent manifest fixes the bound",
            actual=args.max_trade_date,
        )
    if args.symbols:
        raise ContractError(
            "an audit covers every symbol of the run it audits",
            first_bad_key="--symbol",
            expected="omitted for audit (protocol 10.1: both symbols)",
            actual=args.symbols,
        )
    extra = {} if args.nc2_window_days is None else {"window_days": args.nc2_window_days}
    return audit_stage.run(
        args.config,
        parent_run_id=args.parent_run_id,
        run_id=args.run_id,
        root=Path(args.root) if args.root else None,
        artifacts_root=Path(args.artifacts_root) if args.artifacts_root else None,
        fingerprint=fingerprint,
        **extra,
    )


def _dispatch_develop(
    args: argparse.Namespace, fingerprint: runtime_module.RuntimeFingerprint
) -> dict:
    """Stage ``develop`` runs one ledgered candidate tuple."""
    from .stages import develop as develop_stage

    required = {
        "--parent-run-id": args.parent_run_id,
        "--symbol": None if not args.symbols else args.symbols[0],
        "--config-id": args.config_id,
        "--model-variant": args.model_variant,
        "--actor": args.actor,
        "--reason": args.reason,
    }
    missing = [name for name, value in required.items() if value is None]
    if missing:
        raise ContractError(
            "stage develop needs one complete governed candidate identity",
            first_bad_key=missing[0],
            expected=list(required),
            actual="missing",
        )
    if len(args.symbols) != 1:
        raise ContractError(
            "stage develop scores one symbol per run",
            first_bad_key="--symbol",
            expected="exactly one",
            actual=args.symbols,
        )
    if args.max_trade_date is not None or args.trade_date is not None:
        raise ContractError(
            "develop inherits its bounded window from the audited build",
            first_bad_key="--max-trade-date" if args.max_trade_date else "--trade-date",
            expected="omitted for develop",
            actual=args.max_trade_date or args.trade_date,
        )
    if args.nc2_window_days is not None:
        raise ContractError(
            "NC2 window belongs to audit, not develop",
            first_bad_key="--nc2-window-days",
            expected="omitted for develop",
            actual=args.nc2_window_days,
        )
    return develop_stage.run(
        args.config,
        parent_run_id=args.parent_run_id,
        symbol=args.symbols[0],
        config_id=args.config_id,
        model_variant=args.model_variant,
        actor=args.actor,
        reason=args.reason,
        run_id=args.run_id,
        root=Path(args.root) if args.root else None,
        artifacts_root=Path(args.artifacts_root) if args.artifacts_root else None,
        fingerprint=fingerprint,
    )


def main(argv: Sequence[str] | None = None) -> int:
    fingerprint = runtime_module.enforce()
    args = build_parser().parse_args(argv)
    try:
        summary = _dispatch(args, fingerprint)
    except Task3Error as error:
        print(json.dumps(error.to_record(), indent=2, sort_keys=True), file=sys.stderr)
        return exit_code_for(error)
    printed = {
        "stage": args.stage,
        "run_id": summary["run_id"],
        "run_dir": summary["run_dir"],
        "artifacts": summary["artifacts"],
    }
    for key in ("parent_run_id", "verdict", "gates"):
        if key in summary:
            printed[key] = summary[key]
    print(json.dumps(printed, indent=2, sort_keys=True))
    return 0
