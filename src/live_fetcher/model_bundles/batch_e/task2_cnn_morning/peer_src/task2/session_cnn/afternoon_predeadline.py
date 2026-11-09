"""Score the frozen Task 2 predeadline candidates against a 12:59 snapshot.

The package predicts the afternoon session return (14:30 open vs. the M1 bar
close ending at 16:30) with the decision taken at the 12:59 cutoff. Both
candidates consume the 96-bar spectrogram of the same-date morning block,
which ends at 12:30, so no post-cutoff bar can enter the input. The
checkpoints come from the full frozen CNN campaign (holdout from 2025-05-15).
"""

from __future__ import annotations

import argparse
import hashlib
from io import BytesIO
import json
from pathlib import Path

import numpy as np
import pandas as pd
import torch
from torch import nn

from ..build_session_stft import TIMEZONE, InsufficientHistory, Settings, session_returns, stft_coefficients
from ..cnn_arch.spectral import SpectralNormalizer
from .models import make_model
from .predict_live import BAR_COLUMNS, history_dates, observed_snapshot


PACKAGE = Path(__file__).with_name("live_candidates") / "afternoon_1259"


def load_manifest(symbol: str, root: Path = PACKAGE) -> dict:
    if symbol not in ("ADVANC", "KBANK"):
        raise ValueError("Unsupported symbol")
    manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    if (manifest["deployment_status"], manifest["timezone"]) != ("shadow", TIMEZONE) or symbol not in manifest["models"]:
        raise ValueError("Unexpected predeadline package manifest")
    return manifest


def decision_times(manifest: dict, date: str, as_of: str) -> tuple[pd.Timestamp, pd.Timestamp]:
    schedule = manifest["sessions"]["afternoon"]
    day = pd.Timestamp(date)
    if day.date().isoformat() != date:
        raise ValueError("Date must use YYYY-MM-DD")
    cutoff = pd.Timestamp(f"{date} {schedule['cutoff']}", tz=TIMEZONE)
    entry = pd.Timestamp(f"{date} {schedule['entry']}", tz=TIMEZONE)
    current = pd.Timestamp(as_of)
    if current.tzinfo is None or not cutoff <= current < entry:
        raise ValueError("As-of time must be timezone-aware and between the 12:59 cutoff and the afternoon entry")
    return cutoff, entry


def cutoff_spectrum(bars: pd.DataFrame, date: str, cutoff: pd.Timestamp, manifest: dict) -> np.ndarray | None:
    """Build the model tensor from bars visible by the 12:59 cutoff."""
    settings = Settings(**manifest["spectrogram"])
    block = manifest["history_block"]
    history_end = pd.Timestamp(f"{date} {block['exit']}", tz=TIMEZONE)
    block_start = pd.Timestamp(f"{date} {block['entry']}", tz=TIMEZONE)
    ends = pd.DatetimeIndex(pd.to_datetime(bars["bar_end"], utc=True)).tz_convert(TIMEZONE)
    close = pd.Series(bars["close"].to_numpy(dtype=float), index=ends)
    try:
        returns_bps, _, _ = session_returns(
            close, block_start=block_start, history_end=history_end, cutoff=cutoff, settings=settings,
        )
    except InsufficientHistory:
        return None
    z = stft_coefficients(returns_bps[np.newaxis], settings)
    spec = manifest["model"]
    if spec["input_kind"] == "signed_stft":
        values = np.stack((z.real, z.imag), axis=1)
    elif spec["input_kind"] == "power":
        values = np.log1p(np.abs(z) ** 2)[:, np.newaxis]
    else:
        raise ValueError("Unsupported predeadline input kind")
    return values.astype(np.float32)


def load_checkpoint(path: Path, expected: str, device: torch.device) -> tuple[nn.Module, dict]:
    payload = path.read_bytes()
    if hashlib.sha256(payload).hexdigest() != expected:
        raise ValueError(f"Checkpoint hash mismatch for {path.name}")
    state = torch.load(BytesIO(payload), map_location="cpu", weights_only=True)
    model = make_model(state["architecture"], state["channels"], state["width"], state["dropout"])
    model.load_state_dict(state["state"])
    return model.to(device).eval(), state


@torch.inference_mode()
def candidate_score(spectrum: np.ndarray, checkpoints: list[tuple[nn.Module, dict]], device: torch.device) -> float:
    scores = []
    for model, state in checkpoints:
        normalizer = SpectralNormalizer(1e-6)
        normalizer.mean, normalizer.std = state["mean"].numpy(), state["std"].numpy()
        x = torch.as_tensor(normalizer.transform(spectrum), device=device)
        scores.append(model(x).squeeze(-1).sigmoid().reshape(()))
    score = torch.stack(scores).mean()
    if not torch.isfinite(score).item():
        raise ValueError("Nonfinite prediction score")
    return float(score.item())


def predict(bars: pd.DataFrame, calendar: pd.Series, manifest: dict, *, date: str, as_of: str,
            device: torch.device, root: Path = PACKAGE) -> dict:
    symbol = manifest["model"]["symbol"]
    cutoff, entry = decision_times(manifest, date, as_of)
    dates = history_dates(calendar, date)
    spec = manifest["model"]
    result = {"mode": "shadow", "symbol": symbol, "candidate": spec["candidate_id"], "date": date, "session": "afternoon",
              "cutoff": cutoff.isoformat(), "entry": entry.isoformat(), "as_of": pd.Timestamp(as_of).isoformat()}
    no_signal = {**result, "status": "no_signal", "reason": "insufficient_history", "decision": None}
    observed = observed_snapshot(bars, symbol, dates, cutoff)
    if observed.empty:
        return no_signal
    spectrum = cutoff_spectrum(observed, date, cutoff, manifest)
    if spectrum is None:
        return no_signal
    checkpoints = [load_checkpoint(root / name, spec["checkpoint_sha256"][name], device) for name in spec["checkpoint_files"]]
    score = candidate_score(spectrum, checkpoints, device)
    threshold = spec["threshold"]
    return {**result, "status": "forecast", "input": "pre_cutoff_window",
            "score_up": score, "threshold": threshold, "decision": "Up" if score >= threshold else "Not Up"}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--symbol", required=True, choices=("ADVANC", "KBANK"))
    parser.add_argument("--date", required=True)
    parser.add_argument("--as-of", required=True, help="Timezone-aware decision time (12:59 cutoff, entry 14:30)")
    parser.add_argument("--bars", required=True, type=Path)
    parser.add_argument("--calendar", required=True, type=Path)
    parser.add_argument("--device", choices=("cpu", "cuda"), default="cpu")
    args = parser.parse_args()
    try:
        bars = pd.read_csv(args.bars, usecols=BAR_COLUMNS, dtype={"is_complete": bool, "is_imputed": bool})
        calendar = pd.read_csv(args.calendar, usecols=["trade_date"], dtype=str)["trade_date"]
        manifest = load_manifest(args.symbol)
        manifest = {**manifest, "model": manifest["models"][args.symbol]}
        result = predict(bars, calendar, manifest, date=args.date, as_of=args.as_of, device=torch.device(args.device))
    except (KeyError, OSError, RuntimeError, ValueError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, allow_nan=False))


if __name__ == "__main__":
    main()
