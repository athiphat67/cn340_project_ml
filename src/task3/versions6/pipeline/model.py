"""D9 network: a small 2D CNN on the 17x27 spectrogram plus a number branch.

mode "hybrid" uses both branches; "image" drops the number branch; "numbers" drops the CNN.
Everything after the concat is identical, so the three modes differ only in their input (D6).
`n_out` is 1 for the regression head (D1a) and the bin count for the HL-Gauss head (H6);
`n_channels` is 1 except for H2 (return + volume) and H3 (three days).
"""

from __future__ import annotations

import torch
from torch import nn


def _block(c_in: int, c_out: int) -> nn.Sequential:
    return nn.Sequential(nn.Conv2d(c_in, c_out, 3, padding=1), nn.BatchNorm2d(c_out),
                         nn.LeakyReLU(), nn.MaxPool2d(2))


class SpectrogramNet(nn.Module):
    def __init__(self, mode: str = "hybrid", n_numbers: int = 8, n_out: int = 1, n_channels: int = 1) -> None:
        super().__init__()
        if mode not in ("hybrid", "image", "numbers"):
            raise ValueError(f"unknown mode: {mode}")
        self.mode = mode
        self.cnn = nn.Sequential(_block(n_channels, 8), _block(8, 16), nn.Flatten()) if mode != "numbers" else None
        self.dense_numbers = nn.Sequential(nn.Linear(n_numbers, 16), nn.LeakyReLU()) if mode != "image" else None
        width = (384 if self.cnn is not None else 0) + (16 if self.dense_numbers is not None else 0)
        self.trunk = nn.Sequential(nn.Linear(width, 32), nn.LeakyReLU(), nn.Dropout(0.5), nn.Linear(32, n_out))

    def forward(self, image: torch.Tensor, numbers: torch.Tensor) -> torch.Tensor:
        parts = []
        if self.cnn is not None:
            parts.append(self.cnn(image))
        if self.dense_numbers is not None:
            parts.append(self.dense_numbers(numbers))
        out = self.trunk(torch.cat(parts, dim=1))
        return out.squeeze(1) if out.shape[1] == 1 else out
