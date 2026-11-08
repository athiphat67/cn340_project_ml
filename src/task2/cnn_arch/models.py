"""Compact and residual single-channel 2D CNN candidates, trained from scratch."""

from __future__ import annotations

import torch
from torch import nn


def conv_block(inputs: int, outputs: int) -> nn.Sequential:
    return nn.Sequential(nn.Conv2d(inputs, outputs, 3, padding=1, bias=False),
                         nn.GroupNorm(1, outputs), nn.ReLU())


class ResidualBlock(nn.Module):
    """Two small convolutions with an identity or channel-projection shortcut."""

    def __init__(self, inputs: int, outputs: int) -> None:
        super().__init__()
        self.body = nn.Sequential(conv_block(inputs, outputs),
                                  nn.Conv2d(outputs, outputs, 3, padding=1, bias=False), nn.GroupNorm(1, outputs))
        self.shortcut = nn.Identity() if inputs == outputs else nn.Conv2d(inputs, outputs, 1, bias=False)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return torch.relu(self.body(x) + self.shortcut(x))


class SpectralCNN(nn.Module):
    """One image in, one logit out; no auxiliary input path exists."""

    def __init__(self, architecture: str, width: int, dense: int, dropout: float) -> None:
        super().__init__()
        if architecture not in {"compact", "residual"}:
            raise ValueError(f"unsupported architecture {architecture}")
        block = conv_block if architecture == "compact" else ResidualBlock
        self.net = nn.Sequential(block(1, width), nn.AvgPool2d(2), block(width, width * 2),
                                 block(width * 2, width * 4), nn.AdaptiveAvgPool2d(1), nn.Flatten(),
                                 nn.Linear(width * 4, dense), nn.ReLU(), nn.Dropout(dropout), nn.Linear(dense, 1))

    def forward(self, tensors: torch.Tensor) -> torch.Tensor:
        return self.net(tensors).squeeze(-1)
