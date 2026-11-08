"""Portable fitted numeric transforms and exact selected inference architectures."""
import json
from pathlib import Path
import numpy as np
import torch
from torch import nn
from torch.nn import functional as F


def load_numeric(folder,symbol):
    root=Path(folder);meta=json.loads((root/f'{symbol}_afternoon.json').read_text())
    with np.load(root/f'{symbol}_afternoon.npz',allow_pickle=False) as z:
        def decode(v):
            if isinstance(v,dict):
                if set(v)=={'array'}:return z[v['array']].copy()
                return {k:decode(x) for k,x in v.items()}
            if isinstance(v,list):return [decode(x) for x in v]
            return v
        return decode(meta)


def image(values,mask,prep):
    mean,std,im_mean,im_std=prep['parameters'];n=8;hop=2
    normalized=np.where(mask[:,None,:],(values.astype(float)-mean)/std,0.)
    frames=np.lib.stride_tricks.sliding_window_view(normalized[...,1:],n,axis=-1)[...,::hop,:]
    support=np.lib.stride_tricks.sliding_window_view(mask[...,1:],n,axis=-1)[:,::hop].all(-1)
    w=.5-.5*np.cos(2*np.pi*np.arange(n)/n)
    z=np.fft.rfft(frames*w,axis=-1)/np.sqrt((w*w).sum());z=z.swapaxes(-1,-2)
    core=np.concatenate([np.log1p(abs(z)**2),np.arcsinh(z.real),np.arcsinh(z.imag)],axis=1)
    core=np.where(support[:,None,None,:],(core-im_mean)/im_std,0.)
    meta=np.broadcast_to(support[:,None,None,:],(len(values),1,core.shape[2],core.shape[3]))
    return np.ascontiguousarray(np.concatenate([core,meta],axis=1),dtype=np.float32)


def standard(values,spec):return (values-spec['mean'])/spec['scale']


def reduce(values,spec):
    values=standard(values,spec['scaler'])
    if spec.get('pca') is not None:
        p=spec['pca'];values=values@p['components'].T-p['mean'][None,:]@p['components'].T
        if p['whiten']:values/=np.maximum(np.sqrt(p['variance']),np.finfo(p['variance'].dtype).eps)
    return values/np.sqrt(values.shape[1])


class Encoder(nn.Module):
    def __init__(self,spec,state):
        super().__init__();w=spec['width'];k=spec['kernel'];self.fb=spec['frequency_bands'];self.tb=spec['time_bands']
        self.conv1=nn.Conv2d(8,w,k,padding=k//2);self.conv2=nn.Conv2d(w,w,k,padding=k//2)
        self.load_state_dict({k.removeprefix('image.'):torch.from_numpy(v) for k,v in state.items() if k.startswith(('image.conv1.','image.conv2.'))})
        self.eval()
    def forward(self,x):
        h=x[:,:-1];m=x[:,-1:];h=F.gelu(self.conv1(h*m))*m;h=F.gelu(self.conv2(h))*m
        bounds=lambda n,b:[(i*n//b,((i+1)*n+b-1)//b) for i in range(b)]
        def pool(lo,hi,start,end):
            weight=m[:,:,lo:hi,start:end]
            return (h[:,:,lo:hi,start:end]*weight).sum((2,3))/weight.sum((2,3)).clamp_min(1)
        fb,tb=bounds(h.shape[2],self.fb),bounds(h.shape[3],self.tb)
        tiles=torch.stack([pool(lo,hi,a,b) for lo,hi in fb for a,b in tb],dim=2).flatten(1)
        latest=torch.stack([pool(lo,hi,h.shape[3]-1,h.shape[3]) for lo,hi in fb],dim=2).flatten(1)
        return torch.cat([tiles,latest],dim=1)*(m.sum((1,2,3))>0)[:,None]


def radial_tensor(values,centers,gamma):
    return torch.exp(-gamma*torch.cdist(torch.from_numpy(values.astype(float)),torch.from_numpy(centers)).square())


def probability(model,x,mask,context):
    base=image(x,mask,model['base_prep'])
    if model['symbol']=='ADVANC':
        values=standard(base.reshape(len(x),-1).astype(float),model['spectral_scaler'])
        extra=standard(context,model['context_scaler'])
        hidden=radial_tensor(values,model['centers'],model['gamma'])
        with torch.inference_mode():logit=F.linear(torch.cat([hidden,torch.from_numpy(extra)],dim=1),torch.from_numpy(model['coefficient']),torch.from_numpy(model['intercept'])).squeeze(1)
    else:
        spectral=base.reshape(len(x),-1).astype(float)
        core=image(x,mask,model['transfer_prep']);inp=np.ascontiguousarray(np.concatenate([core[:,:6],np.zeros((len(core),2,*core.shape[2:]),np.float32),core[:,-1:]],axis=1),dtype=np.float32)
        with torch.inference_mode():learned=np.concatenate([Encoder(model['encoder_spec'],state)(torch.from_numpy(inp)).numpy() for state in model['states']],axis=1)
        groups=[spectral,learned,context[:,:68],context[:,68:]]
        values=np.concatenate([reduce(g,s) for g,s in zip(groups,model['reducers'])],axis=1)
        hidden=radial_tensor(values,model['centers'],model['gamma'])
        with torch.inference_mode():logit=F.linear(hidden,torch.from_numpy(model['coefficient'][:,:len(model['centers'])]),torch.from_numpy(model['intercept'])).squeeze(1)
        logit=logit+torch.from_numpy(values@model['coefficient'][0,len(model['centers']):])
    return torch.sigmoid(logit).detach().numpy()
