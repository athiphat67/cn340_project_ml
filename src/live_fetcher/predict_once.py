"""Run the prediction contract once from a Python 3.11 shell."""

from __future__ import annotations

import argparse
from datetime import UTC, date, datetime
import json

from .prediction_runner import run_prediction_batch
from .model_adapters import build_default_providers
from .runtime import make_storage


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--origin-date", type=date.fromisoformat)
    parser.add_argument("--as-of", help="timezone-aware ISO timestamp; defaults to now")
    parser.add_argument("--dry-run", action="store_true", help="build all rows without writing Supabase")
    args = parser.parse_args()
    if args.as_of and not args.dry_run:
        parser.error("--as-of is allowed only with --dry-run; live writes must use the real clock")
    as_of = datetime.fromisoformat(args.as_of.replace("Z", "+00:00")) if args.as_of else datetime.now(UTC)
    result = run_prediction_batch(
        make_storage(),
        now=as_of,
        origin_trade_date=args.origin_date,
        dry_run=args.dry_run,
        providers=build_default_providers(),
    )
    print(json.dumps(result, indent=2, ensure_ascii=False, default=str))
    return 0 if result["status"] in {"ok", "degraded"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
