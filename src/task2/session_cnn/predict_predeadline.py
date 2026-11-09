"""Score the frozen Task 2 morning candidates before 09:30 Bangkok time."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import pandas as pd
import torch

from ..build_session_stft import TIMEZONE
from .predict_live import BAR_COLUMNS, CANDIDATES, load_manifest, predict


MORNING_CONTRACT = CANDIDATES / "morning_0929.json"


def predict_morning(bars: pd.DataFrame, calendar: pd.Series, *, symbol: str, date: str, as_of: str,
                    device: torch.device) -> dict:
    contract = json.loads(MORNING_CONTRACT.read_text(encoding="utf-8"))
    deadline = pd.Timestamp(f"{date}T{contract['submit_before']}", tz=TIMEZONE)
    current = pd.Timestamp(as_of)
    if current.tzinfo is None or not current < deadline:
        raise ValueError(f"As-of time must be timezone-aware and before {contract['submit_before']} Bangkok time")

    manifest = load_manifest(symbol)
    manifest["label_and_execution_sessions"]["morning"]["cutoff"] = contract["cutoff"]
    result = predict(bars, calendar, manifest, date=date, session="morning", as_of=as_of, device=device)
    return {**result, "contract": contract["contract_id"], "submit_before": deadline.isoformat()}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--symbol", required=True, choices=("ADVANC", "KBANK"))
    parser.add_argument("--date", required=True)
    parser.add_argument("--as-of", required=True, help="Timezone-aware decision time")
    parser.add_argument("--bars", required=True, type=Path)
    parser.add_argument("--calendar", required=True, type=Path)
    parser.add_argument("--device", choices=("cpu", "cuda"), default="cpu")
    args = parser.parse_args()
    try:
        bars = pd.read_csv(args.bars, usecols=BAR_COLUMNS, dtype={"is_complete": bool, "is_imputed": bool})
        calendar = pd.read_csv(args.calendar, usecols=["trade_date"], dtype=str)["trade_date"]
        result = predict_morning(bars, calendar, symbol=args.symbol, date=args.date, as_of=args.as_of,
                                 device=torch.device(args.device))
    except (KeyError, OSError, RuntimeError, ValueError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, allow_nan=False))


if __name__ == "__main__":
    main()
