"""Paired existing image transforms; every learned statistic fits TRAIN only."""
from __future__ import annotations

import numpy as np

from ..preopen_spectrogram_v4.features import InputTransform
from ..preopen_spectrogram_v8.features import MinuteTransform


def chronological_indices(pack, indices, *, labels=False):
    indices = np.asarray(indices, dtype=int)
    if (indices.ndim != 1 or not len(indices) or (indices < 0).any() or (indices >= len(pack)).any()
            or (np.diff(indices) <= 0).any() or not pack.target_dates.is_monotonic_increasing
            or pack.target_dates.has_duplicates):
        raise ValueError('Indices and target dates must be unique, in bounds and chronological')
    if labels and (pack.y is None or not np.isin(pack.y[indices], [0, 1]).all()):
        raise ValueError('Training requires binary labels')
    return indices


class DualTransform:
    def __init__(self, spec, config):
        self.daily = InputTransform(spec['daily_spec'], config)
        self.minute = MinuteTransform(spec['minute_spec'], config)

    def fit(self, pack, indices):
        indices = chronological_indices(pack, indices)
        self.daily.fit(pack, indices)
        self.minute.fit(pack, indices)
        self.fit_dates = list(pack.target_dates[indices].strftime('%Y-%m-%d'))
        self.source_dates = list(pack.minute_source_dates[indices].strftime('%Y-%m-%d'))
        self.retained_columns = {'daily': self.daily.retained_columns, 'minute': self.minute.retained_columns}
        return self

    def transform(self, pack, indices):
        indices = chronological_indices(pack, indices)
        return self.daily.transform(pack, indices), self.minute.transform(pack, indices)
