"""CLI of the M4 path: ``run``.

One command. The config decides whether this is the rehearsal on the training
prefix or a scoring run, and ``config.load_config`` decides whether the registry
behind it is signed well enough for that.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from ..m2.gates import GateFailure
from ..snapshot.spec import SnapshotError
from .config import load_config
from .run import run

EXIT_STOPPED = 2


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="m4", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    command = commands.add_parser("run")
    command.add_argument("--config", type=Path, required=True)
    command.add_argument("--resume", type=Path, default=None,
                         help="an existing run directory to continue; blocks it already "
                              "finished are read from disk instead of refitted")
    args = parser.parse_args(argv)

    try:
        report = run(load_config(args.config), resume=args.resume)
    except (SnapshotError, GateFailure) as failure:
        print(json.dumps({"status": "STOPPED", "detail": str(failure)}, ensure_ascii=False))
        return EXIT_STOPPED
    print(json.dumps({"status": "OK", "run_id": report["run_id"], "kind": report["kind"],
                      "blocks": len(report["blocks"]),
                      "symbols": sorted(report["symbols"])}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
