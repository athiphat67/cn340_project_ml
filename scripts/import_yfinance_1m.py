"""Validate cached Yahoo 1-minute CSVs; require --apply to write Supabase."""

from __future__ import annotations

import argparse
from pathlib import Path
import json
import os
import sys

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.data_ingestion.intraday_1m.supabase_import import (
    import_to_supabase,
    prepare_import,
)
from src.live_fetcher.market_data.supabase_storage import SupabaseStorage


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True,
                        help="raw Yahoo run manifest.json")
    parser.add_argument("--csv-dir", type=Path, default=Path("outputs/set_intraday"),
                        help="directory containing ADVANC_M1.csv and KBANK_M1.csv")
    parser.add_argument("--apply", action="store_true",
                        help="append validated bars to Supabase; default is dry-run")
    parser.add_argument("--target", choices=("hosted", "local"), default="hosted",
                        help="hosted uses SUPABASE_URL/SUPABASE_SERVICE_ROLE_KEY; "
                             "local uses the loopback Local-First database")
    args = parser.parse_args()

    try:
        rows, report = prepare_import(args.manifest, args.csv_dir)
        appended = None
        if args.apply:
            if args.target == "local":
                from src.live_fetcher.operations.local_data import local_storage
                storage = local_storage()
            else:
                missing = [name for name in ("SUPABASE_URL", "SUPABASE_SERVICE_ROLE_KEY")
                           if not os.environ.get(name)]
                if missing:
                    parser.error("missing required environment variables: " + ", ".join(missing))
                storage = SupabaseStorage(os.environ["SUPABASE_URL"], os.environ["SUPABASE_SERVICE_ROLE_KEY"])
            appended = import_to_supabase(rows, storage=storage)
    except (OSError, ValueError, RuntimeError) as error:
        parser.exit(1, f"Import validation failed: {type(error).__name__}: {error}\n")

    result = {**report, "mode": "apply" if args.apply else "dry_run", "target": args.target}
    if appended is not None:
        result["rows_appended"] = appended
    print(json.dumps(result, separators=(",", ":"), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
