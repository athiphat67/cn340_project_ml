"""CLI for the one-shot Task 2 v3 final historical test."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from .final_test import evaluate_once, verify_existing


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Evaluate all frozen Task 2 v3 candidates once")
    parser.add_argument(
        "--config", default=str(Path(__file__).with_name("config_task2_comparison.yaml"))
    )
    parser.add_argument("--verify-existing", action="store_true")
    args = parser.parse_args(argv)
    result = verify_existing(args.config) if args.verify_existing else evaluate_once(args.config)
    print(json.dumps(result, indent=2, default=str))
    return 0 if result.get("pass", True) else 1


if __name__ == "__main__":
    raise SystemExit(main())
