"""Score a frozen Task 2 candidate against a cutoff-time market snapshot."""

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

from ..build_session_stft import MINUTE, TIMEZONE, InsufficientHistory, Settings, session_returns, stft_coefficients
from ..cnn_arch.spectral import SpectralNormalizer
from .context import features, reopening_features, scale
from .data import endpoint_prices
from .models import make_model


CANDIDATES = Path(__file__).with_name("live_candidates")
BAR_COLUMNS = ("symbol", "timestamp", "bar_end", "available_at", "open", "high", "low", "close", "is_complete", "is_imputed")
CLOCK_COLUMNS = ("timestamp", "bar_end", "available_at")


def load_manifest(symbol: str, root: Path = CANDIDATES) -> dict:
    if symbol not in ("ADVANC", "KBANK"):
        raise ValueError("Unsupported symbol")
    manifest = json.loads((root / symbol / "manifest.json").read_text(encoding="utf-8"))
    if (manifest["format_version"], manifest["symbol"], manifest["mode"], manifest["timezone"]) != (1, symbol, "shadow", TIMEZONE):
        raise ValueError("Unexpected candidate manifest")
    return manifest


def decision_times(manifest: dict, date: str, session: str, as_of: str) -> tuple[pd.Timestamp, pd.Timestamp]:
    if session not in manifest["label_and_execution_sessions"]:
        raise ValueError("Unsupported session")
    day = pd.Timestamp(date)
    if day.date().isoformat() != date:
        raise ValueError("Date must use YYYY-MM-DD")
    schedule = manifest["label_and_execution_sessions"][session]
    cutoff = pd.Timestamp(f"{date} {schedule['cutoff']}", tz=TIMEZONE)
    entry = pd.Timestamp(f"{date} {schedule['entry']}", tz=TIMEZONE)
    current = pd.Timestamp(as_of)
    if current.tzinfo is None or not cutoff <= current < entry:
        raise ValueError("As-of time must be timezone-aware and between the prediction cutoff and entry")
    return cutoff, entry


def history_dates(calendar: pd.Series, date: str) -> np.ndarray:
    if calendar.isna().any() or not calendar.is_unique or not calendar.is_monotonic_increasing:
        raise ValueError("Trading calendar dates must be nonempty, unique and sorted")
    parsed = pd.to_datetime(calendar, format="%Y-%m-%d", errors="raise")
    if not parsed.dt.strftime("%Y-%m-%d").eq(calendar).all() or date not in set(calendar):
        raise ValueError("Expected ISO dates and a scheduled target trading day")
    prefix = calendar.loc[calendar.le(date)].to_numpy()
    if len(prefix) < 21:
        raise ValueError("Supply the target date and at least 20 prior scheduled trading dates")
    return prefix[-21:]


def observed_snapshot(bars: pd.DataFrame, symbol: str, dates: np.ndarray, cutoff: pd.Timestamp,
                      *, availability_cutoff: pd.Timestamp | None = None) -> pd.DataFrame:
    """Apply event and receipt cutoffs independently; live defaults to one cutoff."""
    availability_cutoff = cutoff if availability_cutoff is None else pd.Timestamp(availability_cutoff)
    if cutoff.tzinfo is None or availability_cutoff.tzinfo is None:
        raise ValueError("Event and availability cutoffs must be timezone-aware")
    data = bars.loc[:, list(BAR_COLUMNS)].copy()
    for column in CLOCK_COLUMNS:
        if not data[column].astype("string").str.contains(r"(?:Z|[+-]\d{2}:\d{2})$", regex=True, na=False).all():
            raise ValueError(f"{column} must carry an explicit time-zone offset")
        data[column] = pd.to_datetime(data[column], format="ISO8601", utc=True).dt.tz_convert(TIMEZONE)
    data = data.loc[data["bar_end"].le(cutoff) & data["available_at"].le(availability_cutoff)].copy()
    if not data["symbol"].eq(symbol).all():
        raise ValueError("Input bars must belong to the requested symbol")
    if not all(data[col].isin([True, False]).all() for col in ("is_complete", "is_imputed")):
        raise ValueError("is_complete and is_imputed must be boolean")
    data = data.loc[data["is_complete"] & ~data["is_imputed"]].copy()
    data["trade_date"] = data["timestamp"].dt.strftime("%Y-%m-%d")
    data = data.loc[data["trade_date"].isin(dates)].copy()
    start, end = data["timestamp"], data["bar_end"]
    if (not (end - start).eq(MINUTE).all() or not start.eq(start.dt.floor("min")).all()
            or not end.dt.strftime("%Y-%m-%d").eq(data["trade_date"]).all()
            or not data["available_at"].ge(end).all() or end.duplicated().any()):
        raise ValueError("Invalid, duplicate, or out-of-order observed M1 timing")
    prices = data[["open", "high", "low", "close"]].to_numpy(dtype=float)
    opening, high, low, close = prices.T
    if (not np.isfinite(prices).all() or (low <= 0).any() or (high < np.maximum(opening, close)).any()
            or (low > np.minimum(opening, close)).any()):
        raise ValueError("Invalid observed OHLC")
    for column in ("timestamp", "bar_end"):
        data[column] = data[column].map(lambda stamp: stamp.isoformat())
    return data


def signed_map(bars: pd.DataFrame, dates: np.ndarray, session: str, cutoff: pd.Timestamp, manifest: dict) -> np.ndarray | None:
    settings = Settings(**manifest["spectrogram"])
    sessions = manifest["label_and_execution_sessions"]
    history_date, history_session = (dates[-2], "afternoon") if session == "morning" else (dates[-1], "morning")
    bounds = sessions[history_session]
    history_end = pd.Timestamp(f"{history_date} {bounds['exit']}", tz=TIMEZONE)
    ends = pd.DatetimeIndex(pd.to_datetime(bars["bar_end"], utc=True)).tz_convert(TIMEZONE)
    close = pd.Series(bars["close"].to_numpy(dtype=float), index=ends)
    try:
        returns, grid, observed = session_returns(
            close, block_start=pd.Timestamp(f"{history_date} {bounds['entry']}", tz=TIMEZONE),
            history_end=history_end, cutoff=cutoff, settings=settings,
        )
    except InsufficientHistory:
        return None
    signals = [returns]
    if manifest["symbol"] == "KBANK":
        aligned = bars.set_axis(ends).reindex(grid)
        # The extra channels use zero activity on bars absent from the close grid.
        body = 10_000 * np.log(aligned["close"] / aligned["open"])
        spread = 10_000 * np.log(aligned["high"] / aligned["low"])
        signals.extend([np.where(observed[1:], body, 0.0), np.where(observed[1:], spread, 0.0)])
    z = stft_coefficients(np.stack(signals), settings)
    return np.stack((z.real, z.imag), axis=1).reshape(1, -1, *z.shape[-2:]).astype(np.float32)


def cutoff_context(bars: pd.DataFrame, dates: np.ndarray, session: str, manifest: dict, *, long_history: bool) -> pd.DataFrame:
    slots = pd.concat(
        [endpoint_prices(bars, bounds, dates).rename_axis("date").reset_index().assign(session=name)
         for name, bounds in manifest["label_and_execution_sessions"].items()], ignore_index=True,
    )
    spec = manifest["context"]
    time_args = {"start": spec["afternoon_start"], "cutoff": spec["afternoon_cutoff"]}
    values = features(slots, bars, **time_args)
    if manifest["symbol"] == "KBANK":
        recent = bars.loc[bars["trade_date"].ge(spec["afternoon_schedule_change"])]
        values = values.join(reopening_features(slots, recent, **time_args, **manifest["reopening_stft"]))
        values = values.assign(session_afternoon=slots["session"].eq("afternoon").astype(float), long_history=float(long_history))
    return values.loc[slots["date"].eq(dates[-1]) & slots["session"].eq(session)]


def load_checkpoint(path: Path, expected: str, device: torch.device) -> tuple[nn.ModuleDict, dict]:
    payload = path.read_bytes()
    if hashlib.sha256(payload).hexdigest() != expected:
        raise ValueError(f"Checkpoint hash mismatch for {path.name}")
    state = torch.load(BytesIO(payload), map_location="cpu", weights_only=True)
    if state["auxiliary_weight"] or state.get("additive_size", 0):
        raise ValueError("Unexpected additional checkpoint head")
    cfg = state["cfg"]
    base = make_model("resnet", state["mean"].shape[1], cfg["width"], cfg["dropout"])
    direction = base[-1]
    width = state["context_width"]
    context = nn.Sequential(nn.Linear(len(state["context_columns"]), width), nn.ReLU(), nn.Linear(width, direction.in_features))
    model = nn.ModuleDict({"features": base[:-1], "direction": direction, "context": context})
    model.load_state_dict(state["state"])
    return model.to(device).eval(), state


@torch.inference_mode()
def candidate_score(spectrum: np.ndarray | None, context: pd.DataFrame, checkpoints: list[tuple[nn.ModuleDict, dict]],
                    device: torch.device, frames: int) -> float:
    scores = []
    for model, state in checkpoints:
        if spectrum is None:
            x = np.zeros_like(state["mean"].numpy(), dtype=np.float32)
            # A missing long-history input has the native time-frame width.
            x = np.repeat(x, frames, axis=-1)
        else:
            norm = SpectralNormalizer(state["cfg"]["normalization_floor"])
            norm.mean, norm.std = state["mean"].numpy(), state["std"].numpy()
            x = norm.transform(spectrum)
        values = context[state["context_columns"]].to_numpy(dtype=float)
        c = scale(values, state["context_mean"].numpy(), state["context_std"].numpy())
        hidden = model["features"](torch.as_tensor(x, device=device)) + model["context"](torch.as_tensor(c, device=device))
        scores.append(model["direction"](hidden).sigmoid().reshape(()))
    score = torch.stack(scores).mean()
    if not torch.isfinite(score).item():
        raise ValueError("Nonfinite prediction score")
    return float(score.item())


def predict(bars: pd.DataFrame, calendar: pd.Series, manifest: dict, *, date: str, session: str, as_of: str,
            device: torch.device, root: Path = CANDIDATES,
            availability_cutoff: str | pd.Timestamp | None = None) -> dict:
    cutoff, entry = decision_times(manifest, date, session, as_of)
    dates = history_dates(calendar, date)
    result = {"mode": "shadow", "symbol": manifest["symbol"], "candidate": manifest["identifier"], "date": date, "session": session,
              "cutoff": cutoff.isoformat(), "entry": entry.isoformat(), "as_of": pd.Timestamp(as_of).isoformat()}
    no_signal = {**result, "status": "no_signal", "reason": "insufficient_history", "decision": None}
    observed = observed_snapshot(bars, manifest["symbol"], dates, cutoff,
                                 availability_cutoff=availability_cutoff)
    if observed.empty:
        return no_signal
    spectrum = signed_map(observed, dates, session, cutoff, manifest)
    fallback = spectrum is None
    if fallback and (session != "afternoon" or manifest["symbol"] != "KBANK"):
        return no_signal
    context = cutoff_context(observed, dates, session, manifest, long_history=not fallback)
    if fallback and not context["reopen_path_available"].iloc[0]:
        return no_signal
    threshold = manifest["fallback_afternoon_threshold"] if fallback else manifest["thresholds"][session]
    names = manifest["checkpoint_files_by_session"][session]
    checkpoints = [load_checkpoint(root / manifest["symbol"] / name, manifest["checkpoint_sha256"][name], device) for name in names]
    settings = Settings(**manifest["spectrogram"])
    frames = (settings.lookback - settings.window) // settings.hop + 1
    score = candidate_score(spectrum, context, checkpoints, device, frames)
    return {**result, "status": "forecast", "input": "afternoon_fallback" if fallback else "long_history",
            "score_up": score, "threshold": threshold, "decision": "Up" if score >= threshold else "Not Up"}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--symbol", required=True, choices=("ADVANC", "KBANK"))
    parser.add_argument("--session", required=True, choices=("morning", "afternoon"))
    parser.add_argument("--date", required=True)
    parser.add_argument("--as-of", required=True, help="Timezone-aware decision time")
    parser.add_argument("--bars", required=True, type=Path)
    parser.add_argument("--calendar", required=True, type=Path)
    parser.add_argument("--device", choices=("cpu", "cuda"), default="cpu")
    args = parser.parse_args()
    try:
        bars = pd.read_csv(args.bars, usecols=BAR_COLUMNS, dtype={"is_complete": bool, "is_imputed": bool})
        calendar = pd.read_csv(args.calendar, usecols=["trade_date"], dtype=str)["trade_date"]
        result = predict(bars, calendar, load_manifest(args.symbol), date=args.date, session=args.session, as_of=args.as_of,
                         device=torch.device(args.device))
    except (KeyError, OSError, RuntimeError, ValueError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, allow_nan=False))


if __name__ == "__main__":
    main()
