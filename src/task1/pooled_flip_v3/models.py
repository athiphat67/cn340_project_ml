"""Finite, deterministic V3 model library with fold-local preprocessing."""
from __future__ import annotations

import warnings

import numpy as np
import pandas as pd
from sklearn.ensemble import ExtraTreesClassifier, HistGradientBoostingClassifier, RandomForestClassifier
from sklearn.exceptions import ConvergenceWarning
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.neural_network import MLPClassifier
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler


def make_model(spec: dict, seed: int):
    kind = spec['kind']
    if kind == 'logistic':
        estimator = LogisticRegression(C=spec['C'], max_iter=2500, random_state=seed)
    elif kind == 'forest':
        estimator = RandomForestClassifier(n_estimators=spec['n_estimators'], max_depth=spec['max_depth'],
            min_samples_leaf=spec['min_samples_leaf'], max_features='sqrt', random_state=seed, n_jobs=1)
    elif kind == 'extra_trees':
        estimator = ExtraTreesClassifier(n_estimators=spec['n_estimators'], max_depth=spec['max_depth'],
            min_samples_leaf=spec['min_samples_leaf'], max_features='sqrt', random_state=seed, n_jobs=1)
    elif kind == 'hist_gradient':
        estimator = HistGradientBoostingClassifier(max_iter=spec['max_iter'], max_leaf_nodes=spec['max_leaf_nodes'],
            min_samples_leaf=spec['min_samples_leaf'], learning_rate=spec['learning_rate'],
            l2_regularization=spec['l2_regularization'], random_state=seed)
    elif kind == 'mlp':
        estimator = MLPClassifier(hidden_layer_sizes=(spec['hidden_units'],), activation='tanh', solver='lbfgs',
            alpha=spec['alpha'], max_iter=spec['max_iter'], random_state=seed)
    else:
        raise ValueError(f'Unknown model kind: {kind}')
    return make_pipeline(SimpleImputer(strategy='median', add_indicator=True, keep_empty_features=True),
                         StandardScaler(), estimator)


def fit(spec: dict, seed: int, train: pd.DataFrame, features: list[str], target_column: str):
    target = train[target_column].to_numpy(dtype=int)
    if len(np.unique(target)) != 2:
        raise ValueError('Both training classes are required')
    model = make_model(spec, seed)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter('always', ConvergenceWarning)
        model.fit(train[features], target)
    converged = not any(issubclass(item.category, ConvergenceWarning) for item in caught)
    return model, converged


def final_odd_probability(model, frame: pd.DataFrame, features: list[str], target_type: str) -> np.ndarray:
    probability = model.predict_proba(frame[features])[:, 1]
    if target_type == 'direct':
        return probability
    if target_type == 'flip':
        parity = frame.cutoff_parity.to_numpy(dtype=int)
        return np.where(parity == 0, probability, 1 - probability)
    raise ValueError(f'Unknown target type: {target_type}')
