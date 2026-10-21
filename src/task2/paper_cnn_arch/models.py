"""Published convolution layouts with explicit project-specific adaptations."""
from __future__ import annotations

import torch
from torch import nn


class PaperCNN(nn.Module):
    def __init__(self, architecture: str, shape: tuple[int, int, int], cfg: dict):
        super().__init__()
        settings = cfg["models"][architecture]
        if architecture == "jia":
            self.features = nn.Sequential(
                nn.Conv2d(1, 32, (3, 5), padding=(1, 2)), nn.LeakyReLU(settings["negative_slope"]),
                nn.MaxPool2d((3, 7)),
                nn.Conv2d(32, 32, (3, 5), padding=(1, 2)), nn.LeakyReLU(settings["negative_slope"]),
            )
        elif architecture == "tatane":
            # Figure 3: 15 -> 14 -> 7. Stride two in the second convolution
            # makes the diagram's otherwise undocumented downsampling explicit.
            self.features = nn.Sequential(
                nn.Conv2d(3, 25, 2), nn.ReLU(), nn.Dropout(settings["dropout"]),
                nn.Conv2d(25, 12, 2, stride=2), nn.ReLU(), nn.Dropout(settings["dropout"]),
            )
        elif architecture == "proposed":
            self.features = nn.Sequential(
                nn.Conv2d(1, 16, (1, 3), padding=(0, 1)), nn.ReLU(),
                nn.Conv2d(16, 32, (8, 1)), nn.ReLU(),
            )
        else:
            raise ValueError(f"unknown architecture: {architecture}")
        if architecture == "tatane" and tuple(shape) != (3, 15, 15):
            raise ValueError("Tatane input must be 3x15x15")
        if architecture == "proposed" and tuple(shape) != (1, 8, 6):
            raise ValueError("proposed input must be 1x8x6")
        # Shape discovery must not consume dropout's random stream.
        self.features.eval()
        with torch.no_grad():
            size = self.features(torch.zeros(1, *shape)).numel()
        self.features.train()
        layers = [nn.Flatten(), nn.Linear(size, settings["dense"]), nn.ReLU()]
        if architecture != "jia":
            layers.append(nn.Dropout(settings["dropout"]))
        layers.append(nn.Linear(settings["dense"], 1))
        self.head = nn.Sequential(*layers)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.head(self.features(x)).squeeze(-1)
