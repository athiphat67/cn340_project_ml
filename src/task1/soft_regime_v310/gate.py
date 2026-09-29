"""Regularized convex mixture; learn only from chronological OOF inputs."""
from __future__ import annotations

import numpy as np
from scipy.optimize import minimize
from scipy.special import expit
from sklearn.impute import SimpleImputer
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler


def design(state, preprocessor=None, constant=False):
    state = np.asarray(state, dtype=float)
    if constant:
        return np.ones((len(state), 1)), None
    if preprocessor is None:
        preprocessor = make_pipeline(SimpleImputer(strategy="median", keep_empty_features=True), StandardScaler())
        preprocessor.fit(state)
    z = preprocessor.transform(state)
    return np.column_stack([np.ones(len(z)), z]), preprocessor


def objective(beta, x, a, b, y, shrinkage, floor):
    sigma = expit(x @ beta)
    weight = floor + (1 - 2 * floor) * sigma
    probability = np.clip(weight * a + (1 - weight) * b, 1e-9, 1 - 1e-9)
    loss = -np.mean(y * np.log(probability) + (1-y) * np.log1p(-probability))
    loss += shrinkage * np.dot(beta, beta) / 2
    derivative = (probability-y) / (probability * (1-probability))
    derivative *= (a-b) * (1-2*floor) * sigma * (1-sigma)
    gradient = x.T @ derivative / len(y) + shrinkage * beta
    return float(loss), gradient


def fit_gate(state, a, b, y, config, constant=False):
    a, b, y = (np.asarray(v, dtype=float) for v in (a, b, y))
    if not (len(state) == len(a) == len(b) == len(y)):
        raise ValueError("Gate input length mismatch")
    if not (np.isfinite(a).all() and np.isfinite(b).all()
            and np.isin(y, [0, 1]).all() and ((a>=0)&(a<=1)&(b>=0)&(b<=1)).all()):
        raise ValueError("Invalid gate probabilities or labels")
    x, preprocessor = design(state, constant=constant)
    result = minimize(objective, np.zeros(x.shape[1]), jac=True, method="L-BFGS-B",
                      args=(x, a, b, y, config["gate_shrinkage"], config["minimum_component_weight"]),
                      options={"maxiter": config["gate_max_iter"], "gtol": 1e-9, "ftol": 1e-12})
    if not result.success:
        raise ValueError(f"Gate did not converge: {result.message}")
    return {"beta": result.x, "preprocessor": preprocessor, "constant": constant,
            "floor": config["minimum_component_weight"], "objective": float(result.fun)}


def apply_gate(model, state, a, b):
    x, _ = design(state, model["preprocessor"], model["constant"])
    weight = model["floor"] + (1 - 2*model["floor"]) * expit(x @ model["beta"])
    return weight * np.asarray(a) + (1-weight) * np.asarray(b), weight
