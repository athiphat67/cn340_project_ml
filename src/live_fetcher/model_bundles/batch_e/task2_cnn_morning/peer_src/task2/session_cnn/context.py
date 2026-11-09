"""Cutoff-visible own-stock and bank-peer context."""

from __future__ import annotations

import numpy as np
import pandas as pd

from ..build_session_stft import Settings, stft_coefficients
from ..session_raw_models.strategy import SESSION_ORDER


HISTORY = ("previous_session", "previous_same_session", "same_session_mean_5", "same_session_mean_20",
           "same_session_vol_20", "recent_session_vol_5")
RECENT = ("pre_cutoff_move", "pre_cutoff_coverage")
BANK = ("bank_previous_mean", "bank_same_session_mean_5", "bank_recent_mean", "bank_previous_relative",
        "bank_recent_relative", "bank_recent_coverage")
REOPEN_GAP = ("reopen_gap", "reopen_gap_available")
REOPEN_PATH = ("reopen_dc_change", "reopen_non_dc_energy", "reopen_path_available")


def features(slots: pd.DataFrame, bars: pd.DataFrame, *, start: str, cutoff: str) -> pd.DataFrame:
    rows = slots.assign(order=slots["session"].map(SESSION_ORDER)).sort_values(["date", "order"])
    completed_return = np.log(rows["close"] / rows["open"])
    previous = completed_return.shift(1)
    same = completed_return.groupby(rows["session"], sort=False)
    result = pd.DataFrame({"previous_session": previous, "previous_same_session": same.shift(1),
                           "same_session_mean_5": same.transform(lambda v: v.shift(1).rolling(5, min_periods=2).mean()),
                           "same_session_mean_20": same.transform(lambda v: v.shift(1).rolling(20, min_periods=5).mean()),
                           "same_session_vol_20": same.transform(lambda v: v.shift(1).rolling(20, min_periods=5).std()),
                           "recent_session_vol_5": previous.rolling(5, min_periods=2).std()})

    clock_start, clock_end = bars["timestamp"].str[11:16], bars["bar_end"].str[11:16]
    observed = bars.loc[clock_start.ge(start) & clock_end.le(cutoff) & clock_end.gt(start)].sort_values("bar_end")
    pre = observed.groupby("trade_date").agg(first=("open", "first"), last=("close", "last"), count=("close", "size"))
    minutes = int((pd.Timedelta(cutoff + ":00") - pd.Timedelta(start + ":00")).total_seconds() // 60)
    afternoon = rows["session"].eq("afternoon")
    result["pre_cutoff_move"] = rows["date"].map(np.log(pre["last"] / pre["first"])).where(afternoon)
    result["pre_cutoff_coverage"] = (rows["date"].map(pre["count"]).fillna(0) / minutes).where(afternoon, 0.0)
    return result.reindex(slots.index)


def bank_features(own: pd.DataFrame, peers: dict[str, pd.DataFrame], minimum: int) -> pd.DataFrame:
    """Average only available peer observations at the aligned decision slot."""
    if not 1 <= minimum <= len(peers):
        raise ValueError("Peer minimum must be between one and the basket size")
    means, counts = {}, {}
    for column in ("previous_session", "same_session_mean_5", "pre_cutoff_move"):
        aligned = pd.DataFrame({symbol: rows[column].reindex(own.index) for symbol, rows in peers.items()})
        counts[column] = aligned.notna().sum(axis=1)
        means[column] = aligned.mean(axis=1).where(counts[column] >= minimum)
    return pd.DataFrame(dict(zip(BANK, (
        means["previous_session"], means["same_session_mean_5"], means["pre_cutoff_move"],
        own["previous_session"] - means["previous_session"], own["pre_cutoff_move"] - means["pre_cutoff_move"],
        counts["pre_cutoff_move"] / len(peers),
    ), strict=True)), index=own.index)


def reopening_features(slots: pd.DataFrame, bars: pd.DataFrame, *, start: str, cutoff: str,
                       window: int, hop: int, minimum_observed: int) -> pd.DataFrame:
    """Use exact observed prices and complete return frames before the afternoon cutoff."""
    times = pd.date_range(f"2000-01-01 {start}", f"2000-01-01 {cutoff}", freq="min")[1:].strftime("%H:%M")
    settings = Settings(lookback=len(times) - 1, window=window, hop=hop)
    if not 1 <= minimum_observed <= len(times):
        raise ValueError("Invalid observed-close minimum for the reopening window")
    afternoon = slots.loc[slots["session"].eq("afternoon")]
    minute = bars["bar_end"].str[11:16]
    observed = bars.loc[minute.isin(times) & bars["timestamp"].str[11:16].ge(start)].assign(minute=minute)
    grid = observed.pivot(index="trade_date", columns="minute", values="close").reindex(index=afternoon["date"], columns=times)
    opening = observed.loc[observed["minute"].eq(times[0])].set_index("trade_date")["open"]
    morning_close = slots.loc[slots["session"].eq("morning")].set_index("date")["close"]
    gap = np.log(afternoon["date"].map(opening) / afternoon["date"].map(morning_close))
    returns = 10_000 * np.diff(np.log(grid.to_numpy(dtype=float)), axis=1)
    trim = (settings.lookback - window) % hop
    frames = np.lib.stride_tricks.sliding_window_view(np.isfinite(returns[:, trim:]), window, axis=1)[:, ::hop].all(axis=2)
    z = stft_coefficients(np.nan_to_num(returns, nan=0.0), settings)
    usable = grid.notna().sum(axis=1).ge(minimum_observed).to_numpy() & (frames.sum(axis=1) >= 2)
    first = frames.argmax(axis=1)
    last = frames.shape[1] - 1 - frames[:, ::-1].argmax(axis=1)
    row = np.arange(len(grid))
    dc_change = z[row, 0, last].real - z[row, 0, first].real
    energy = (np.abs(z[:, 1:]) ** 2 * frames[:, None, :]).mean(axis=1).sum(axis=1) / frames.sum(axis=1).clip(min=1)
    return pd.DataFrame({"reopen_gap": gap, "reopen_gap_available": gap.notna().astype(float),
                         "reopen_dc_change": np.where(usable, dc_change, np.nan),
                         "reopen_non_dc_energy": np.where(usable, energy, np.nan),
                         "reopen_path_available": usable.astype(float)}, index=afternoon.index).reindex(slots.index)


def fit_scaler(values: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Use training-observed means and scales, including all-missing columns."""
    observed = np.isfinite(values)
    counts = np.maximum(observed.sum(axis=0), 1)
    mean = np.where(observed, values, 0).sum(axis=0) / counts
    variance = np.where(observed, (values - mean) ** 2, 0).sum(axis=0) / counts
    std = np.sqrt(variance)
    return mean, np.where(std >= 1e-6, std, np.inf)


def scale(values: np.ndarray, mean: np.ndarray, std: np.ndarray) -> np.ndarray:
    return np.where(np.isfinite(values), (values - mean) / std, 0).astype(np.float32)
