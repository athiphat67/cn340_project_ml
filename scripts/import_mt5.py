"""Validate one MT5 candle export and optionally stage it in Supabase."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.live_fetcher.manual.mt5_import import Mt5ImportError, load_mt5_bars
from src.live_fetcher.operations.runtime import make_storage


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    parser.add_argument("--timestamp-role", choices=("open", "close"), required=True)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    try:
        bars, report = load_mt5_bars(args.file, timestamp_role=args.timestamp_role)
        if not args.dry_run:
            make_storage().upsert_manual_mt5_bars(bars)
    except Mt5ImportError as error:
        parser.error(str(error))
    print(json.dumps({
        "status": "validated" if args.dry_run else "imported",
        "provider": "mt5", "source_type": "manual_import", "is_live": False,
        "file": str(report.file), "sha256": report.sha256, "rows": report.rows,
        "symbols": report.symbols, "timeframes": report.timeframes, "gaps": report.gaps,
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
