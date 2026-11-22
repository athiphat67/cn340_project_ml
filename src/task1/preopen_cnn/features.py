"""Causal input channels, shared windows and training-only normalization.

The V3 balanced feature builder already shifts every observation. A window
ending on feature-frame target date t therefore contains observations through
t-1, never t. All candidates share the warmup needed by the longest window.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd
from sklearn.impute import SimpleImputer
from sklearn.preprocessing import RobustScaler, StandardScaler

from ..preopen_v3.features import BALANCED_PROFILES, build_balanced_features
from ..preopen_v3.models import TrainFeatureSelector
from ..preopen_v3.target import close_parity


@dataclass
class SequenceData:
    symbol: str
    frame: pd.DataFrame
    observations: np.ndarray
    ends: np.ndarray
    target_dates: pd.DatetimeIndex
    y: np.ndarray | None
    previous: np.ndarray
    columns: list[str]

    def __len__(self):
        return len(self.ends)


def feature_frame(daily, config, *, sessions=None):
    return build_balanced_features(daily, config, sessions=sessions)


def make_sequences(daily, frame, catalog, config, *, prediction_date=None):
    columns = [item["feature"] for item in catalog]
    longest = max(config["lookbacks"])
    packs = {}
    for symbol in config["symbols"]:
        stock = frame.loc[frame.symbol == symbol].sort_values("target_date").reset_index(drop=True)
        labels = daily.loc[daily.symbol == symbol].set_index("trade_date").close.map(close_parity)
        ends, targets = [], []
        for end in range(longest - 1, len(stock)):
            row = stock.iloc[end]
            if prediction_date is not None and row.target_date != pd.Timestamp(prediction_date):
                continue
            start = end - longest + 1
            if stock.history_sessions.iloc[start] < config["minimum_history"]:
                continue
            deadline = row.target_date.tz_localize(config["timezone"]) + pd.Timedelta(config["deadline_exclusive"])
            if (pd.isna(row.previous_close) or pd.isna(row.max_used_at)
                    or row.max_used_at >= deadline or row.calendar_gap_days > config["max_calendar_gap_days"]):
                continue
            if prediction_date is None:
                if row.target_date >= pd.Timestamp(config["sealed_start"]) or row.target_date not in labels:
                    continue
                targets.append(int(labels.loc[row.target_date]))
            ends.append(end)
        ends = np.asarray(ends, dtype=int)
        packs[symbol] = SequenceData(
            symbol, stock, stock[columns].to_numpy(dtype=float), ends,
            pd.DatetimeIndex(stock.target_date.iloc[ends]),
            np.asarray(targets, dtype=int) if prediction_date is None else None,
            stock.previous_integer_parity.iloc[ends].to_numpy(dtype=float), columns,
        )
    return packs


def profile_indices(pack, profile):
    return [pack.columns.index(name) for name in BALANCED_PROFILES[profile]]


def window_positions(pack, indices, lookback):
    indices = np.asarray(indices, dtype=int)
    if not len(indices) or (indices < 0).any() or (indices >= len(pack)).any():
        raise ValueError("Invalid sequence indices")
    ends = pack.ends[indices]
    if lookback < 2 or (ends < lookback - 1).any():
        raise ValueError("Insufficient sequence history")
    return ends[:, None] - np.arange(lookback - 1, -1, -1)[None, :]


class SequenceNormalizer:
    """Median/filter/scaler fit to unique input sessions of training windows only."""

    def __init__(self, profile, normalization, lookback, correlation_threshold=.98):
        self.profile, self.normalization, self.lookback = profile, normalization, lookback
        self.correlation_threshold = correlation_threshold

    def fit(self, pack, indices):
        self.input_columns = list(BALANCED_PROFILES[self.profile])
        positions = np.unique(window_positions(pack, indices, self.lookback))
        self.training_observation_positions = positions
        values = pack.observations[np.ix_(positions, profile_indices(pack, self.profile))]
        self.imputer = SimpleImputer(strategy="median", keep_empty_features=True).fit(values)
        imputed = self.imputer.transform(values)
        # maximum_features equals input width: ANOVA/supervised ranking never runs.
        self.selector = TrainFeatureSelector(self.correlation_threshold, len(self.input_columns))
        self.selector.fit(imputed, np.zeros(len(imputed)))
        selected = self.selector.transform(imputed)
        self.retained_columns = [self.input_columns[i] for i in self.selector.columns_]
        scalers = {"none": None, "standard": StandardScaler(), "robust": RobustScaler()}
        if self.normalization not in scalers:
            raise ValueError("Unknown normalization")
        self.scaler = scalers[self.normalization]
        if self.scaler is not None:
            self.scaler.fit(selected)
        return self

    def transform(self, pack, indices):
        positions = window_positions(pack, indices, self.lookback)
        values = pack.observations[positions][:, :, profile_indices(pack, self.profile)]
        flat = values.reshape(-1, len(self.input_columns))
        flat = self.selector.transform(self.imputer.transform(flat))
        if self.scaler is not None:
            flat = self.scaler.transform(flat)
        result = flat.reshape(len(positions), self.lookback, -1).transpose(0, 2, 1)
        if not np.isfinite(result).all():
            raise ValueError("Nonfinite normalized sequence")
        return np.ascontiguousarray(result, dtype=np.float32)


def summary_features(sequence):
    """Strong tabular controls get the same sequence: latest, window mean and std."""
    return np.concatenate([sequence[:, :, -1], sequence.mean(axis=2), sequence.std(axis=2)], axis=1)
