"""Explicit CPU/CUDA execution, synchronized timing and bounded inference."""
from __future__ import annotations

import numpy as np
import torch


def resolve_device(cfg: dict) -> torch.device:
    requested = cfg['training']['device']
    if requested not in {'cpu','cuda','auto'}:
        raise ValueError('device must be cpu, cuda or auto')
    if requested=='cuda' and not torch.cuda.is_available():
        raise RuntimeError('CUDA requested but unavailable; use the GPU environment or explicitly select cpu')
    device = torch.device('cuda' if requested=='cuda' or (requested=='auto' and torch.cuda.is_available()) else 'cpu')
    if device.type=='cuda':
        # Retain FP32 and repeatable convolution choices; no mixed precision.
        torch.backends.cudnn.benchmark = False
        torch.backends.cudnn.deterministic = True
        torch.backends.cudnn.allow_tf32 = False
        torch.backends.cuda.matmul.allow_tf32 = False
    return device


def synchronize(device: torch.device) -> None:
    if device.type=='cuda':
        torch.cuda.synchronize(device)


def runtime_info(cfg: dict) -> dict:
    device = resolve_device(cfg)
    info = {'device':device.type,'torch':torch.__version__,'cuda_build':torch.version.cuda,
            'inference_batch_size':cfg['training']['inference_batch_size'],'precision':'float32'}
    if device.type=='cuda':
        properties = torch.cuda.get_device_properties(device)
        info.update(gpu_name=properties.name,gpu_total_bytes=properties.total_memory,
                    compute_capability=[properties.major,properties.minor],
                    cudnn_deterministic=torch.backends.cudnn.deterministic)
    return info


def batch_logits(model,X: np.ndarray,device: torch.device,batch_size: int) -> np.ndarray:
    model.eval()
    scores = []
    with torch.no_grad():
        for start in range(0,len(X),batch_size):
            inputs = torch.as_tensor(X[start:start+batch_size],dtype=torch.float32).to(device)
            scores.append(model(inputs).detach().cpu().numpy())
    return np.concatenate(scores)


def batch_scores(model,X: np.ndarray,device: torch.device,batch_size: int) -> np.ndarray:
    model.eval()
    scores = []
    with torch.no_grad():
        for start in range(0,len(X),batch_size):
            inputs = torch.as_tensor(X[start:start+batch_size],dtype=torch.float32).to(device)
            scores.append(torch.sigmoid(model(inputs)).detach().cpu().numpy())
    return np.concatenate(scores)
