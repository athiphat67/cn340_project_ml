"""Lin2017 binary focal loss; Cui2019 normalized effective-count class weights.

Binary one-logit adaptation, not reproduction of RetinaNet or multi-class image
benchmarks. Class counts come only from the labels of the current training fit.
"""
from __future__ import annotations

import numpy as np
import torch
from torch.nn import functional as F


def fit_class_weights(y, spec):
    labels = np.asarray(y)
    if labels.ndim != 1 or not len(labels) or not np.isin(labels, [0, 1]).all():
        raise ValueError('Finite binary training labels required')
    counts = np.bincount(labels.astype(int), minlength=2)
    weights = np.ones(2, dtype=np.float64)
    if spec['loss_kind'] == 'cb_focal':
        beta = spec['beta']
        if not 0 <= beta < 1 or (counts == 0).any():
            raise ValueError('Class-balanced loss needs both classes and beta in [0,1)')
        if beta:
            effective = -np.expm1(counts*np.log(beta))/(1-beta)
            weights = 1/effective
            weights *= 2/weights.sum()  # Cui: sum of weights equals number of classes.
    return counts.tolist(), weights.tolist()


def binary_loss(logits, labels, spec, weights):
    kind = spec['loss_kind']
    if kind == 'bce':
        # Exact historical operation/reduction, important for the frozen control.
        return F.binary_cross_entropy_with_logits(logits, labels)
    if kind not in ('focal', 'cb_focal') or spec['gamma'] < 0:
        raise ValueError('Unregistered binary loss')
    ce = F.binary_cross_entropy_with_logits(logits, labels, reduction='none')
    factor = (-torch.expm1(-ce)).pow(spec['gamma'])
    losses = factor*ce
    if kind == 'cb_focal':
        losses = losses*weights[labels.long()]
    return losses.mean()
