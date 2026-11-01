"""Chronological early stopping, then fresh refit with training-only transforms."""
from dataclasses import dataclass
import random
import numpy as np
import torch
from torch.nn import functional as F

from .features import Transform
from .model import Network


def tensors(values):
    images,tabular=values
    return [torch.as_tensor(x) for x in images],torch.as_tensor(tabular)


def train(values,labels,layouts,settings,seed,epochs,validation=None):
    random.seed(seed); np.random.seed(seed); torch.manual_seed(seed)
    torch.set_num_threads(settings['cpu_threads']); torch.use_deterministic_algorithms(True)
    images,tabular=tensors(values)
    net=Network(layouts,[x.shape[1] for x in images],tabular.shape[1])
    optimizer=torch.optim.AdamW(net.parameters(),lr=settings['learning_rate'],weight_decay=settings['weight_decay'])
    y=torch.as_tensor(np.asarray(labels,dtype=np.float32))
    if validation is not None:
        vi,vt=tensors(validation[0]); vy=torch.as_tensor(np.asarray(validation[1],dtype=np.float32))
    history=[]; best=float('inf'); best_epoch=1; stale=0
    for epoch in range(1,epochs+1):
        net.train(); losses=[]
        for batch in torch.randperm(len(y)).split(settings['batch_size']):
            optimizer.zero_grad(set_to_none=True)
            loss=F.binary_cross_entropy_with_logits(net([x[batch] for x in images],tabular[batch]),y[batch])
            if not torch.isfinite(loss): raise ValueError('Nonfinite CNN loss')
            loss.backward(); torch.nn.utils.clip_grad_norm_(net.parameters(),settings['gradient_clip'],error_if_nonfinite=True)
            optimizer.step(); losses.append(float(loss.detach())*len(batch))
        entry={'epoch':epoch,'train_bce':sum(losses)/len(y)}
        if validation is not None:
            net.eval()
            with torch.inference_mode(): valid=float(F.binary_cross_entropy_with_logits(net(vi,vt),vy))
            entry['early_tail_bce']=valid
            if not np.isfinite(valid): raise ValueError('Nonfinite validation loss')
            if valid<best-settings['min_delta']: best,best_epoch,stale=valid,epoch,0
            else: stale+=1
        history.append(entry)
        if validation is not None and epoch>=settings['min_epochs'] and stale>=settings['patience']: break
    return {k:v.detach().cpu().clone() for k,v in net.state_dict().items()},best_epoch if validation is not None else epochs,history


@dataclass
class Fitted:
    prep: object
    states: list
    evidence: dict

    def predict(self,packs,data,indices):
        images,tabular=tensors(self.prep.transform(packs,data,indices))
        members=[]
        for state in self.states:
            net=Network(self.prep.layouts,[x.shape[1] for x in images],tabular.shape[1])
            net.load_state_dict(state); net.eval()
            with torch.inference_mode(): members.append(torch.sigmoid(net(images,tabular)).numpy().astype(float))
        return np.mean(members,axis=0)


def fit(packs,data,indices,spec,settings,columns):
    indices=np.asarray(indices,dtype=int)
    if not len(indices) or not data.trade_date.iloc[indices].is_monotonic_increasing: raise ValueError('Unordered CNN training')
    t=settings['training']; n=max(t['early_tail_minimum'],int(np.ceil(len(indices)*t['early_tail_fraction'])))
    first,tail=indices[:-(n+t['gap'])],indices[-n:]
    if len(first)<20: raise ValueError('Insufficient early-training history')
    early=Transform(spec,settings,columns).fit(packs,data,first)
    early_x=early.transform(packs,data,first); valid_x=early.transform(packs,data,tail)
    labels=data.target_up.to_numpy(dtype=int)
    epochs=[]; curves=[]
    for seed in settings['seeds']:
        _,epoch,curve=train(early_x,labels[first],early.layouts,t,seed,t['max_epochs'],(valid_x,labels[tail]))
        epochs.append(epoch); curves.append(curve)
    prep=Transform(spec,settings,columns).fit(packs,data,indices)
    values=prep.transform(packs,data,indices)
    states=[]
    for seed,epoch in zip(settings['seeds'],epochs):
        state,_,_=train(values,labels[indices],prep.layouts,t,seed,epoch); states.append(state)
    model=Fitted(prep,states,{'training_end':str(data.trade_date.iloc[indices[-1]].date()),
        'training_rows':len(indices),'early_training_end':str(data.trade_date.iloc[first[-1]].date()),
        'early_tail_start':str(data.trade_date.iloc[tail[0]].date()),'early_normalizer_dates':early.fit_dates,
        'normalizer_dates':prep.fit_dates,'seeds':settings['seeds'],'selected_epochs':epochs,'early_curves':curves,
        'parameters':sum(v.numel() for v in states[0].values())})
    p=model.predict(packs,data,indices)
    model.evidence['train_resubstitution_accuracy_NOT_FORECAST']=float(((p>=.5)==labels[indices]).mean())
    return model
