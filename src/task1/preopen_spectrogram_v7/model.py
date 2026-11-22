"""Train-only positive frequency gates, retaining V4's image-only compact CNN."""
from __future__ import annotations

import numpy as np
import torch
from torch import nn

from ..preopen_spectrogram_v4.features import image_layout
from ..preopen_spectrogram_v4.model import CompactCNN, network_for as old_network


def frequency_band_map(spec):
    layout = image_layout(spec)
    result = np.zeros((max(f for f, _ in layout), sum(t for _, t in layout)), dtype=np.int64)
    cuts = np.asarray(spec['frequency_cuts'])
    if cuts.tolist() != [.125, .25]:
        raise ValueError('Unregistered frequency boundaries')
    offset = 0
    for scale, (frequency, time) in zip(spec['scales'], layout, strict=True):
        bands = np.searchsorted(cuts, np.fft.rfftfreq(scale['n_fft']), side='right')
        if set(bands) != {0, 1, 2}:
            raise ValueError('Every registered scale needs all three physical frequency bands')
        result[:frequency, offset:offset+time] = bands[:, None]
        offset += time
    return result


class FrequencyGateCNN(CompactCNN):
    """Adaptation of frequency emphasis, not Jia's exact filter bank/preweights.

    softmax(logits)*3 is positive with sum3, initially all1. The same physical
    cycles/session bands apply to both resolutions and every image channel.
    Padding remains zero and is cropped before convolution by the inherited CNN.
    """
    def __init__(self, spec, inputs):
        super().__init__(spec, inputs)
        self.gate_logits = nn.Parameter(torch.zeros(3))
        self.register_buffer('band_map', torch.as_tensor(frequency_band_map(spec)))

    def forward(self, x):
        gates = torch.softmax(self.gate_logits, dim=0)*3
        return super().forward(x*gates[self.band_map][None, None])


def network_for(spec, inputs):
    return FrequencyGateCNN(spec, inputs) if spec.get('frequency_gate', False) else old_network(spec, inputs)
