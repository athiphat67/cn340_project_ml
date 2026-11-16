"""``python -m src.task3.versions4.pipeline.m3 eda --config <path>``."""

from __future__ import annotations

import argparse
import hashlib
from datetime import datetime, timezone
from pathlib import Path

from .config import load_config
from .eda import run


def main() -> int:
    parser = argparse.ArgumentParser(prog="m3")
    parser.add_argument("command", choices=["eda"])
    parser.add_argument("--config", required=True, type=Path)
    args = parser.parse_args()

    cfg = load_config(args.config)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    run_id = f"{stamp}-{hashlib.sha256(cfg.config_sha256.encode()).hexdigest()[:6]}"
    out = run(cfg, run_id)
    print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
