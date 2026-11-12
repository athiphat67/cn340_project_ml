"""Run the frozen ADVANC ResNet-50 before the morning or afternoon deadline."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
import torch

from ..build_session_stft import TIMEZONE
from .resnet_frozen import ResNetTransfer
from .predict_live import BAR_COLUMNS, observed_snapshot
from .resnet_frozen import digest, score_ensemble
from .resnet_frozen import INPUTS, cutoff_maps


PACKAGE = Path(__file__).parent / "live_candidates" / "advanc_resnet50_shadow"
PACKAGE_ID = "task2-advanc-resnet50-close-to-close-shadow-v1"


def load_manifest(package: Path) -> dict:
    manifest = json.loads((package / "manifest.json").read_text(encoding="utf-8"))
    if (manifest["package_id"], manifest["symbol"], manifest["architecture"], manifest["input"],
            manifest["threshold"], manifest["timezone"], manifest["deployment_status"]) != (
            PACKAGE_ID, "ADVANC", "resnet50", "close_to_close", 0.50, TIMEZONE, "shadow"):
        raise ValueError("Unexpected ADVANC shadow manifest")
    return manifest


def decision_times(manifest: dict, date: str, session: str, as_of: str
                   ) -> tuple[pd.Timestamp, pd.Timestamp, pd.Timestamp]:
    if session not in ("morning", "afternoon") or pd.Timestamp(date).date().isoformat() != date:
        raise ValueError("Expected a supported session and a YYYY-MM-DD trading date")
    schedule = manifest["sessions"][session]
    cutoff = pd.Timestamp(f"{date}T{schedule['cutoff']}", tz=TIMEZONE)
    deadline = pd.Timestamp(f"{date}T{schedule['submit_before']}", tz=TIMEZONE)
    current = pd.Timestamp(as_of)
    if current.tzinfo is None or not cutoff <= current < deadline:
        raise ValueError(f"As-of time must be timezone-aware and in [{schedule['cutoff']}, {schedule['submit_before']}) Bangkok time")
    return cutoff, deadline, current


def history_day(calendar: pd.Series, date: str, session: str) -> str:
    if calendar.isna().any() or not calendar.is_unique or not calendar.is_monotonic_increasing:
        raise ValueError("Trading calendar dates must be nonempty, unique and sorted")
    dates = pd.to_datetime(calendar, format="%Y-%m-%d", errors="raise")
    if not dates.dt.strftime("%Y-%m-%d").eq(calendar).all() or date not in set(calendar):
        raise ValueError("Expected ISO dates and a scheduled trading date")
    if session == "afternoon":
        return date
    prior = calendar.loc[calendar.lt(date)]
    if prior.empty:
        raise ValueError("Supply the previous scheduled SET trading date for a morning forecast")
    return str(prior.iloc[-1])


def load_verified(package: Path, manifest: dict, filename: str) -> dict:
    path = package / filename
    if digest(path) != manifest["file_sha256"][filename]:
        raise ValueError(f"Shadow checkpoint hash mismatch for {filename}")
    return torch.load(path, weights_only=True, map_location="cpu", mmap=True)


@torch.inference_mode()
def predict(bars: pd.DataFrame, calendar: pd.Series, *, date: str, session: str, as_of: str,
            package: Path = PACKAGE, event_cutoff: str | None = None, availability_cutoff: str | None = None) -> dict:
    manifest = load_manifest(package)
    # The central snapshot owns event/receipt admission and the actual run timestamp.
    current = pd.Timestamp(as_of)
    cutoff = pd.Timestamp(event_cutoff or as_of)
    receipt = pd.Timestamp(availability_cutoff or as_of)
    if any(value.tzinfo is None for value in (current, cutoff, receipt)) or cutoff > receipt:
        raise ValueError("Invalid central snapshot boundary")
    deadline = pd.Timestamp(f"{date}T{manifest['sessions'][session]['submit_before']}", tz=TIMEZONE)
    manifest['sessions'][session]['cutoff'] = cutoff.tz_convert(TIMEZONE).strftime('%H:%M:%S')
    manifest['availability_cutoff'] = receipt.isoformat()
    history_date = history_day(calendar, date, session)
    observed = observed_snapshot(bars, manifest["symbol"], np.asarray([history_date]), receipt)
    maps = cutoff_maps(observed, date, history_date, session, manifest)
    result = {
        "mode": "shadow", "contract": manifest["package_id"], "symbol": manifest["symbol"],
        "candidate": manifest["candidate"], "target_kind": manifest["target_kind"], "date": date,
        "session": session, "as_of": current.isoformat(), "cutoff": cutoff.isoformat(),
        "submit_before": deadline.isoformat(), "history_date": history_date,
    }
    # Ticket 04 scored the intersection of the two input eligibility rules.
    if not all(name in maps for name in INPUTS):
        return {**result, "status": "no_signal", "reason": "insufficient_observed_history", "decision": None}

    model = ResNetTransfer("resnet50", pretrained=False).eval()
    model.prefix.load_state_dict(load_verified(package, manifest, "prefix.pt"))
    names = [f"resnet50_{session}_seed{seed}.pt" for seed in manifest["seeds"]]
    states = [load_verified(package, manifest, name) for name in names]

    def score(normalized: np.ndarray, state: dict) -> np.ndarray:
        model.load_delta(state["delta"])
        return model(model.encode(torch.from_numpy(normalized))).sigmoid().numpy()

    score_up = float(score_ensemble(maps[manifest["input"]][None], states, score)[0])
    threshold = manifest["threshold"]
    return {**result, "status": "forecast", "score_up": score_up, "threshold": threshold,
            "decision": "Up" if score_up >= threshold else "Not Up"}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--session", required=True, choices=("morning", "afternoon"))
    parser.add_argument("--date", required=True)
    parser.add_argument("--as-of", required=True, help="Actual timezone-aware decision timestamp")
    parser.add_argument("--bars", required=True, type=Path)
    parser.add_argument("--calendar", required=True, type=Path)
    parser.add_argument("--package", type=Path, default=PACKAGE)
    args = parser.parse_args()
    torch.set_num_threads(1)
    try:
        bars = pd.read_csv(args.bars, usecols=BAR_COLUMNS, dtype={"is_complete": bool, "is_imputed": bool})
        calendar = pd.read_csv(args.calendar, usecols=["trade_date"], dtype=str)["trade_date"]
        result = predict(bars, calendar, date=args.date, session=args.session, as_of=args.as_of, package=args.package)
    except (KeyError, OSError, RuntimeError, ValueError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, allow_nan=False))


if __name__ == "__main__":
    main()
