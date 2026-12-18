"""Compact CNNs that preserve the native frequency and time axes."""

from __future__ import annotations

import torch
from torch import nn

from ..cnn_arch.models import ResidualBlock, conv_block


class InceptionBlock(nn.Module):
    def __init__(self, inputs: int, outputs: int) -> None:
        super().__init__()
        width = outputs // 3
        self.reduce = nn.Conv2d(inputs, width, 1, bias=False)
        self.branches = nn.ModuleList(
            nn.Conv2d(width, width, kernel, padding="same", bias=False)
            for kernel in ((1, 3), (3, 3), (3, 5))
        )
        self.project = nn.Sequential(nn.Conv2d(3 * width, outputs, 1, bias=False), nn.GroupNorm(1, outputs), nn.ReLU())

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        reduced = self.reduce(x)
        return self.project(torch.cat([branch(reduced) for branch in self.branches], dim=1))


class DenseBlock(nn.Module):
    def __init__(self, width: int, growth: int) -> None:
        super().__init__()
        self.layers = nn.ModuleList(conv_block(width + i * growth, growth) for i in range(3))

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        for layer in self.layers:
            x = torch.cat((x, layer(x)), dim=1)
        return x


class MBConv(nn.Module):
    def __init__(self, inputs: int, outputs: int) -> None:
        super().__init__()
        expanded = inputs * 2
        self.depthwise = nn.Sequential(
            nn.Conv2d(inputs, expanded, 1, bias=False), nn.GroupNorm(1, expanded), nn.SiLU(),
            nn.Conv2d(expanded, expanded, 3, padding=1, groups=expanded, bias=False),
            nn.GroupNorm(1, expanded), nn.SiLU(),
        )
        self.gate = nn.Sequential(
            nn.AdaptiveAvgPool2d(1), nn.Conv2d(expanded, inputs // 2, 1), nn.SiLU(),
            nn.Conv2d(inputs // 2, expanded, 1), nn.Sigmoid(),
        )
        self.project = nn.Sequential(nn.Conv2d(expanded, outputs, 1, bias=False), nn.GroupNorm(1, outputs))
        self.residual = inputs == outputs

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        hidden = self.depthwise(x)
        out = self.project(hidden * self.gate(hidden))
        return out + x if self.residual else out


def make_model(name: str, channels: int, width: int, dropout: float) -> nn.Module:
    output = 2 * width
    growth = width // 2
    stem = conv_block(channels, width)
    if name == "alexnet":
        wide_stem = nn.Sequential(
            nn.Conv2d(channels, width, (5, 3), padding=(2, 1), bias=False), nn.GroupNorm(1, width), nn.ReLU(),
        )
        layers = [wide_stem, conv_block(width, width), conv_block(width, output),
                  conv_block(output, output), conv_block(output, output)]
    elif name == "vgg":
        layers = [stem, conv_block(width, width), conv_block(width, width), conv_block(width, output),
                  conv_block(output, output), conv_block(output, output)]
    elif name == "inception":
        layers = [stem, InceptionBlock(width, width), InceptionBlock(width, output)]
    elif name == "resnet":
        layers = [stem, ResidualBlock(width, width), ResidualBlock(width, output), ResidualBlock(output, output)]
    elif name == "densenet":
        layers = [stem, DenseBlock(width, growth), nn.Conv2d(width + 3 * growth, width, 1),
                  DenseBlock(width, growth), nn.Conv2d(width + 3 * growth, output, 1), nn.ReLU()]
    elif name == "efficientnet":
        layers = [stem, MBConv(width, width), MBConv(width, output), MBConv(output, output)]
    else:
        raise ValueError(f"Unknown architecture {name}")
    return nn.Sequential(*layers, nn.AdaptiveAvgPool2d((3, 3)), nn.Flatten(),
                         nn.Linear(output * 9, output), nn.ReLU(), nn.Dropout(dropout), nn.Linear(output, 1))
