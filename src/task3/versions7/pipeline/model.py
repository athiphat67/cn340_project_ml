"""E9 network: a small 2D CNN on the spectrogram plus a number branch.

Adapted from `src/task3/versions6/pipeline/model.py` (v7 may not import v6, AGENTS.md §1). Same
layers; the flatten width is computed from the image size because V-C is 5x21, not 17x27 (E9-a).
mode "hybrid" uses both branches; "image" drops the number branch. The v6 "numbers" mode is not
needed: the numbers-only comparator of v7 is the OLS F0-linear (E6-c).
"""

from __future__ import annotations

import torch
from torch import nn


def _block(c_in: int, c_out: int) -> nn.Sequential:
    return nn.Sequential(nn.Conv2d(c_in, c_out, 3, padding=1), nn.BatchNorm2d(c_out),
                         nn.LeakyReLU(), nn.MaxPool2d(2))


class SpectrogramNet(nn.Module):
    def __init__(self, mode: str, image_shape: tuple[int, int], n_numbers: int = 9) -> None:
        super().__init__()
        if mode not in ("hybrid", "image"):
            raise ValueError(f"unknown mode: {mode}")
        self.mode = mode
        self.cnn = nn.Sequential(_block(1, 8), _block(8, 16), nn.Flatten())
        self.dense_numbers = nn.Sequential(nn.Linear(n_numbers, 16), nn.LeakyReLU()) if mode == "hybrid" else None
        width = 16 * (image_shape[0] // 2 // 2) * (image_shape[1] // 2 // 2) + (16 if mode == "hybrid" else 0)
        self.trunk = nn.Sequential(nn.Linear(width, 32), nn.LeakyReLU(), nn.Dropout(0.5), nn.Linear(32, 1))

    def forward(self, image: torch.Tensor, numbers: torch.Tensor) -> torch.Tensor:
        parts = [self.cnn(image)]
        if self.dense_numbers is not None:
            parts.append(self.dense_numbers(numbers))
        return self.trunk(torch.cat(parts, dim=1)).squeeze(1)
