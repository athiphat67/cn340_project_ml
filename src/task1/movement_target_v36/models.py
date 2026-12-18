"""Multiclass movement models and exact parity-probability projection."""
from __future__ import annotations

import warnings

import numpy as np
import pandas as pd
from sklearn.exceptions import ConvergenceWarning

from ..pooled_flip_v3.models import make_model


def fit_multiclass(spec: dict, seed: int, train: pd.DataFrame,
                   features: list[str], target_column: str):
    target = train[target_column].to_numpy(dtype=int)
    if len(np.unique(target)) < 3:
        raise ValueError("Movement target requires at least three classes")
    model = make_model(spec, seed)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always", ConvergenceWarning)
        model.fit(train[features], target)
    converged = not any(
        issubclass(item.category, ConvergenceWarning) for item in caught)
    return model, converged


def movement_to_final_odd_probability(model, frame: pd.DataFrame,
                                      features: list[str]) -> np.ndarray:
    probability = model.predict_proba(frame[features])
    classes = model.steps[-1][1].classes_.astype(int)
    odd_move = (np.abs(classes) % 2) == 1
    flip_probability = probability[:, odd_move].sum(axis=1)
    cutoff_parity = frame.cutoff_parity.to_numpy(dtype=int)
    return np.where(cutoff_parity == 0, flip_probability, 1 - flip_probability)
