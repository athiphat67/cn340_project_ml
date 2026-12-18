"""Run the prediction contract once from the configured source-safe input."""

from __future__ import annotations

import argparse
from datetime import UTC, date, datetime
import json

from ..prediction.prediction_runner import run_prediction_batch, run_round_batch
from ..prediction.model_adapters import build_default_providers_safely
from ..prediction.batch_e_adapters import build_batch_e_registry
from ..manual.mt5_import import MT5_SOURCE
from .runtime import make_storage, two_round_runtime_enabled


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--origin-date", type=date.fromisoformat)
    parser.add_argument("--as-of", help="timezone-aware ISO timestamp; defaults to now")
    parser.add_argument("--dry-run", action="store_true", help="build all rows without writing Supabase")
    parser.add_argument("--input-source", choices=("oanor_set", MT5_SOURCE), default="oanor_set")
    parser.add_argument("--contract", choices=("legacy", "two-round"),
                        default="two-round" if two_round_runtime_enabled() else "legacy")
    parser.add_argument("--round", choices=("morning", "afternoon"))
    args = parser.parse_args()
    if args.as_of and not args.dry_run:
        parser.error("--as-of is allowed only with --dry-run; live writes must use the real clock")
    if args.contract == "two-round":
        if args.origin_date and not args.dry_run:
            parser.error("--origin-date is allowed only for offline two-round replay")
        if args.input_source != "oanor_set":
            parser.error("two-round inputs are supplied through the snapshot interface")
        storage = None if args.dry_run else make_storage()
        result = run_round_batch(
            registry=build_batch_e_registry(),
            provider=storage,
            rounds=(args.round,) if args.round else None,
            trade_date=args.origin_date,
            execution_mode="REPLAY" if args.dry_run else "LIVE",
            now=datetime.fromisoformat(args.as_of.replace("Z", "+00:00")) if args.as_of else None,
            storage=storage,
        )
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return 0
    if args.round:
        parser.error("--round requires --contract two-round")
    as_of = datetime.fromisoformat(args.as_of.replace("Z", "+00:00")) if args.as_of else datetime.now(UTC)
    result = run_prediction_batch(
        make_storage(),
        now=as_of,
        origin_trade_date=args.origin_date,
        dry_run=args.dry_run,
        providers=build_default_providers_safely(),
        input_source=args.input_source,
        execution_mode=(
            "REPLAY" if args.dry_run
            else "MANUAL_RECOVERY" if args.input_source == MT5_SOURCE
            else "LIVE"
        ),
    )
    print(json.dumps(result, indent=2, ensure_ascii=False, default=str))
    return 0 if result["status"] in {"ok", "degraded"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
