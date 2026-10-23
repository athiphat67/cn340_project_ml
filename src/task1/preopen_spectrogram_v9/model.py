"""Two existing image-only encoders with one joint linear classification head."""
from __future__ import annotations

import torch
from torch import nn

from ..preopen_spectrogram_v7.model import network_for as daily_network
from ..preopen_spectrogram_v8.model import MinuteCNN


class DualCNN(nn.Module):
    def __init__(self, spec, inputs):
        super().__init__()
        self.daily = daily_network(spec['daily_spec'], inputs[0])
        self.minute = MinuteCNN(spec['minute_spec'], inputs[1])
        # Reuse the exact frozen conv/masking/readout paths. Replacing the
        # classification layers exposes their image embeddings, not raw data.
        dimension = self.daily.output.in_features+self.minute.output.in_features
        self.daily.output = nn.Identity()
        self.minute.output = nn.Identity()
        self.output = nn.Linear(dimension, 1)

    def forward(self, x):
        if not isinstance(x, (tuple, list)) or len(x) != 2 or len(x[0]) != len(x[1]):
            raise ValueError('Aligned daily and minute image batches required')
        return self.output(torch.cat([self.daily(x[0]), self.minute(x[1])], dim=1)).squeeze(1)
