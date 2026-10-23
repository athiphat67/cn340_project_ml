"""Boundary-aware causal features; generic train-only sequence preprocessing."""
from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.impute import SimpleImputer
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import RobustScaler, StandardScaler

from ..preopen_cnn.features import make_sequences, window_positions
from ..preopen_v3.features import build_balanced_features
from ..preopen_v3.models import TrainFeatureSelector
from ..target import official_set_tick_size


def projected_odd_probability(close, moves, *, minimum, beta):
    """Historical baht-move scenarios at today's known anchor, not a forecast label.

    Hypothetical prices need not be executable tick prices. This is a smoothed,
    unconditional rolling scenario feature, NOT a fitted conditional density.
    """
    values = float(close) + np.asarray(moves, dtype=float)
    values = values[np.isfinite(values) & (values > 0)]
    if len(values) < minimum:
        return np.nan
    return float(((np.floor(values).astype(np.int64) % 2).sum() + beta) / (len(values) + 2 * beta))


def feature_frame(daily, config, *, sessions=None):
    frame, original_catalog = build_balanced_features(daily, config, sessions=sessions)
    dates = pd.DatetimeIndex(frame.target_date.unique()).sort_values()
    window = config["empirical_move_window"]
    descriptions = {
        "previous_move_baht": ("C[t-1]-C[t-2]", "Absolute baht unit, not absolute value or percentage"),
        "boundary_up_atr20": ("(floor(C[t-1])+1-C[t-1])/ATR20[t-1]", "Distance to next higher integer boundary in ATR units"),
        "boundary_down_atr20": ("(C[t-1]-floor(C[t-1]))/ATR20[t-1]", "Distance to lower continuous boundary; zero at an integer, not a reachable-tick distance"),
        "tick_size_baht": ("official_SET_tick_size(C[t-1])", "Prior known grid regime; never the target's parity definition"),
        "empirical_odd_probability60": (f"(sum(floor(C[t-1]+past_move)%2)+beta)/(n+2*beta), last {window} completed moves", "Rolling baht-move scenarios projected at the last known close; no target-day move"),
        "mean_abs_move20_baht": (f"mean(abs(C.diff()),{config['movement_average_window']}) at t-1", "Typical absolute close-to-close change compared with the one-baht label width"),
        "previous_range_baht": ("H[t-1]-L[t-1]", "Completed daily range in baht"),
    }
    for symbol in config["symbols"]:
        stock = daily.loc[daily.symbol == symbol].set_index("trade_date").reindex(dates)
        close = stock.close.astype(float)
        moves = close.diff()
        previous = close.shift()
        mask = frame.symbol.eq(symbol)
        atr = pd.Series(frame.loc[mask, "atr_baht_20"].to_numpy(), index=dates).replace(0, np.nan)
        scenarios = pd.Series(np.nan, index=dates)
        for i in range(window, len(stock)):
            if pd.notna(close.iloc[i]):
                scenarios.iloc[i] = projected_odd_probability(
                    close.iloc[i], moves.iloc[i - window + 1:i + 1], minimum=window,
                    beta=config["empirical_beta_prior"])
        ticks = pd.Series([float(official_set_tick_size(p, trade_date=day)) if pd.notna(p) else np.nan
                           for day, p in close.items()], index=dates)
        values = {
            "previous_move_baht": moves.shift(),
            "boundary_up_atr20": (np.floor(previous) + 1 - previous) / atr,
            "boundary_down_atr20": (previous - np.floor(previous)) / atr,
            "tick_size_baht": ticks.shift(),
            "empirical_odd_probability60": scenarios.shift(),
            "mean_abs_move20_baht": moves.abs().rolling(config["movement_average_window"], min_periods=config["movement_average_window"]).mean().shift(),
            "previous_range_baht": (stock.high - stock.low).shift(),
        }
        for name, series in values.items():
            frame.loc[mask, name] = series.to_numpy()
    catalog = list(original_catalog) + [
        {"feature": name, "family": "boundary", "formula": formula, "rationale": reason,
         "availability": "Only completed sessions strictly before target_date; inherited availability assumption"}
        for name, (formula, reason) in descriptions.items()]
    used = set(name for names in config["feature_profiles"].values() for name in names)
    catalog = [item for item in catalog if item["feature"] in used]
    columns = [item["feature"] for item in catalog]
    if set(columns) != used:
        raise ValueError("Unimplemented configured feature")
    frame[columns] = frame[columns].replace([np.inf, -np.inf], np.nan)
    return frame, catalog


class SequenceNormalizer:
    """Reuse shared imputation/filter/scalers on unique training-session rows.

    Unlike the V1 wrapper this accepts explicitly registered column lists; no
    global profile registry or shared source is mutated to add research features.
    """

    def __init__(self, columns, normalization, lookback, correlation_threshold=.98):
        self.input_columns = list(columns)
        self.normalization, self.lookback = normalization, lookback
        self.correlation_threshold = correlation_threshold

    def fit(self, pack, indices):
        indices = np.asarray(indices, dtype=int)
        if not len(indices) or np.any(np.diff(indices) <= 0):
            raise ValueError("Training indices must be unique and chronological")
        self.training_observation_positions = np.unique(window_positions(pack, indices, self.lookback))
        self.column_indices = [pack.columns.index(name) for name in self.input_columns]
        values = pack.observations[np.ix_(self.training_observation_positions, self.column_indices)]
        scalers = {"none": "passthrough", "standard": StandardScaler(), "robust": RobustScaler()}
        if self.normalization not in scalers:
            raise ValueError("Unknown normalization")
        self.pipeline = Pipeline([
            ("imputer", SimpleImputer(strategy="median", keep_empty_features=True)),
            ("selector", TrainFeatureSelector(self.correlation_threshold, len(self.input_columns))),
            ("scaler", scalers[self.normalization]),
        ]).fit(values, np.zeros(len(values)))
        self.retained_columns = [self.input_columns[i] for i in self.pipeline.named_steps["selector"].columns_]
        return self

    def transform(self, pack, indices):
        if [pack.columns.index(name) for name in self.input_columns] != self.column_indices:
            raise ValueError("Feature order changed after preprocessing fit")
        positions = window_positions(pack, indices, self.lookback)
        values = pack.observations[positions][:, :, self.column_indices]
        flat = self.pipeline.transform(values.reshape(-1, len(self.column_indices)))
        tensor = flat.reshape(len(positions), self.lookback, -1).transpose(0, 2, 1)
        if not np.isfinite(tensor).all():
            raise ValueError("Nonfinite normalized sequence")
        return np.ascontiguousarray(tensor, dtype=np.float32)
