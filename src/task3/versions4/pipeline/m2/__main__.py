"""CLI of the M2 reference path: ``dataset`` / ``run``.

Every input is named explicitly; this tool never searches for a snapshot, picks
the newest registry or falls back to a default symbol or date.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from ..snapshot.spec import SnapshotError
from .config import load_config
from .dataset import build_dataset
from .gates import GateFailure
from .run import run

EXIT_STOPPED = 2


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="m2", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("dataset", "run"):
        command = commands.add_parser(name)
        command.add_argument("--config", type=Path, required=True)
    command = commands.add_parser("close-check")
    command.add_argument("--config", type=Path, required=True)
    command.add_argument("--out", type=Path, required=True,
                         help="run directory to write close_corroboration.json into")
    command = commands.add_parser("screen", help="E8/E9 on the training prefix; reads no target")
    command.add_argument("--config", type=Path, required=True)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        cfg = load_config(args.config)
        if args.command == "dataset":
            data = build_dataset(cfg)
            print(json.dumps(data.build_report, indent=2, ensure_ascii=False, sort_keys=True))
            return 0
        if args.command == "screen":
            from .run import run_id
            from .screen import write as write_screen

            path = write_screen(cfg, run_id())
            print(f"SCREEN {path} · E8/E9 on {cfg.dev_start}..{cfg.read_end}; no target read")
            return 0
        if args.command == "close-check":
            from .diagnostics import write

            path = write(cfg, args.out)
            print(f"DIAGNOSTIC {path} · reported only; it selects no scoring population")
            return 0
        report = run(cfg)
        print(f"COMPLETE {report['run_id']} · fits={report['fits']} "
              f"gates={len(report['gates'])} arm={report['arm']}")
        return 0
    except (SnapshotError, GateFailure) as error:
        record = (error.to_record() if isinstance(error, SnapshotError)
                  else {"gate": error.gate, "reason": error.reason, "context": error.context})
        print(json.dumps(record, sort_keys=True, default=str), file=sys.stderr)
        return EXIT_STOPPED


if __name__ == "__main__":
    raise SystemExit(main())
