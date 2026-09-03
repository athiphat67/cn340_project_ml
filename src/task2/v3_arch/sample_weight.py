"""Per-sample weights for the v3 pipeline.

Weights concentrate training on high-return, recent observations:

    w = |set_return(d)| * exp(-lambda * (T - t))

where ``set_return`` is the daily SET-close return from :mod:`target`, ``T`` is
the latest trade date, ``t`` is the row's trade date in calendar days, and
``lambda`` is the configurable decay (``preprocessing.sample_weight_lambda``).
This is a non-feature column and never enters the feature matrix.
"""

from __future__ import annotations

import math

import pandas as pd


def sample_weight_from_dates(
    set_return: pd.Series,
    trade_dates: pd.Series,
    lam: float = 0.01,
) -> pd.Series:
    """Compute ``w`` aligned to ``set_return`` using ``trade_dates`` for age.

    ``trade_dates`` must be index-aligned to ``set_return`` and carry datetime-like
    values. ``age`` is the number of calendar days before the latest observed trade
    date; ``w = |set_return| * exp(-lam * age)``. ``lam`` must be non-negative.
    """
    if lam < 0:
        raise ValueError(f"sample_weight lambda must be >= 0, got {lam}")
    dates = pd.to_datetime(trade_dates)
    latest = dates.max()
    age = (latest - dates).dt.days.astype("float64")
    factor = age.map(lambda a: math.exp(-lam * a))
    w = set_return.abs() * factor
    w.name = "sample_weight"
    return w