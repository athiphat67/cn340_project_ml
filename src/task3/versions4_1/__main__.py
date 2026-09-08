"""CLI for the v4.1 tick-classification PoC."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from .config import load_config
from .run import run


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    args = parser.parse_args()
    report = run(load_config(args.config))
    print(json.dumps({"status": report["status"], "run_id": report["run_id"],
                      "decision": report["decision"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

