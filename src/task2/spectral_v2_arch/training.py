"""Inner balanced-accuracy stopping and fresh, fixed-epoch outer refits."""
from __future__ import annotations

import time
import numpy as np
import torch
from sklearn.metrics import balanced_accuracy_score

from cnn_arch.spectral import SpectralNormalizer
from v3_arch.models.torch_training import WeightedBinaryFocalLoss, train_torch_fixed_epochs
from .models import make_model
from .runtime import resolve_device,batch_logits,batch_scores,synchronize
from next_day_arch.target import NEXT_SESSION_OPEN_CLOSE_TARGET, configured_target


def select_epochs(architecture: str,params: dict,cfg: dict,X_train: np.ndarray,
                  y_train: np.ndarray,weights: np.ndarray,X_valid: np.ndarray,
                  y_valid: np.ndarray,trial=None) -> tuple[int,float,int]:
    device = resolve_device(cfg)
    model = make_model(architecture,X_train.shape[1],params,cfg['seed']).to(device)
    if sum(p.numel() for p in model.parameters()) > cfg['comparison']['parameter_limit']:
        raise ValueError('model exceeds declared parameter limit')
    optimizer = torch.optim.AdamW(model.parameters(),lr=params['lr'],weight_decay=params['weight_decay'])
    loss = WeightedBinaryFocalLoss(gamma=cfg['training']['focal_gamma'])
    settings = cfg['training']['scheduler']
    scheduler = (torch.optim.lr_scheduler.CosineAnnealingWarmRestarts(optimizer,T_0=settings['t_0'],
                 T_mult=settings['t_mult'],eta_min=settings['eta_min']) if settings['enabled'] else None)
    X,y,w = (torch.as_tensor(value,dtype=torch.float32) for value in (X_train,y_train,weights))
    generator = torch.Generator().manual_seed(cfg['seed'])
    best,best_epoch,stale = -1.,1,0
    for epoch in range(cfg['training']['max_epochs']):
        model.train()
        batches = list(torch.randperm(len(y),generator=generator).split(params['batch_size']))
        for number,batch in enumerate(batches):
            optimizer.zero_grad(set_to_none=True)
            value = loss(model(X[batch].to(device)),y[batch].to(device),w[batch].to(device))
            if not torch.isfinite(value):
                raise ValueError('nonfinite training loss')
            value.backward()
            optimizer.step()
            if scheduler:
                scheduler.step(epoch+number/len(batches))
        score = float(balanced_accuracy_score(y_valid,
            (batch_logits(model,X_valid,device,cfg['training']['inference_batch_size'])>=0).astype(int)))
        if trial is not None:
            trial.report(score,epoch)
        if score>best+1e-12:
            best,best_epoch,stale = score,epoch+1,0
        else:
            stale+=1
        if stale>=cfg['training']['patience']:
            break
    synchronize(device)
    return best_epoch,best,epoch+1


def refit_predict(architecture: str,params: dict,cfg: dict,X_train: np.ndarray,
                  y_train: np.ndarray,weights: np.ndarray,X_valid: np.ndarray,
                  epochs: int) -> tuple[np.ndarray,dict,int]:
    normalizer = SpectralNormalizer(cfg['preprocessing']['std_floor']).fit(X_train)
    train,valid = normalizer.transform(X_train),normalizer.transform(X_valid)
    scores,states = [],[]
    settings = {**cfg['training'],**params}
    device = resolve_device(cfg)
    synchronize(device)
    started = time.perf_counter()
    for seed in cfg['ensemble']['seeds']:
        model = make_model(architecture,train.shape[1],params,seed).to(device)
        fit = train_torch_fixed_epochs(model,train,y_train,weights,settings,seed,device,epochs)
        model.load_state_dict(fit['state'])
        scores.append(batch_scores(model,valid,device,cfg['training']['inference_batch_size']))
        states.append(fit['state'])
    synchronize(device)
    bundle = {'architecture':architecture,'target':configured_target(cfg),'channels':train.shape[1],'params':params,'states':states,
              'normalizer_mean':normalizer.mean,'normalizer_std':normalizer.std,'epochs':epochs,
              'seeds':cfg['ensemble']['seeds'],'threshold':.5,'refit_seconds':time.perf_counter()-started,
              'training_device':device.type,'inference_batch_size':cfg['training']['inference_batch_size']}
    return np.stack(scores),bundle,sum(p.numel() for p in model.parameters())


def predict_bundle(path: str,X: np.ndarray,device: str | None=None, *,
                   expected_target: str = NEXT_SESSION_OPEN_CLOSE_TARGET) -> np.ndarray:
    """Restore only trusted locally generated bundles; scores are uncalibrated."""
    bundle = torch.load(path,map_location='cpu',weights_only=False)
    if bundle.get('target') != expected_target:
        raise ValueError('saved CNN target differs from the requested target')
    target = resolve_device({'training':{'device':device or bundle.get('training_device','cpu')}})
    value = ((X-bundle['normalizer_mean'])/bundle['normalizer_std']).astype(np.float32)
    if not np.isfinite(value).all():
        raise ValueError('invalid restored normalization')
    scores = []
    for seed,state in zip(bundle['seeds'],bundle['states']):
        model = make_model(bundle['architecture'],bundle['channels'],bundle['params'],seed).to(target)
        model.load_state_dict(state)
        scores.append(batch_scores(model,value,target,bundle.get('inference_batch_size',128)))
    return np.mean(scores,axis=0)
