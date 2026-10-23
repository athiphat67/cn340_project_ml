"""Same convolutional trunk; explicitly controlled frequency-aware readout."""
from __future__ import annotations

import torch
from torch import nn
from torch.nn import functional as F

from ..preopen_spectrogram.model import SpectrogramCNN


def band_readout(h, bands):
    """Ordered adaptive frequency averages, over all time and the latest frame.

    No raw numerical bypass. These are overlapping adaptive pooling bands when
    the frequency dimension is not divisible by bands, not disjoint FFT bins.
    Pooling across time is unchanged; only frequency-position information grows.
    """
    # Explicit adaptive-bin boundaries avoid nondeterministic CUDA backward in
    # adaptive_avg_pool2d. Slice means keep deterministic mode enabled.
    frequencies = h.shape[2]
    bounds = [(i * frequencies // bands, ((i + 1) * frequencies + bands - 1) // bands)
              for i in range(bands)]
    whole = torch.stack([h[:, :, lo:hi, :].mean(dim=(2, 3)) for lo, hi in bounds], dim=2).flatten(1)
    latest = torch.stack([h[:, :, lo:hi, -1].mean(dim=2) for lo, hi in bounds], dim=2).flatten(1)
    return torch.cat([whole, latest], dim=1)


class FrequencyBandCNN(SpectrogramCNN):
    def __init__(self, inputs, width=8, kernel=3, dropout=.25, bands=3):
        # Construct trunk in exactly the historical order. The larger head is
        # intentionally not a parameter-matched causal test of positional bias.
        super().__init__(inputs, width, kernel, dropout)
        if bands < 1:
            raise ValueError("At least one frequency band required")
        self.bands = bands
        self.output = nn.Linear(2 * width * bands, 1)

    def forward(self, x):
        h = self.dropout(F.gelu(self.conv1(x)))
        h = self.dropout(F.gelu(self.conv2(h)))
        return self.output(band_readout(h, self.bands)).squeeze(1)


def network_for(spec, inputs):
    args = (inputs, spec["width"], spec["kernel"], spec["dropout"])
    if spec["readout"] == "original":
        return SpectrogramCNN(*args)
    if spec["readout"] == "frequency_bands":
        return FrequencyBandCNN(*args, bands=spec["frequency_bands"])
    raise ValueError("Unregistered CNN readout")
