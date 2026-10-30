"""Causal candle sequences on the inherited, uncompressed trading clock."""
from __future__ import annotations

import warnings
from itertools import groupby

import numpy as np
import pandas as pd

from noon_arch.data import aggregate_clock, build_clock


def build_temporal(source: pd.DataFrame, identity: pd.DataFrame, cfg: dict, interval: int) -> tuple[np.ndarray, dict]:
    """Return cutoff-safe sequences and reconstructible actual candle support."""
    cutoff = identity.prediction_date.max()
    clock, _ = build_clock(source.loc[source.trade_date.le(cutoff)], cfg)
    candles = aggregate_clock(clock, interval)
    ends = candles.clock_end.to_numpy(dtype=int)
    starts = ends - candles.expected_minutes.to_numpy(dtype=int)
    history = cfg["temporal"]["history_minutes"]
    # Extra slots retain partial phase/session-boundary candles; no slot is dropped.
    minimum_phase = int(clock.groupby(["trade_date", "phase"]).size().min())
    length = int(np.ceil(history / interval) + 2 * np.ceil(history / minimum_phase) + 2)
    opening = candles.open.to_numpy(dtype=float)
    with np.errstate(divide="ignore", invalid="ignore"):
        returns = np.log(candles.close.to_numpy(dtype=float) / opening)
        ranges = (candles.high.to_numpy(dtype=float) - candles.low.to_numpy(dtype=float)) / opening
        volume = np.log1p(candles.volume.to_numpy(dtype=float) / candles.expected_minutes.to_numpy())
    wall_gap = candles.timestamp.diff().dt.total_seconds().div(60).fillna(0).to_numpy()
    phases = candles.trade_date.astype(str) + ":" + candles.timestamp.dt.hour.lt(13).astype(str)
    boundary = phases.ne(phases.shift()).to_numpy(dtype=float)
    minute = (candles.timestamp.dt.hour * 60 + candles.timestamp.dt.minute).to_numpy() / 1440
    features = np.column_stack([returns, ranges, volume,
                               candles.observed_minutes / candles.expected_minutes,
                               candles.expected_minutes / interval, boundary,
                               np.log1p(wall_gap), minute, np.ones(len(candles))])
    daily_ends = candles.groupby("trade_date", sort=True).clock_end.max()
    values = np.full((len(identity), features.shape[1], length), np.nan, dtype=np.float32)
    values[:, -1, :] = 0  # explicit padding/slot mask
    observed_prefix = np.r_[0, np.cumsum(clock.observed.to_numpy(dtype=int))]
    bounds = []
    for row, date in enumerate(identity.prediction_date):
        end = int(daily_ends.loc[date])
        selected = np.flatnonzero((starts >= end - history) & (ends <= end))
        if not len(selected) or len(selected) > length:
            raise ValueError("temporal history cannot preserve its scheduled candles")
        current = features[selected].copy()
        coverage = (observed_prefix[end] - observed_prefix[end - history]) / history
        if coverage < cfg["coverage"]:
            current[:, :3] = np.nan
        values[row, :, -len(selected):] = current.T
        durations = candles.expected_minutes.iloc[selected].to_numpy(dtype=int)
        fields = []
        for depth in cfg["temporal"]["depths"]:
            offsets = [d // interval for d in cfg["temporal"]["dilation_minutes"][:depth]]
            maximum_lag = 2 * (cfg["temporal"]["kernel_size"] - 1) * sum(offsets)
            earliest = max(0, len(selected) - 1 - maximum_lag)
            index = selected[earliest]
            fields.append({"depth": depth, "dilation_candle_steps": offsets,
                           "nominal_end_offset_minutes": maximum_lag * interval,
                           "oldest_candle_start_clock": int(starts[index]),
                           "oldest_candle_end_clock": int(ends[index]), "newest_candle_end_clock": end,
                           "actual_end_offset_minutes": end - int(ends[index]),
                           "actual_source_span_minutes": end - int(starts[index]),
                           "left_padding_steps": max(0, maximum_lag - len(selected) + 1)})
        bounds.append({"prediction_date": str(date.date()), "window_start_clock": end - history,
                       "first_candle_start_clock": int(starts[selected[0]]), "last_candle_end_clock": end,
                       "candles": len(selected), "source_coverage": float(coverage),
                       "candle_span_runs": [[int(duration), len(list(run))] for duration, run in groupby(durations)],
                       "last_position_receptive_fields": fields,
                       "partial_candles": int((candles.expected_minutes.iloc[selected] < interval).sum())})
    return values, {"history_minutes": history, "slots": length, "channels": ["return", "range", "log_volume_per_minute",
                   "coverage", "duration_fraction", "phase_boundary", "log_wall_gap", "time_of_day", "slot_mask"],
                   "bounds": bounds, "dilation_minutes": cfg["temporal"]["dilation_minutes"],
                   "support_note": "span runs reconstruct every candle endpoint; local last-position fields are distinct from classification pooling over all valid history slots"}


class SequencePreprocessor:
    """Fit per-channel statistics on earlier candles only; append missingness."""
    def __init__(self, std_floor=1e-12):
        self.std_floor = std_floor

    def fit(self, raw, y=None):
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)
            self.median = np.nan_to_num(np.nanmedian(raw, axis=(0, 2), keepdims=True))
        clean = np.where(np.isnan(raw), self.median, raw)
        self.mean = clean.mean(axis=(0, 2), keepdims=True)
        self.std = np.maximum(clean.std(axis=(0, 2), keepdims=True), self.std_floor)
        return self

    def transform(self, raw):
        clean = np.where(np.isnan(raw), self.median, raw)
        result = np.concatenate([(clean - self.mean) / self.std, np.isnan(raw).astype(float), raw[:, -1:, :]], axis=1)
        if not np.isfinite(result).all():
            raise ValueError("nonfinite temporal preprocessing output")
        return result.astype(np.float32)
