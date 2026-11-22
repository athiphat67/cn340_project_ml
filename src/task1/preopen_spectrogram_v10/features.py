"""Deterministic signal/component ablations of the frozen masked M1 transform."""
from __future__ import annotations

import copy

import numpy as np

from ..preopen_spectrogram_v8.features import MinuteTransform as ParentTransform
from ..preopen_spectrogram_v9.features import chronological_indices


class MinuteTransform(ParentTransform):
    def __init__(self, spec, config):
        self.signal_indices = [config['minute_signals'].index(c) for c in spec['columns']]
        self.components = spec.get('spectral_components', 'power_real_imag')
        if self.components not in ['power_real_imag', 'power_only']:
            raise ValueError('Unregistered spectral component representation')
        local = {**config, 'minute_signals': list(spec['columns'])}
        super().__init__(spec, local)
        if self.components == 'power_only':
            self.image_channels = len(self.retained_columns)

    def project(self, pack):
        projected = copy.copy(pack)
        projected.minute = {key: (values[:, self.signal_indices, :], mask)
                            for key, (values, mask) in pack.minute.items()}
        return projected

    def fit(self, pack, indices):
        indices = chronological_indices(pack, indices)
        super().fit(self.project(pack), indices)
        return self

    def transform(self, pack, indices):
        indices = chronological_indices(pack, indices)
        image = super().transform(self.project(pack), indices)
        if self.components == 'power_only':
            image = image[:, [*range(len(self.retained_columns)), image.shape[1]-1]]
        return np.ascontiguousarray(image, dtype=np.float32)
