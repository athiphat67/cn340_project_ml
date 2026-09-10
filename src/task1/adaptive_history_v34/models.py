"""Training-policy helpers with fold-local exponential sample weights."""
from __future__ import annotations

import warnings

import numpy as np
import pandas as pd
from sklearn.exceptions import ConvergenceWarning

from ..pooled_flip_v3.models import make_model


def apply_policy(frame: pd.DataFrame, policy: dict) -> tuple[pd.DataFrame, np.ndarray | None]:
    work = frame.sort_values(["trade_date", "symbol"]).copy()
    dates = pd.DatetimeIndex(work.trade_date.unique()).sort_values()
    kind = policy["kind"]
    if kind == "control":
        return work, None
    if kind == "rolling":
        keep = dates[-min(int(policy["trading_days"]), len(dates)):]
        selected = work.loc[work.trade_date.isin(keep)].copy()
        return selected, None
    if kind == "exponential":
        half_life = float(policy["half_life_trading_days"])
        rank = {date: index for index, date in enumerate(dates)}
        latest = len(dates) - 1
        age = work.trade_date.map(lambda value: latest - rank[pd.Timestamp(value)]).to_numpy()
        weights = np.power(0.5, age / half_life)
        return work, weights.astype(float)
    raise ValueError(f"Unknown training policy: {kind}")


def fit(spec: dict, seed: int, train: pd.DataFrame, features: list[str],
        target_column: str, sample_weight: np.ndarray | None):
    target = train[target_column].to_numpy(dtype=int)
    if len(np.unique(target)) != 2:
        raise ValueError("Both training classes are required")
    model = make_model(spec, seed)
    parameters = {}
    if sample_weight is not None:
        if len(sample_weight) != len(train) or not np.isfinite(sample_weight).all():
            raise ValueError("Invalid sample weights")
        parameters[f"{model.steps[-1][0]}__sample_weight"] = sample_weight
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always", ConvergenceWarning)
        model.fit(train[features], target, **parameters)
    converged = not any(issubclass(item.category, ConvergenceWarning)
                        for item in caught)
    return model, converged
