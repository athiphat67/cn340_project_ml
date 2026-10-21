"""Discarded synthetic training-step profiling, without predictive claims."""
from __future__ import annotations

import math
import time
import numpy as np
import torch
from v3_arch.models.torch_training import WeightedBinaryFocalLoss
from .models import make_model
from .config import default_config
from .runtime import resolve_device,synchronize,runtime_info


def profile_runtime(cfg: dict,audit: dict) -> dict:
    """Measure the largest declared width at both actual native input sizes."""
    torch.set_num_threads(cfg['training']['torch_threads'])
    device = resolve_device(cfg)
    parameters = {'width':max(cfg['search']['width']),'dense':max(cfg['search']['dense']),
                  'dropout':max(cfg['search']['dropout'])}
    batch_size = 64
    profiles = []
    for architecture in ['residual',*cfg['comparison']['architectures']]:
        for representation in ['return_power',*cfg['representation']['candidates']]:
            for lookback in cfg['representation']['lookbacks']:
                shape = audit['stocks']['KBANK']['tensor_shapes'][f'{representation}_{lookback}'][1:]
                if device.type=='cuda':
                    synchronize(device)
                    baseline_allocated = torch.cuda.memory_allocated(device)
                    torch.cuda.reset_peak_memory_stats(device)
                else:
                    baseline_allocated = None
                model = make_model(architecture,shape[0],parameters,cfg['seed']).to(device)
                optimizer = torch.optim.AdamW(model.parameters(),lr=.001)
                loss = WeightedBinaryFocalLoss(gamma=cfg['training']['focal_gamma'])
                inputs = torch.randn(batch_size,*shape,device=device)
                labels = torch.arange(batch_size,device=device).remainder(2).float()
                weights = torch.ones(batch_size,device=device)
                elapsed = []
                for step in range(3):
                    synchronize(device)
                    started = time.perf_counter()
                    optimizer.zero_grad(set_to_none=True)
                    loss(model(inputs),labels,weights).backward()
                    optimizer.step()
                    synchronize(device)
                    if step:
                        elapsed.append(time.perf_counter()-started)
                profiles.append({'architecture':architecture,'representation':representation,'lookback':lookback,
                    'shape':shape,'batch_size':batch_size,'width':parameters['width'],
                    'model_parameters':sum(p.numel() for p in model.parameters()),
                    'seconds_per_training_step':float(np.mean(elapsed)),
                    'batch_tensor_bytes':inputs.numel()*inputs.element_size(),
                    'gpu_baseline_allocated_bytes':baseline_allocated,
                    'gpu_peak_allocated_bytes':torch.cuda.max_memory_allocated(device) if device.type=='cuda' else None})
                del model,optimizer,inputs,labels,weights
                synchronize(device)
    # These are scenarios, not a wall-clock bound: validation, preprocessing,
    # caching, allocator behavior and concurrent execution add overhead.
    bounds = []
    full = default_config()
    for epochs in [7,full['training']['max_epochs']]:
        seconds = 0.
        for stock in audit['stocks'].values():
            for n_train,_ in stock['fold_counts']:
                inner = n_train-max(1,round(n_train*.15))-1
                for architecture,names in [('residual',cfg['representation']['candidates']),
                    *[(name,['selected']) for name in cfg['comparison']['architectures']]]:
                    for name in names:
                        relevant = [p['seconds_per_training_step'] for p in profiles if p['architecture']==architecture
                                    and (name=='selected' or p['representation']==name)]
                        seconds += max(relevant)*(full['comparison']['n_trials']*epochs*math.ceil(inner/batch_size)
                            +len(full['ensemble']['seeds'])*epochs*math.ceil(n_train/batch_size))
        bounds.append({'assumed_epochs_for_trials_and_refits':epochs,'serial_training_hours':seconds/3600})
    return {'profiles':profiles,'scenarios':bounds,
        'scope':'synthetic max-width training steps; no data fitting, accuracy measurement or saved model',
        'limitations':'serial training estimate only; excludes validation/data preparation and host-to-device batch transfers; actual settings, stopping and throughput vary',
        'runtime':runtime_info(cfg),
        'full_campaign_new_trials':4000,'full_campaign_outer_models':240}
