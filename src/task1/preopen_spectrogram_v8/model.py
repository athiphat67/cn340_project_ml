"""V4 compact CNN base, masked clock-position pooling and shared resolutions."""
from __future__ import annotations

import torch
from torch import nn
from torch.nn import functional as F

from ..preopen_spectrogram_v4.model import bounds
from ..preopen_spectrogram_v7.model import network_for as daily_network


def layout(spec):
    return [(s['n_fft']//2+1, (s['slots']-s['n_fft'])//s['hop']+1) for s in spec['minute_scales']]


def masked_readout(h, mask, frequencies, times):
    def pooled(lo, hi, start, end):
        m = mask[:, :, lo:hi, start:end]
        return (h[:, :, lo:hi, start:end]*m).sum((2, 3))/m.sum((2, 3)).clamp_min(1)
    fb, tb = bounds(h.shape[2], frequencies), bounds(h.shape[3], times)
    tiles = torch.stack([pooled(lo, hi, a, b) for lo, hi in fb for a, b in tb], dim=2).flatten(1)
    # Keep latest CLOCK frame; do not relocate the last observed frame across a gap.
    latest = torch.stack([pooled(lo, hi, h.shape[3]-1, h.shape[3]) for lo, hi in fb], dim=2).flatten(1)
    return torch.cat([tiles, latest], dim=1)


class MinuteCNN(nn.Module):
    def __init__(self, spec, inputs):
        super().__init__()
        w, k = spec['width'], spec['kernel']
        self.conv1 = nn.Conv2d(inputs-1, w, k, padding=k//2)
        self.conv2 = nn.Conv2d(w, w, k, padding=k//2)
        self.dropout = nn.Dropout(spec['dropout'])
        self.layout = layout(spec)
        self.frequency_bands, self.time_bands = spec['frequency_bands'], spec['time_bands']
        self.output = nn.Linear(w*self.frequency_bands*(self.time_bands+1), 1)

    def forward(self, x):
        if tuple(x.shape[2:]) != (max(f for f, _ in self.layout), sum(t for _, t in self.layout)):
            raise ValueError('Packed minute clock layout differs')
        offset, embeddings, active = 0, [], []
        for frequency, time in self.layout:
            image = x[:, :-1, :frequency, offset:offset+time]
            mask = x[:, -1:, :frequency, offset:offset+time]
            h = self.dropout(F.gelu(self.conv1(image*mask)))*mask
            h = self.dropout(F.gelu(self.conv2(h)))*mask
            embeddings.append(masked_readout(h, mask, self.frequency_bands, self.time_bands))
            active.append((mask.sum((1, 2, 3)) > 0).to(x.dtype))
            offset += time
        weights = torch.stack(active, dim=1)
        h = (torch.stack(embeddings, dim=1)*weights[:, :, None]).sum(1)/weights.sum(1, keepdim=True).clamp_min(1)
        # A day with no valid windows is retained, using the learned intercept.
        return self.output(h).squeeze(1)


def network_for(spec, inputs):
    return daily_network(spec, inputs) if spec['id'] == 'daily_control' else MinuteCNN(spec, inputs)
