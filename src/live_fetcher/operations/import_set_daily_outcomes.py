"""Preview or append verified outcomes from completed public SET sessions."""

from __future__ import annotations

import argparse
from datetime import UTC, date, datetime, timedelta
import json
import os
from zoneinfo import ZoneInfo

from ..market_data.set_daily_outcomes import MAX_TARGET_DAYS, import_set_daily_outcomes
from ..market_data.set_daily_history import SOURCE
from ..market_data.supabase_storage import SupabaseStorage
from ..prediction.prediction_schedule import PRIMARY_SYMBOLS


THAI = ZoneInfo("Asia/Bangkok")


def main() -> None:
    now = datetime.now(THAI)
    default_end = now.date() - timedelta(days=1)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--symbol", choices=PRIMARY_SYMBOLS, action="append")
    parser.add_argument("--start-date", default=(default_end - timedelta(days=MAX_TARGET_DAYS - 1)).isoformat())
    parser.add_argument("--end-date", default=default_end.isoformat())
    parser.add_argument("--apply", action="store_true", help="write preflighted official outcomes to Supabase")
    args = parser.parse_args()
    start_date, end_date = date.fromisoformat(args.start_date), date.fromisoformat(args.end_date)
    storage = None
    if args.apply:
        storage = SupabaseStorage(
            os.environ.get("SUPABASE_URL", ""),
            os.environ.get("SUPABASE_SERVICE_ROLE_KEY", ""),
        )
    reports = import_set_daily_outcomes(
        storage, list(dict.fromkeys(args.symbol or PRIMARY_SYMBOLS)), start_date, end_date,
        dry_run=not args.apply, fetched_at=now.astimezone(UTC),
    )
    print(json.dumps({"source": SOURCE, "reports": reports}, indent=2))


if __name__ == "__main__":
    main()
