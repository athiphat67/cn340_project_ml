"""Masked spectrogram encoder and optional ordered 1-D return/range encoder."""
import torch
from torch import nn
from torch.nn import functional as F
from src.task2.afternoon_spectrogram_v4.model import Network as SpectralNetwork


class Network(nn.Module):
    def __init__(self, prep, channels):
        super().__init__()
        self.spec = prep.spec
        if self.spec['image']:
            self.image = SpectralNetwork(prep.layouts, channels, 0)
        if self.spec['sequence']:
            s = prep.settings['sequence_network']
            self.conv1 = nn.Conv1d(2, s['width'], s['kernel'], padding=s['kernel']//2)
            self.conv2 = nn.Conv1d(s['width'], s['width'], s['kernel'], padding=s['kernel']//2)
            self.dropout = nn.Dropout(s['dropout'])
            self.bands = s['time_bands']
            count = s['width']*self.bands
            if self.spec['image']:
                count += self.image.output.in_features
                self.image.output = nn.Identity()
            self.output = nn.Linear(count, 1)

    def forward(self, images, sequence):
        if not self.spec['sequence']:
            return self.image(images, sequence.new_zeros((len(sequence), 0)))
        mask = sequence[:, -1:]
        h = self.dropout(F.gelu(self.conv1(sequence[:, :2]*mask)))*mask
        h = self.dropout(F.gelu(self.conv2(h)))*mask
        pieces = []
        for i in range(self.bands):
            lo, hi = i*h.shape[-1]//self.bands, (i+1)*h.shape[-1]//self.bands
            m = mask[:, :, lo:hi]
            pieces.append((h[:, :, lo:hi]*m).sum(-1)/m.sum(-1).clamp_min(1))
        if self.spec['image']:
            pieces.insert(0, self.image(images, sequence.new_zeros((len(sequence), 0))))
        return self.output(torch.cat(pieces, dim=1)).squeeze(1)
