"""Small native-resolution adaptations; no ImageNet weights or RGB resizing."""
from __future__ import annotations

import torch
from torch import nn
from cnn_arch.models import ResidualBlock, conv_block
from v3_arch.models.torch_training import set_all_seeds


class InceptionBlock(nn.Module):
    def __init__(self, inputs: int, outputs: int):
        super().__init__()
        branch = max(2,outputs//3)
        self.reduce = nn.Sequential(nn.Conv2d(inputs,branch,1,bias=False),nn.GroupNorm(1,branch),nn.ReLU())
        self.branches = nn.ModuleList([nn.Conv2d(branch,branch,kernel,padding=(kernel[0]//2,kernel[1]//2),bias=False)
                                      for kernel in [(1,3),(3,3),(3,7)]])
        self.project = nn.Sequential(nn.Conv2d(branch*3,outputs,1,bias=False),nn.GroupNorm(1,outputs),nn.ReLU())

    def forward(self,x):
        x = self.reduce(x)
        return self.project(torch.cat([branch(x) for branch in self.branches],dim=1))


class SeparableBlock(nn.Module):
    def __init__(self,inputs: int,outputs: int):
        super().__init__()
        self.body = nn.Sequential(nn.Conv2d(inputs,inputs,3,padding=1,groups=inputs,bias=False),
                                 nn.Conv2d(inputs,outputs,1,bias=False),nn.GroupNorm(1,outputs),nn.ReLU(),
                                 nn.Conv2d(outputs,outputs,3,padding=1,groups=outputs,bias=False),
                                 nn.Conv2d(outputs,outputs,1,bias=False),nn.GroupNorm(1,outputs))
        self.shortcut = nn.Identity() if inputs==outputs else nn.Conv2d(inputs,outputs,1,bias=False)

    def forward(self,x):
        return torch.relu(self.body(x)+self.shortcut(x))


class SpectralModel(nn.Module):
    def __init__(self,architecture: str,channels: int,width: int,dense: int,dropout: float):
        super().__init__()
        blocks = {'residual':ResidualBlock,'inception':InceptionBlock,'xception':SeparableBlock}
        if architecture not in blocks:
            raise ValueError(f'unsupported architecture {architecture}')
        block = blocks[architecture]
        # Residual layout matches the original experiment, apart from its input
        # channel count. Every challenger uses the same downsampling/head.
        stem = conv_block(channels,width) if architecture=='xception' else block(channels,width)
        self.net = nn.Sequential(stem,nn.AvgPool2d(2),block(width,width*2),
            block(width*2,width*4),nn.AdaptiveAvgPool2d(1),nn.Flatten(),nn.Linear(width*4,dense),
            nn.ReLU(),nn.Dropout(dropout),nn.Linear(dense,1))

    def forward(self,x):
        return self.net(x).squeeze(-1)


def make_model(architecture: str,channels: int,params: dict,seed: int) -> SpectralModel:
    set_all_seeds(seed)
    return SpectralModel(architecture,channels,int(params['width']),int(params['dense']),float(params['dropout']))
