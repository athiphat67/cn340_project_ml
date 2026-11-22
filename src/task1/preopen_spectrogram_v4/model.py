"""Small shared encoder; coarse ordered time/frequency tiles plus latest frame."""
from __future__ import annotations

import torch
from torch import nn
from torch.nn import functional as F

from ..preopen_spectrogram_v3.model import network_for as original_network
from .features import image_layout


def bounds(size, bands):
    return [(i*size//bands, ((i+1)*size+bands-1)//bands) for i in range(bands)]


def ordered_readout(h, frequencies, times):
    """Explicit adaptive-bin means retain coarse position with deterministic CUDA."""
    fb, tb = bounds(h.shape[2], frequencies), bounds(h.shape[3], times)
    tiles = torch.stack([h[:, :, lo:hi, start:end].mean((2, 3)) for lo, hi in fb for start, end in tb], dim=2).flatten(1)
    latest = torch.stack([h[:, :, lo:hi, -1].mean(2) for lo, hi in fb], dim=2).flatten(1)
    return torch.cat([tiles, latest], dim=1)


class CompactCNN(nn.Module):
    def __init__(self, spec, inputs):
        super().__init__()
        w, k = spec['width'], spec['kernel']
        self.conv1 = nn.Conv2d(inputs, w, k, padding=k//2)
        self.conv2 = nn.Conv2d(w, w, k, padding=k//2)
        self.dropout = nn.Dropout(spec['dropout'])
        self.layout = image_layout(spec)
        self.frequency_bands, self.time_bands = spec['frequency_bands'], spec['time_bands']
        self.output = nn.Linear(w*self.frequency_bands*(self.time_bands+1), 1)

    def forward(self, x):
        if tuple(x.shape[2:]) != (max(f for f, _ in self.layout), sum(t for _, t in self.layout)):
            raise ValueError('Packed STFT layout differs from registered scales')
        offset, embeddings = 0, []
        for frequency, time in self.layout:
            image = x[:, :, :frequency, offset:offset+time]
            h = self.dropout(F.gelu(self.conv1(image)))
            h = self.dropout(F.gelu(self.conv2(h)))
            embeddings.append(ordered_readout(h, self.frequency_bands, self.time_bands))
            offset += time
        # Shared weights and average embedding: multi-scale adds no parameters.
        return self.output(torch.stack(embeddings).mean(0)).squeeze(1)


def network_for(spec, inputs):
    if spec['model_kind'] == 'control':
        return original_network(spec, inputs)
    if spec['model_kind'] == 'compact':
        return CompactCNN(spec, inputs)
    raise ValueError('Unregistered CNN kind')
