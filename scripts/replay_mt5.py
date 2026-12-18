"""Validate an MT5 folder and write the twelve-slot, no-value Emergency Run A ledger."""

from __future__ import annotations

import argparse
from datetime import date, datetime
import json
from pathlib import Path
import sys
from zoneinfo import ZoneInfo

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.live_fetcher.manual.mt5_replay import build_run_a_records, load_mt5_directory, run_a_manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-dir", type=Path, default=Path("data/raw/mt5/2026-09-28"))
    parser.add_argument("--trading-date", type=date.fromisoformat, default=date(2026, 9, 28))
    parser.add_argument("--source-timezone", default="Asia/Bangkok")
    parser.add_argument("--output-dir", type=Path, default=Path("outputs/predictions/2026-09-28"))
    args = parser.parse_args()

    generated = datetime.now(ZoneInfo("Asia/Bangkok"))
    report = load_mt5_directory(args.input_dir, args.trading_date, source_timezone=args.source_timezone)
    records = build_run_a_records(Path.cwd(), args.trading_date, report, generated_at=generated)
    manifest = run_a_manifest(args.trading_date, generated, report, records)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    for name, payload in (("predictions.json", records), ("manifest.json", manifest)):
        target = args.output_dir / name
        temporary = target.with_suffix(target.suffix + ".tmp")
        temporary.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        temporary.replace(target)
    print(json.dumps({
        "run_id": "run_a", "trading_date": args.trading_date.isoformat(),
        "predictions_path": str(args.output_dir / "predictions.json"),
        "manifest_path": str(args.output_dir / "manifest.json"),
        "record_count": len(records), "status_counts": manifest["status_counts"],
        "max_bar_end_by_symbol": {symbol: value for symbol, value in report["max_end_by_symbol"].items()},
        "missing_m1_by_symbol": {
            symbol: detail["missing_m1_minutes_observed_grid_only_count"]
            for symbol, detail in report["quality_by_symbol"].items()
        },
        "supabase_written": False,
    }, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
