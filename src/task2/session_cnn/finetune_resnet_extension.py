"""Adapt four additional pretrained backbones to the existing STFT grid."""

from __future__ import annotations

from pathlib import Path

import torch
from torch import nn
from torchvision.models import resnet101, resnext50_32x4d, wide_resnet50_2

from .finetune_same_bar_stft import ResNetTransfer


TORCHVISION_BUILDERS = {
    "resnet101": resnet101, "wide_resnet50_2": wide_resnet50_2, "resnext50_32x4d": resnext50_32x4d,
}


class ExtensionTransfer(ResNetTransfer):
    """Reuse the fixed-prefix and final-block transfer interface."""

    def __init__(self, architecture: str, weights: Path | None = None) -> None:
        nn.Module.__init__(self)
        if architecture == "resnest50d":
            import timm
            from safetensors.torch import load_file

            backbone = timm.create_model("resnest50d.in1k", pretrained=False)
            if weights is not None:
                backbone.load_state_dict(load_file(str(weights)))
            backbone.conv1[0].stride = (1, 1)
            activation = backbone.act1
        else:
            backbone = TORCHVISION_BUILDERS[architecture](weights=None)
            if weights is not None:
                backbone.load_state_dict(torch.load(weights, map_location="cpu", weights_only=True))
            backbone.conv1.stride = (1, 1)
            activation = backbone.relu

        self.prefix = nn.Sequential(backbone.conv1, backbone.bn1, activation,
                                    backbone.layer1, backbone.layer2, backbone.layer3, *backbone.layer4[:-1])
        self.prefix.requires_grad_(False)
        self.block = backbone.layer4[-1]
        self.head = nn.Linear(backbone.fc.in_features, 1)
        self.initial_block = self._snapshot(self.block)
        self.eval()

