"""Origin-day spectrogram images for Task 3 v6 (decisions D2-D4).

One image per (symbol, origin day t), built only from bars that are complete and end
at or before the 15:59 cutoff of day t:

1. Clock-minute grid inside each session (morning, afternoon). Minutes without a bar
   take the previous close of the same session, so their return is zero. The afternoon
   grid is extended to the last minute that ends at the cutoff. Nothing is filled
   backwards and no return crosses the lunch break or the overnight gap.
2. The last ``window`` within-session log returns, left-padded with zeros when short.
3. STFT with a Hann window and no edge padding, log power, DC bin dropped. A top row
   holds the signed sum of returns inside each frame, because power drops the sign.

Normalisation is fold-dependent and lives with training, not here.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import time

import numpy as np
import pandas as pd

SESSIONS = ("morning", "afternoon")


@dataclass(frozen=True)
class ImageSpec:
    cutoff: time = time(15, 59)
    window: int = 240
    stft_window: int = 32
    hop: int = 8
    eps: float = 1e-7  # see configs/m0.yaml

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


def day_window(bars: pd.DataFrame, spec: ImageSpec) -> DayWindow:
    """Within-session 1m log returns of one symbol-day, cut to the last ``spec.window``."""
    bars = eligible_bars(bars, spec.cutoff)
    if bars.empty:
        raise ValueError("no eligible bars before the cutoff")
    timestamps = pd.to_datetime(bars["timestamp"])
    last_start = timestamps.iloc[0].normalize() + pd.Timedelta(
        hours=spec.cutoff.hour, minutes=spec.cutoff.minute - 1
    )
    pieces: list[np.ndarray] = []
    filled = 0
    for session in SESSIONS:
        rows = bars.loc[bars["session"] == session]
        if rows.empty:
            continue
        close = pd.Series(
            rows["close"].astype(float).to_numpy(),
            index=pd.to_datetime(rows["timestamp"]),
        ).sort_index()
        close = close[~close.index.duplicated(keep="last")]
        end = last_start if session == "afternoon" else close.index[-1]
        grid = pd.date_range(close.index[0], end, freq="1min")
        filled += int((~grid.isin(close.index)).sum())
        close = close.reindex(grid).ffill()
        pieces.append(np.diff(np.log(close.to_numpy(dtype=np.float64))))
        last_close = float(close.iloc[-1])
    if not pieces:
        raise ValueError("no morning or afternoon bars before the cutoff")
    returns = np.concatenate(pieces)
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


def volume_window(bars: pd.DataFrame, spec: ImageSpec) -> np.ndarray:
    """Per-minute volume aligned minute for minute with `day_window(...).returns` (H2).

    Same clock-minute grid as `day_window`: a minute without a bar has volume 0, and the first
    minute of each session is dropped because it has no return. Left-padded with zeros.
    """
    bars = eligible_bars(bars, spec.cutoff)
    timestamps = pd.to_datetime(bars["timestamp"])
    last_start = timestamps.iloc[0].normalize() + pd.Timedelta(
        hours=spec.cutoff.hour, minutes=spec.cutoff.minute - 1
    )
    pieces: list[np.ndarray] = []
    for session in SESSIONS:
        rows = bars.loc[bars["session"] == session]
        if rows.empty:
            continue
        volume = pd.Series(
            rows["volume"].astype(float).to_numpy(), index=pd.to_datetime(rows["timestamp"])
        ).sort_index()
        volume = volume[~volume.index.duplicated(keep="last")]
        end = last_start if session == "afternoon" else volume.index[-1]
        grid = pd.date_range(volume.index[0], end, freq="1min")
        pieces.append(volume.reindex(grid).fillna(0.0).to_numpy()[1:])
    series = np.concatenate(pieces)
    tail = series[-spec.window:]
    return np.concatenate([np.zeros(spec.window - len(tail)), tail])


def volume_image(volume: np.ndarray, spec: ImageSpec, eps: float) -> np.ndarray:
    """(stft_window/2 + 1, frames) image of log1p(volume): total-volume row, then log power of the STFT."""
    if volume.shape != (spec.window,):
        raise ValueError(f"expected {spec.window} volumes, got {volume.shape}")
    starts = np.arange(spec.frames) * spec.hop
    frames = np.stack([volume[s:s + spec.stft_window] for s in starts])
    power = np.abs(np.fft.rfft(np.log1p(frames) * np.hanning(spec.stft_window), axis=1)) ** 2
    total = np.log1p(frames.sum(axis=1))
    return np.vstack([total, np.log(power[:, 1:] + eps).T]).astype(np.float32)
