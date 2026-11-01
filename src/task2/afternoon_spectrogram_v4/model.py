"""Small masked CNN encoders with an optional numeric context branch."""
import torch
from torch import nn
from src.task1.preopen_spectrogram_v8.model import MinuteCNN


class Network(nn.Module):
    def __init__(self,layouts,channels,tabular_count):
        super().__init__()
        encoders=[]; features=tabular_count
        for layout,count in zip(layouts,channels):
            encoder=MinuteCNN(layout,count)
            features+=encoder.output.in_features
            encoder.output=nn.Identity()
            encoders.append(encoder)
        self.encoders=nn.ModuleList(encoders)
        self.output=nn.Linear(features,1)

    def forward(self,images,tabular):
        embeddings=[net(image) for net,image in zip(self.encoders,images)]
        if tabular.shape[1]: embeddings.append(tabular)
        return self.output(torch.cat(embeddings,dim=1)).squeeze(1)
