"""Score the Task 2 afternoon shadow forecast before 13:00 Bangkok time."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
import torch

from ..build_session_stft import MINUTE, TIMEZONE
from .data import endpoint_prices
from .predict_live import BAR_COLUMNS, CANDIDATES, candidate_score, load_checkpoint, observed_snapshot, signed_map


CONTRACT_PATH = CANDIDATES / "afternoon_1259.json"
ARTIFACTS = CANDIDATES.parent / "artifacts" / "afternoon_1259"
PACKAGE = CANDIDATES / "afternoon_morning_1259"
CONTEXT_COLUMNS = ("morning_log_return", "morning_realized_volatility")


def load_contract() -> dict:
    return json.loads(CONTRACT_PATH.read_text(encoding="utf-8"))


def morning_features(observed: pd.DataFrame, symbol: str, date: str, contract: dict
                     ) -> tuple[np.ndarray, pd.DataFrame] | None:
    """Use the same morning-only inputs for training and live inference."""
    if observed.empty:
        return None
    bounds = contract["morning"]
    clock = observed["timestamp"].str[11:16]
    end = observed["bar_end"].str[11:16]
    morning = observed.loc[observed["timestamp"].str[:10].eq(date)
                           & clock.ge(bounds["entry"]) & end.le(bounds["exit"])].sort_values("bar_end")
    if morning.empty:
        return None
    dates = np.asarray([date])
    prices = endpoint_prices(morning, bounds, dates).iloc[0]
    if prices.isna().any():
        return None
    ends = pd.DatetimeIndex(pd.to_datetime(morning["bar_end"], utc=True))
    contiguous = (ends[1:] - ends[:-1]) == MINUTE
    returns = np.diff(np.log(morning["close"].to_numpy(dtype=float)))[contiguous]
    cutoff = pd.Timestamp(f"{date}T{contract['cutoff']}", tz=TIMEZONE)
    spec = {"symbol": symbol, "spectrogram": contract["spectrogram"],
            "label_and_execution_sessions": {"morning": bounds}}
    spectrum = signed_map(morning, dates, "afternoon", cutoff, spec)
    if spectrum is None:
        return None
    context = pd.DataFrame([[np.log(prices["close"] / prices["open"]), np.linalg.norm(returns)]],
                           columns=CONTEXT_COLUMNS)
    return spectrum, context


def predict_afternoon(bars: pd.DataFrame, *, symbol: str, date: str, as_of: str, device: torch.device,
                      artifacts: Path = PACKAGE) -> dict:
    contract = load_contract()
    spec = contract["models"].get(symbol)
    if spec is None or pd.Timestamp(date).date().isoformat() != date:
        raise ValueError("Expected a supported symbol and a YYYY-MM-DD trading date")
    current = pd.Timestamp(as_of)
    cutoff = pd.Timestamp(f"{date}T{contract['cutoff']}", tz=TIMEZONE)
    deadline = pd.Timestamp(f"{date}T{contract['submit_before']}", tz=TIMEZONE)
    if current.tzinfo is None or not cutoff <= current < deadline:
        raise ValueError("As-of time must be timezone-aware and in [12:59, 13:00) Bangkok time")

    manifest = json.loads((artifacts / "manifest.json").read_text(encoding="utf-8"))
    if manifest["contract"] != contract:
        raise ValueError("Afternoon checkpoint manifest does not match the active contract")
    model = manifest["models"][symbol]
    result = {
        "mode": "shadow", "contract": contract["contract_id"], "candidate": model["candidate"],
        "target_kind": contract["target_kind"], "symbol": symbol, "date": date, "session": "afternoon",
        "as_of": current.isoformat(), "cutoff": cutoff.isoformat(), "submit_before": deadline.isoformat(),
        "entry": pd.Timestamp(f"{date}T{contract['afternoon']['entry']}", tz=TIMEZONE).isoformat(),
    }
    observed = observed_snapshot(bars, symbol, np.asarray([date]), cutoff)
    inputs = morning_features(observed, symbol, date, contract)
    if inputs is None:
        return {**result, "status": "no_signal", "reason": "insufficient_morning_history", "decision": None}

    spectrum, context = inputs
    checkpoints = [load_checkpoint(artifacts / name, digest, device)
                   for name, digest in model["checkpoint_sha256"].items()]
    if len(checkpoints) != len(contract["training"]["seeds"]):
        raise ValueError("Unexpected number of afternoon checkpoints")
    score = candidate_score(spectrum, context, checkpoints, device, spectrum.shape[-1])
    threshold = spec["threshold"]
    return {**result, "status": "forecast", "input": "morning_signed_stft", "score_up": score,
            "threshold": threshold, "decision": "Up" if score >= threshold else "Not Up"}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--symbol", required=True, choices=("ADVANC", "KBANK"))
    parser.add_argument("--date", required=True, help="Scheduled trading date, YYYY-MM-DD")
    parser.add_argument("--as-of", required=True, help="Timezone-aware decision time")
    parser.add_argument("--bars", required=True, type=Path)
    parser.add_argument("--artifacts", default=PACKAGE, type=Path)
    parser.add_argument("--device", choices=("cpu", "cuda"), default="cpu")
    args = parser.parse_args()
    try:
        bars = pd.read_csv(args.bars, usecols=BAR_COLUMNS, dtype={"is_complete": bool, "is_imputed": bool})
        result = predict_afternoon(bars, symbol=args.symbol, date=args.date, as_of=args.as_of,
                                   device=torch.device(args.device), artifacts=args.artifacts)
    except (KeyError, OSError, RuntimeError, ValueError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, allow_nan=False))


if __name__ == "__main__":
    main()
