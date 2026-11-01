"""Same-capacity duplicate/peer controls, with optional prior bias initialization."""
from dataclasses import dataclass
import numpy as np
import torch
from torch import nn
from src.task2.afternoon_spectrogram_v4.model import Network
from src.task2.afternoon_spectrogram_v4.training import tensors


class Net(nn.Module):
    def __init__(self,layouts,channels,hidden,dropout):
        super().__init__();self.base=Network(layouts,channels,0)
        if len(layouts)>1:
            count=self.base.output.in_features;self.base.output=nn.Identity()
            self.head=nn.Sequential(nn.Linear(count,hidden),nn.GELU(),nn.Dropout(dropout),nn.Linear(hidden,1))
        else:self.head=None

    def initialize_prior(self,prior):
        bias=self.base.output.bias if self.head is None else self.head[-1].bias
        value=np.log(prior/(1-prior))
        with torch.no_grad():bias.fill_(float(value))

    def forward(self,images,tab):
        z=self.base(images,tab)
        return self.head(z).squeeze(1) if self.head is not None else z


@dataclass
class Fitted:
    prep: object
    states: list
    evidence: dict

    def predict(self,packs,data,indices):
        images,tab=tensors(self.prep.transform(packs,data,indices));members=[]
        for state in self.states:
            net=Net(self.prep.layouts,[x.shape[1] for x in images],self.prep.settings['readout_width'],self.prep.settings['network']['dropout'])
            net.load_state_dict(state);net.eval()
            with torch.inference_mode():members.append(torch.sigmoid(net(images,tab)).numpy().astype(float))
        return np.mean(members,axis=0)
