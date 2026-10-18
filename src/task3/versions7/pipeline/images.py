"""Origin-day spectrogram images for Task 3 v7 (decision E7): three variants, cutoff 16:30.

Adapted from `src/task3/versions6/pipeline/images.py` (v7 may not import v6, AGENTS.md §1).
What changed: the cutoff is the last continuous-trading bar (16:30), the volume image is gone,
and two bounce-free variants sit beside the plain 1m image.

Shared by all variants: a clock-minute grid inside each session (morning, afternoon), previous
close filled forward inside the session, the afternoon grid extended to the last minute that
ends at the cutoff, the last ``window`` within-session returns, left-padded with zeros. Nothing
crosses the lunch break or the overnight gap. The ATC bar is not in the image (it enters F0 as
``atc_jump``). Variants differ only in the series the returns come from:

* ``raw``: log close of each 1m bar (the v6 image, kept as a sensitivity).
* ``A``: trailing 5-minute moving average of the log price, inside the session (the first
  minutes use the bars available so far).
* ``C``: non-overlapping clock-aligned 5-minute blocks (bar start floored to 5 minutes, so the
  last block ends at the cutoff); mean log price per block; returns between blocks in a session.

STFT with a Hann window and no edge padding, log power, DC bin dropped, plus a top row holding
the signed sum of returns in each frame. Normalisation is fold-dependent and lives with training.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import time

import numpy as np
import pandas as pd

SESSIONS = ("morning", "afternoon")
VARIANTS = ("raw", "A", "C")
# variant -> (window of returns, stft window, hop); E7
GEOMETRY = {"raw": (240, 32, 8), "A": (240, 32, 8), "C": (48, 8, 2)}


@dataclass(frozen=True)
class ImageSpec:
    variant: str = "raw"
    cutoff: time = time(16, 30)
    eps: float = 1e-7  # same floor for every variant; dead-frame share is reported per variant

    @property
    def window(self) -> int:
        return GEOMETRY[self.variant][0]

    @property
    def stft_window(self) -> int:
        return GEOMETRY[self.variant][1]

    @property
    def hop(self) -> int:
        return GEOMETRY[self.variant][2]

    @property
    def frames(self) -> int:
        return (self.window - self.stft_window) // self.hop + 1

    @property
    def shape(self) -> tuple[int, int]:
        return (self.stft_window // 2 + 1, self.frames)


@dataclass(frozen=True)
class DayWindow:
    returns: np.ndarray
    n_pad: int
    n_available: int
    filled_minutes: int
    last_close: float


def eligible_bars(bars: pd.DataFrame, cutoff: time) -> pd.DataFrame:
    """Complete SET-window bars that end at or before the cutoff (v5.2 F0 semantics)."""
    bar_end = pd.to_datetime(bars["bar_end"])
    seconds = bar_end.dt.hour * 3600 + bar_end.dt.minute * 60 + bar_end.dt.second
    mask = bars["is_complete"].astype(bool) & (
        seconds <= cutoff.hour * 3600 + cutoff.minute * 60 + cutoff.second
    )
    if "is_set_trading_window" in bars.columns:
        mask &= bars["is_set_trading_window"].astype(bool)
    return bars.loc[mask]


def _session_log_prices(bars: pd.DataFrame, cutoff: time) -> tuple[list[pd.Series], int, float]:
    """Per-session log close on a gap-free minute grid, the filled-minute count, the last close."""
    bars = eligible_bars(bars, cutoff)
    if bars.empty:
        raise ValueError("no eligible bars before the cutoff")
    timestamps = pd.to_datetime(bars["timestamp"])
    last_start = timestamps.iloc[0].normalize() + pd.Timedelta(
        hours=cutoff.hour, minutes=cutoff.minute - 1
    )
    pieces: list[pd.Series] = []
    filled = 0
    last_close = float("nan")
    for session in SESSIONS:
        rows = bars.loc[bars["session"] == session]
        if rows.empty:
            continue
        close = pd.Series(
            rows["close"].astype(float).to_numpy(), index=pd.to_datetime(rows["timestamp"])
        ).sort_index()
        close = close[~close.index.duplicated(keep="last")]
        end = last_start if session == "afternoon" else close.index[-1]
        grid = pd.date_range(close.index[0], end, freq="1min")
        filled += int((~grid.isin(close.index)).sum())
        close = close.reindex(grid).ffill()
        last_close = float(close.iloc[-1])
        pieces.append(np.log(close))
    if not pieces:
        raise ValueError("no morning or afternoon bars before the cutoff")
    return pieces, filled, last_close


def _returns(log_price: pd.Series, variant: str) -> np.ndarray:
    if variant == "raw":
        series = log_price
    elif variant == "A":
        series = log_price.rolling(5, min_periods=1).mean()
    elif variant == "C":
        series = log_price.groupby(log_price.index.floor("5min")).mean()
    else:
        raise ValueError(f"unknown variant: {variant}")
    return np.diff(series.to_numpy(dtype=np.float64))


def day_window(bars: pd.DataFrame, spec: ImageSpec) -> DayWindow:
    """Within-session returns of one symbol-day for ``spec.variant``, cut to the last ``spec.window``."""
    pieces, filled, last_close = _session_log_prices(bars, spec.cutoff)
    returns = np.concatenate([_returns(piece, spec.variant) for piece in pieces])
    tail = returns[-spec.window:]
    n_pad = spec.window - len(tail)
    return DayWindow(
        returns=np.concatenate([np.zeros(n_pad), tail]),
        n_pad=n_pad,
        n_available=len(returns),
        filled_minutes=filled,
        last_close=last_close,
    )


def spectrogram_image(returns: np.ndarray, spec: ImageSpec) -> np.ndarray:
    """Return a (stft_window/2 + 1, frames) image: direction row, then frequencies low to high."""
    if returns.shape != (spec.window,):
        raise ValueError(f"expected {spec.window} returns, got {returns.shape}")
    starts = np.arange(spec.frames) * spec.hop
    frames = np.stack([returns[s:s + spec.stft_window] for s in starts])
    power = np.abs(np.fft.rfft(frames * np.hanning(spec.stft_window), axis=1)) ** 2
    log_power = np.log(power[:, 1:] + spec.eps)
    direction = frames.sum(axis=1)
    return np.vstack([direction, log_power.T]).astype(np.float32)
