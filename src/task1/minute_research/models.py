"""Fold-local preprocessing and a deliberately finite candidate library."""
from __future__ import annotations

import warnings

import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.exceptions import ConvergenceWarning
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.neural_network import MLPClassifier
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler


def make_model(spec: dict, seed: int):
    if spec['kind'] == 'logistic':
        estimator = LogisticRegression(C=spec['C'], max_iter=2000, random_state=seed)
    elif spec['kind'] == 'forest':
        estimator = RandomForestClassifier(n_estimators=spec['n_estimators'], max_depth=spec['max_depth'],
                                           min_samples_leaf=spec['min_samples_leaf'], max_features='sqrt',
                                           random_state=seed, n_jobs=1)
    elif spec['kind'] == 'mlp':
        estimator = MLPClassifier(hidden_layer_sizes=(spec['hidden_units'],), activation='tanh', solver='lbfgs',
                                  alpha=spec['alpha'], max_iter=spec['max_iter'], random_state=seed)
    else:
        raise ValueError(f"Unknown model {spec['kind']}")
    return make_pipeline(SimpleImputer(strategy='median', keep_empty_features=True), StandardScaler(), estimator)


def fit_model(spec: dict, seed: int, train: pd.DataFrame, features: list[str]):
    if train.target.nunique() != 2:
        raise ValueError('Training fold must contain both target classes')
    model = make_model(spec, seed)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter('always', ConvergenceWarning)
        model.fit(train[features], train.target.to_numpy(dtype=int))
    converged = not any(issubclass(w.category, ConvergenceWarning) for w in caught)
    return model, converged


def baseline_probability(name: str, train: pd.DataFrame, prediction: pd.DataFrame) -> np.ndarray:
    prior = (train.target.sum() + 1) / (len(train) + 2)
    if name == 'majority':
        return np.full(len(prediction), prior)
    if name == 'cutoff':
        return prediction.cutoff_parity.fillna(prior).to_numpy(dtype=float)
    if name == 'transition60':
        recent = train.tail(60)
        probabilities = {}
        for parity in (0, 1):
            observed = recent.loc[recent.cutoff_parity == parity, 'target']
            probabilities[parity] = (observed.sum() + 1) / (len(observed) + 2)
        return prediction.cutoff_parity.map(probabilities).fillna(prior).to_numpy(dtype=float)
    raise ValueError(f'Unknown baseline {name}')
