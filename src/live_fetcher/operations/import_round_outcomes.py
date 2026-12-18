"""Validate reviewed two-round outcome evidence and optionally append it."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from ..dashboard.round_evaluation import validate_round_outcome
from .runtime import make_storage


def validate_file(path: Path) -> tuple[list[dict], list[dict]]:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise ValueError("outcome evidence file must be readable JSON") from error
    if not isinstance(raw, list):
        raise ValueError("outcome evidence must be a JSON array")
    accepted, rejected = [], []
    for index, row in enumerate(raw):
        normalized, reason = validate_round_outcome(row)
        if reason:
            rejected.append({"index": index, "reason": reason})
        else:
            accepted.append(normalized)
    identities = [(row["contract_version"], row["trade_date"], row["symbol"], row["task"], row["round"])
                  for row in accepted]
    if len(set(identities)) != len(identities):
        raise ValueError("outcome evidence contains duplicate logical slots")
    return accepted, rejected


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path, help="JSON array of round outcome records with full provenance")
    parser.add_argument("--apply", action="store_true", help="append validated records to configured Supabase")
    args = parser.parse_args(argv)
    try:
        accepted, rejected = validate_file(args.input)
        if rejected:
            print(json.dumps({"status": "rejected", "invalid": rejected}, sort_keys=True))
            return 2
        if args.apply:
            storage = make_storage()
            from .dispatch import execution_owner
            with execution_owner(global_storage=storage):
                results = [storage.record_prediction_round_outcome(row) for row in accepted]
        else:
            results = []
        print(json.dumps({"status": "applied" if args.apply else "validated", "count": len(accepted),
                          "results": results}, sort_keys=True))
        return 0
    except (ValueError, RuntimeError) as error:
        print(json.dumps({"status": "error", "error": str(error)}, sort_keys=True))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
