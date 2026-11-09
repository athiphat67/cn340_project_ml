"""Build matched time-frequency inputs from observed M1 bars at the session cutoff."""

from __future__ import annotations

import numpy as np
import pandas as pd

from ..build_session_stft import MINUTE, TIMEZONE, Settings, stft_coefficients


INPUTS = ("close_to_close", "same_bar")


def _signed_map(values: np.ndarray, valid: np.ndarray, settings: Settings) -> np.ndarray | None:
    if not (valid[0] and valid[-1]) or valid.mean() < settings.min_observed:
        return None
    if (np.diff(np.flatnonzero(valid)) > settings.max_gap + 1).any():
        return None
    spectrum = stft_coefficients(np.where(valid, values, 0.0), settings)
    trim = (settings.lookback - settings.window) % settings.hop
    windows = np.lib.stride_tricks.sliding_window_view(valid[trim:], settings.window)[::settings.hop]
    coverage = np.broadcast_to(windows.mean(axis=-1), spectrum.shape)
    return np.stack((spectrum.real, spectrum.imag, coverage)).astype(np.float32)


def cutoff_maps(observed: pd.DataFrame, target_date: str, history_date: str, session: str,
                config: dict) -> dict[str, np.ndarray]:
    """Return eligible maps; the caller supplies observed bars and the scheduled history date."""
    settings = Settings(**config["spectrogram"])
    schedule = config["sessions"]
    history_session = "afternoon" if session == "morning" else "morning"
    bounds = schedule[history_session]
    if session == "morning" and history_date >= target_date or session == "afternoon" and history_date != target_date:
        raise ValueError("History date is incompatible with the decision session")
    cutoff = pd.Timestamp(f"{target_date}T{schedule[session]['cutoff']}", tz=TIMEZONE)
    end = pd.Timestamp(f"{history_date}T{bounds['exit']}", tz=TIMEZONE)
    start = pd.Timestamp(f"{history_date}T{bounds['entry']}", tz=TIMEZONE)
    grid = pd.date_range(end=end, periods=settings.lookback + 1, freq=MINUTE)
    if grid[0] - MINUTE < start or end > cutoff:
        raise ValueError("STFT lookback must stay inside the visible trading session")
    ends = pd.DatetimeIndex(pd.to_datetime(observed["bar_end"], utc=True, format="ISO8601"))
    available = pd.to_datetime(observed["available_at"], utc=True, format="ISO8601")
    eligible = ends.isin(grid) & available.le(cutoff)
    aligned = observed.loc[eligible, ["open", "close"]].set_axis(ends[eligible]).reindex(grid)
    opening = aligned["open"].to_numpy(dtype=np.float64)
    closing = aligned["close"].to_numpy(dtype=np.float64)
    present = np.isfinite(opening) & np.isfinite(closing)
    if (opening[present] <= 0).any() or (closing[present] <= 0).any():
        raise ValueError("Observed prices must be positive")

    signals = (
        (np.diff(np.log(closing)), present[1:] & present[:-1]),
        (closing[1:] / opening[1:] - 1, present[1:]),
    )
    maps = {}
    for name, (values, mask) in zip(INPUTS, signals, strict=True):
        spectrum = _signed_map(values, mask, settings)
        if spectrum is not None:
            maps[name] = spectrum
    return maps
