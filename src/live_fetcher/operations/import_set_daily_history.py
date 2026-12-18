"""Read recent rows from SET's public history pages; writes require --apply."""

from __future__ import annotations

import argparse
from datetime import date, datetime
import json
import os
from zoneinfo import ZoneInfo

from ..market_data.set_daily_history import SYMBOLS, default_window, import_daily_histories
from ..market_data.supabase_storage import SupabaseStorage

THAI = ZoneInfo("Asia/Bangkok")


def main() -> None:
    default_start, default_end = default_window(datetime.now(THAI).date())
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--symbol", choices=SYMBOLS, action="append")
    parser.add_argument("--start-date", default=default_start.isoformat())
    parser.add_argument("--end-date", default=default_end.isoformat())
    parser.add_argument("--apply", action="store_true", help="upsert validated rows into Supabase")
    args = parser.parse_args()
    start_date, end_date = date.fromisoformat(args.start_date), date.fromisoformat(args.end_date)
    storage = None
    if args.apply:
        storage = SupabaseStorage(
            os.environ.get("SUPABASE_URL", ""),
            os.environ.get("SUPABASE_SERVICE_ROLE_KEY", ""),
        )
    reports = import_daily_histories(
        storage, list(dict.fromkeys(args.symbol or SYMBOLS)), start_date, end_date,
        dry_run=not args.apply,
    )
    print(json.dumps({"reports": reports}, indent=2))


if __name__ == "__main__":
    main()
