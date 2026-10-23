"""Reuse causal price formulas, separate feature channels, train-only transforms."""
from __future__ import annotations

import copy
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.dataset as ds

from ..preopen_cnn.data import clean_daily, sha256
from ..preopen_cnn.features import make_sequences
from ..preopen_cnn_v2.features import SequenceNormalizer, feature_frame as build_frame


def load_daily(config):
    """Push the sealed boundary into Arrow BEFORE pandas; no raw writes."""
    path = Path(config["daily_path"])
    if sha256(path) != config["daily_sha256"]:
        raise ValueError("Registered daily checksum mismatch")
    dataset = ds.dataset(path, format="parquet")
    predicate = ((ds.field("trade_date") >= pd.Timestamp(min(config["histories"].values())))
                 & (ds.field("trade_date") < pd.Timestamp(config["sealed_start"]))
                 & ds.field("symbol").isin(config["symbols"]) & (ds.field("interval") == "1d"))
    raw = dataset.to_table(filter=predicate).to_pandas()
    if raw.empty or raw.duplicated(["symbol", "trade_date"]).any():
        raise ValueError("Empty or duplicate daily input")
    if not raw.source.isin(config["sources"]).all():
        raise ValueError("Unregistered source")
    seam = pd.Timestamp(config["source_seam"])
    expected = np.where(raw.trade_date < seam, "yahoo_chart", "setsmart_eod")
    if not np.array_equal(raw.source.to_numpy(), expected):
        raise ValueError("Source seam violation")
    pieces, audits = [], {}
    for source, group in raw.groupby("source", sort=True):
        local = {**config, "daily_source": source}
        clean, audit = clean_daily(group.reset_index(drop=True), local, historical=True)
        pieces.append(clean)
        audits[source] = audit
    daily = pd.concat(pieces, ignore_index=True).sort_values(["symbol", "trade_date"]).reset_index(drop=True)
    return daily, {"input_sha256": config["daily_sha256"], "sources": audits,
                   "session_dates": sorted(str(pd.Timestamp(d).date()) for d in raw.trade_date.unique()),
                   "sealed_prices_loaded_by_this_loader": False,
                   "availability": "assumed_previous_EOD_18:00_not_publication_proof",
                   "pre2021_calendar": "provider_inferred_not_officially_verified"}


def build_packs(daily, config, *, sessions=None, prediction_date=None):
    """Build each history independently, preserving old warmup and common tail dates."""
    packs, frames, catalog = {}, {}, None
    grid = pd.DatetimeIndex(pd.to_datetime(sessions if sessions is not None else daily.trade_date.unique())).sort_values()
    for history, start in config["histories"].items():
        subset = daily.loc[daily.trade_date >= pd.Timestamp(start)].copy()
        frame, items = build_frame(subset, config, sessions=grid[grid >= pd.Timestamp(start)])
        # Builders can calculate legacy extras, but they NEVER enter the input tensor.
        columns = list(dict.fromkeys(name for names in config["feature_profiles"].values() for name in names))
        items = [next(item for item in items if item["feature"] == name) for name in columns]
        frames[history] = frame
        packs[history] = make_sequences(subset, frame, items, config, prediction_date=prediction_date)
        catalog = items
    return packs, frames, catalog


def log_spectrogram(sequence, n_fft, hop):
    """Periodic Hann, no padding/centering/detrending; log1p(|STFT|^2/sum(w^2)).

    Input [examples, features, trading sessions]; output [N, C, frequency, time].
    Units of frequency are cycles/trading-session, not Hz. No phase is retained.
    """
    x = np.asarray(sequence, dtype=np.float64)
    if x.ndim != 3 or n_fft < 2 or hop < 1 or n_fft > x.shape[-1] or not np.isfinite(x).all():
        raise ValueError("Invalid finite sequence/STFT settings")
    window = .5 - .5 * np.cos(2 * np.pi * np.arange(n_fft) / n_fft)
    # Right-align: the LAST window must end at the latest known observation.
    # Otherwise L60/n32/h8 silently drops the four most recent sessions.
    offset = (x.shape[-1] - n_fft) % hop
    frames = np.lib.stride_tricks.sliding_window_view(x, n_fft, axis=-1)[..., offset::hop, :]
    stft = np.fft.rfft(frames * window, axis=-1)
    power = np.square(np.abs(stft)) / np.square(window).sum()
    return np.ascontiguousarray(np.log1p(power).swapaxes(-2, -1), dtype=np.float32)


class InputTransform:
    """Fit sequence preprocessing and image-channel statistics on training only."""

    def __init__(self, spec, config):
        self.spec = copy.deepcopy(spec)
        self.sequence = SequenceNormalizer(config["feature_profiles"][spec["profile"]], spec["normalization"],
                                          spec["lookback"], config["preprocessing"]["correlation_threshold"])
        self.std_floor = config["spectral_std_floor"]

    def fit(self, pack, indices):
        self.sequence.fit(pack, indices)
        self.retained_columns = list(self.sequence.retained_columns)
        if self.spec["representation"] == "spectrogram":
            images = self.unscaled_images(self.sequence.transform(pack, indices))
            # Windows overlap: these moments define a training-distribution transform,
            # NOT additional independent observations or uncertainty estimates.
            self.image_mean = images.astype(float).mean(axis=(0, 2, 3), keepdims=True)
            self.image_std = np.maximum(images.astype(float).std(axis=(0, 2, 3), keepdims=True), self.std_floor)
        return self

    def unscaled_images(self, sequence):
        return log_spectrogram(sequence, self.spec["n_fft"], self.spec["hop"])

    def transform(self, pack, indices):
        x = self.sequence.transform(pack, indices)
        if self.spec["representation"] == "spectrogram":
            x = (self.unscaled_images(x) - self.image_mean) / self.image_std
        if not np.isfinite(x).all():
            raise ValueError("Nonfinite transformed model inputs")
        return np.ascontiguousarray(x, dtype=np.float32)
