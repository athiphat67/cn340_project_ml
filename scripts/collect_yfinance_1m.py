"""Collect and report the latest 30 calendar days of SET 1-minute Yahoo bars."""

from __future__ import annotations

import argparse
from datetime import date, datetime
import json
from pathlib import Path
import sys
from zoneinfo import ZoneInfo

import yfinance as yf

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.data_ingestion.intraday_1m.collector import collect, write_outputs


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--end-date", type=date.fromisoformat, default=datetime.now(ZoneInfo("Asia/Bangkok")).date(),
                        help="inclusive last date; defaults to today in Asia/Bangkok and must be within Yahoo's 30-day window")
    parser.add_argument("--raw-root", type=Path, default=Path("data/raw/yfinance_1m"))
    parser.add_argument("--output-dir", type=Path, default=Path("outputs/set_intraday"))
    args = parser.parse_args()

    rows, result = collect(yf.download, end_date=args.end_date, raw_root=args.raw_root)
    write_outputs(rows, result, args.output_dir)
    manifest = result["manifest"]
    print(json.dumps({
        "requested_start": manifest["requested_start"],
        "requested_end_inclusive": manifest["requested_end_inclusive"],
        "retrieved_at": manifest["retrieved_at"],
        "bars_by_symbol": {symbol: details["valid_session_bars"] for symbol, details in manifest["symbols"].items()},
        "coverage": manifest["coverage"],
        "raw_run_dir": manifest["raw_run_dir"],
        "output_dir": str(args.output_dir),
        "warning": manifest["warning"],
    }, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
