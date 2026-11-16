"""Deterministic expanding-window folds for Task 3 v5 development data."""

from __future__ import annotations

from datetime import date
from typing import Any


def generate_expanding_folds(
    dates: list[date], *, initial_train_sessions: int, fold_count: int
) -> list[dict[str, Any]]:
    ordered = sorted(set(dates))
    if len(ordered) != len(dates):
        raise ValueError("dates must be unique")
    if initial_train_sessions <= 0 or fold_count <= 0:
        raise ValueError("initial_train_sessions and fold_count must be positive")
    remaining = len(ordered) - initial_train_sessions
    if remaining < fold_count:
        raise ValueError("not enough validation dates for the requested folds")
    base, remainder = divmod(remaining, fold_count)
    validation_sizes = [base + (1 if index < remainder else 0) for index in range(fold_count)]
    folds = []
    validation_start = initial_train_sessions
    for index, validation_size in enumerate(validation_sizes, start=1):
        validation_end = validation_start + validation_size
        train = ordered[:validation_start]
        validation = ordered[validation_start:validation_end]
        folds.append(
            {
                "fold_id": index,
                "purge_days": 0,
                "train_start": train[0].isoformat(),
                "train_end": train[-1].isoformat(),
                "validation_start": validation[0].isoformat(),
                "validation_end": validation[-1].isoformat(),
                "train_dates": [day.isoformat() for day in train],
                "validation_dates": [day.isoformat() for day in validation],
            }
        )
        validation_start = validation_end
    return folds
