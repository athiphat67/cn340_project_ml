"""Estimators of the M4 candidate list (m4_specs.json D3).

The five M2 specs are delegated to ``m2.models.fit_spec`` unchanged; V10-V16
are built here. Every parameter comes from the registry — nothing in this file
chooses a value, it only applies the ones that were signed.

Three matrix modes, per the registry's preprocessing block: trees with native
missing-value support see ``NaN``; linear and neural specs see the imputed
constant plus one indicator column per feature that was imputed somewhere in
the training pool; everything else sees the imputed matrix M2 already used.
"""

from __future__ import annotations

import itertools
from dataclasses import dataclass, field
from typing import Any, Callable, Sequence

import numpy as np

from ..m2.dataset import Row
from ..m2.models import fit_spec as fit_m2_spec

#: Which matrix a spec is fitted on (m4_specs.json D3 preprocessing).
NAN_MODE = ("V10", "V13", "V14")
FLAG_MODE = ("RIDGE", "V11", "V15")

M2_SPECS = ("B0_RW", "B1_DRIFT", "B2_OLS_F0", "RIDGE", "ET_ENS5")


@dataclass
class Fitted:
    """One fitted spec. ``predict`` takes rows, so it owns its matrix mode."""

    spec: str
    predict: Callable[[Sequence[Row]], np.ndarray]
    sidecar: dict[str, Any] = field(default_factory=dict)
    spread: Any = None                   # across-seed dispersion, ensembles only


# --------------------------------------------------------------- design matrix

def mode_of(spec: str) -> str:
    if spec in NAN_MODE:
        return "nan"
    if spec in FLAG_MODE:
        return "flags"
    return "imputed"


def flag_names(rows: Sequence[Row], names: Sequence[str]) -> tuple[str, ...]:
    """Features imputed at least once in this training pool.

    A constant indicator carries nothing and StandardScaler turns it into a
    zero column, so the set is fitted on the training rows of this block like
    any other learned transform (L-D04) and frozen with it.
    """
    seen = {name for row in rows for name in row.reasons if name in set(names)}
    return tuple(name for name in names if name in seen)


def design(rows: Sequence[Row], names: Sequence[str], mode: str,
           flags: Sequence[str] = ()) -> np.ndarray:
    if mode == "nan":
        return np.asarray(
            [[np.nan if name in row.reasons else row.features[name] for name in names]
             for row in rows], dtype=float)
    base = np.asarray([row.vector(names) for row in rows], dtype=float)
    if mode != "flags" or not flags:
        return base
    marks = np.asarray([[1.0 if name in row.reasons else 0.0 for name in flags]
                        for row in rows], dtype=float)
    return np.column_stack([base, marks])


def targets(rows: Sequence[Row]) -> np.ndarray:
    return np.asarray([row.y_train for row in rows], dtype=float)


# ------------------------------------------------------------------- the grids

def grid_configs(spec: dict[str, Any]) -> list[dict[str, Any]]:
    """Cartesian product of ``grid`` on top of ``fixed``, in sorted key order."""
    fixed = dict(spec.get("fixed", {}))
    grid = spec.get("grid", {})
    if not grid:
        return [fixed]
    keys = sorted(grid)
    return [{**fixed, **dict(zip(keys, combo))}
            for combo in itertools.product(*(grid[key] for key in keys))]


# ------------------------------------------------------- the Huber MLP of V15

def _sizes(width: int, hidden: Sequence[int]) -> list[int]:
    return [width, *hidden, 1]


def _shapes(sizes: Sequence[int]) -> list[tuple[int, int]]:
    return [(sizes[i], sizes[i + 1]) for i in range(len(sizes) - 1)]


def _init_theta(sizes: Sequence[int], seed: int) -> np.ndarray:
    """Glorot uniform weights, zero biases (m4_specs.json D3 V15.init)."""
    rng = np.random.default_rng(seed)
    parts: list[np.ndarray] = []
    for fan_in, fan_out in _shapes(sizes):
        limit = np.sqrt(6.0 / (fan_in + fan_out))
        parts.append(rng.uniform(-limit, limit, size=fan_in * fan_out))
        parts.append(np.zeros(fan_out))
    return np.concatenate(parts)


def _unpack(theta: np.ndarray, sizes: Sequence[int]):
    weights, biases, at = [], [], 0
    for fan_in, fan_out in _shapes(sizes):
        weights.append(theta[at:at + fan_in * fan_out].reshape(fan_in, fan_out))
        at += fan_in * fan_out
        biases.append(theta[at:at + fan_out])
        at += fan_out
    return weights, biases


def _forward(weights, biases, x: np.ndarray) -> list[np.ndarray]:
    activations = [x]
    for index, (weight, bias) in enumerate(zip(weights, biases)):
        z = activations[-1] @ weight + bias
        activations.append(np.tanh(z) if index < len(weights) - 1 else z)
    return activations


def mlp_objective(theta: np.ndarray, x: np.ndarray, y: np.ndarray,
                  sizes: Sequence[int], delta: float, l2: float):
    """Mean Huber loss plus an L2 penalty on the weights, with its gradient."""
    weights, biases = _unpack(theta, sizes)
    activations = _forward(weights, biases, x)
    residual = activations[-1].ravel() - y
    n = residual.size

    large = np.abs(residual) > delta
    loss = float(np.where(large,
                          delta * (np.abs(residual) - 0.5 * delta),
                          0.5 * residual ** 2).sum() / n)
    grad_r = np.where(large, delta * np.sign(residual), residual) / n

    loss += l2 * float(sum((weight ** 2).sum() for weight in weights))

    upstream = grad_r.reshape(-1, 1)
    grads: list[np.ndarray] = []
    for index in range(len(weights) - 1, -1, -1):
        below = activations[index]
        grads.append(below.T @ upstream + 2.0 * l2 * weights[index])
        grads.append(upstream.sum(axis=0))
        if index:
            upstream = (upstream @ weights[index].T) * (1.0 - activations[index] ** 2)
    flat = np.concatenate([part.ravel() for pair in
                           zip(grads[-2::-2], grads[-1::-2]) for part in pair])
    return loss, flat


def fit_mlp(x: np.ndarray, y: np.ndarray, spec: dict[str, Any]) -> Callable:
    """Seed ensemble of L-BFGS-B fits; the mean predicts, the spread is reported."""
    from scipy.optimize import minimize

    sizes = _sizes(x.shape[1], spec["architecture"]["hidden_layer_sizes"])
    delta = float(spec["huber_delta_thb"])
    l2 = float(spec["l2_penalty"])
    options = {"maxiter": int(spec["optimiser"]["maxiter"]),
               "gtol": float(spec["optimiser"]["gtol"])}
    fitted = []
    for seed in spec["seeds"]:
        result = minimize(mlp_objective, _init_theta(sizes, seed), jac=True,
                          args=(x, y, sizes, delta, l2), method="L-BFGS-B",
                          options=options)
        fitted.append(_unpack(result.x, sizes))

    def stack_of(matrix: np.ndarray) -> np.ndarray:
        return np.vstack([_forward(weights, biases, matrix)[-1].ravel()
                          for weights, biases in fitted])

    return (lambda matrix: stack_of(matrix).mean(axis=0),
            lambda matrix: stack_of(matrix).std(axis=0, ddof=1))


# ------------------------------------------------------------ V13 / V14 pieces

def _hgb_classifier(params: dict[str, Any]):
    from sklearn.ensemble import HistGradientBoostingClassifier

    return HistGradientBoostingClassifier(**params)


def _constant_probability(value: float) -> Callable:
    return lambda matrix, v=value: np.full(len(matrix), v)


def fit_binary(matrix: np.ndarray, label: np.ndarray, params: dict[str, Any]) -> Callable:
    """P(label == 1). A pool that holds one class only answers with that class."""
    classes = np.unique(label)
    if classes.size < 2:
        return _constant_probability(float(classes[0]))
    model = _hgb_classifier(params).fit(matrix, label)
    index = list(model.classes_).index(1)
    return lambda x, m=model, i=index: m.predict_proba(x)[:, i]


def fit_ordinal(matrix: np.ndarray, y: np.ndarray, step: float, k: int,
                params: dict[str, Any]) -> Callable:
    """V14 — cumulative encoding on the tick lattice, decoded to a price gap."""
    classes = np.clip(np.round(y / step).astype(int), -k, k)
    thresholds = list(range(-k, k))
    heads = [fit_binary(matrix, (classes > threshold).astype(int), params)
             for threshold in thresholds]

    values = {c: step * c for c in range(-k, k + 1)}
    for edge in (-k, k):  # absorbing classes take their conditional mean
        members = y[classes == edge]
        if members.size:
            values[edge] = float(members.mean())
    order = list(range(-k, k + 1))
    lattice = np.asarray([values[c] for c in order], dtype=float)

    def predict(x: np.ndarray) -> np.ndarray:
        cumulative = np.column_stack([head(x) for head in heads])
        cumulative = np.clip(cumulative, 0.0, 1.0)
        cumulative = np.minimum.accumulate(cumulative, axis=1)  # heads may cross
        padded = np.column_stack([np.ones(len(x)), cumulative, np.zeros(len(x))])
        probabilities = padded[:, :-1] - padded[:, 1:]
        total = probabilities.sum(axis=1, keepdims=True)
        probabilities = np.divide(probabilities, total, out=np.zeros_like(probabilities),
                                  where=total > 0)
        return probabilities @ lattice

    return predict


# ------------------------------------------------------------------- the specs

def fit(spec: str, params: dict[str, Any], names: Sequence[str],
        train: Sequence[Row], context: dict[str, Any]) -> Fitted:
    """Fit one spec on one training pool and return a row-taking predictor."""
    mode = mode_of(spec)
    flags = flag_names(train, names) if mode == "flags" else ()
    x_train = design(train, names, mode, flags)
    y_train = targets(train)

    def matrix(rows: Sequence[Row]) -> np.ndarray:
        return design(rows, names, mode, flags)

    if spec in M2_SPECS:
        columns = list(names) + [f"{name}::imputed" for name in flags]
        inner = fit_m2_spec(spec, params, columns, x_train, y_train)
        spread = (None if inner.spread is None
                  else (lambda rows, f=inner.spread: f(matrix(rows))))
        return Fitted(spec, lambda rows: np.asarray(inner.predict(matrix(rows)), dtype=float),
                      {**inner.sidecar, "flag_columns": list(flags)}, spread)

    if spec == "V10":
        from sklearn.ensemble import HistGradientBoostingRegressor

        model = HistGradientBoostingRegressor(**params).fit(x_train, y_train)
        return Fitted(spec, lambda rows, m=model: m.predict(matrix(rows)), {"params": params})

    if spec == "V11":
        from sklearn.linear_model import ElasticNet
        from sklearn.preprocessing import StandardScaler

        scaler = StandardScaler().fit(x_train)
        model = ElasticNet(**params).fit(scaler.transform(x_train), y_train)
        return Fitted(spec, lambda rows, s=scaler, m=model: m.predict(s.transform(matrix(rows))),
                      {"params": params, "flag_columns": list(flags)})

    if spec == "V12":
        from sklearn.cross_decomposition import PLSRegression

        settings = dict(params)
        settings["n_components"] = min(int(settings["n_components"]), x_train.shape[1])
        model = PLSRegression(**settings).fit(x_train, y_train)
        return Fitted(spec, lambda rows, m=model: np.asarray(m.predict(matrix(rows))).ravel(),
                      {"params": settings})

    if spec == "V13":
        return _fit_hurdle(params, names, train, context, matrix, x_train, y_train)

    if spec == "V14":
        step = float(context["lattice_step"])
        k = int(context["K"])
        predict = fit_ordinal(x_train, y_train, step, k, params)
        return Fitted(spec, lambda rows, p=predict: p(matrix(rows)),
                      {"params": params, "K": k, "lattice_step": step})

    if spec == "V15":
        from sklearn.preprocessing import StandardScaler

        scaler = StandardScaler().fit(x_train)
        predict, spread = fit_mlp(scaler.transform(x_train), y_train, params)
        return Fitted(spec, lambda rows, s=scaler, p=predict: p(s.transform(matrix(rows))),
                      {"architecture": params["architecture"], "seeds": params["seeds"],
                       "huber_delta_thb": params["huber_delta_thb"],
                       "flag_columns": list(flags)},
                      lambda rows, s=scaler, f=spread: f(s.transform(matrix(rows))))

    raise ValueError(f"unregistered spec: {spec}")


def _fit_hurdle(params: dict[str, Any], names: Sequence[str], train: Sequence[Row],
                context: dict[str, Any], matrix, x_train: np.ndarray,
                y_train: np.ndarray) -> Fitted:
    """V13 — calibrated P(gap != 0) times the magnitude fitted on moving days."""
    from sklearn.calibration import CalibratedClassifierCV
    from sklearn.model_selection import TimeSeriesSplit

    label = (np.round(y_train, 2) != 0.0).astype(int)
    moving = [row for row, flag in zip(train, label) if flag == 1]
    if len(moving) < int(context["min_non_zero_rows"]):
        drift = float(y_train.mean()) if y_train.size else 0.0
        return Fitted("V13", lambda rows, v=drift: np.full(len(rows), v),
                      {"fallback": "B1_DRIFT", "reason": "TOO_FEW_NON_ZERO_ROWS",
                       "non_zero_rows": len(moving)})

    magnitude = context["magnitude"](moving)
    if np.unique(label).size < 2:
        probability = _constant_probability(float(label[0]))
    else:
        base = _hgb_classifier(params)
        calibrated = CalibratedClassifierCV(
            base, method=context["calibration_method"],
            cv=TimeSeriesSplit(n_splits=int(context["calibration_splits"]))).fit(x_train, label)
        index = list(calibrated.classes_).index(1)
        probability = lambda x, m=calibrated, i=index: m.predict_proba(x)[:, i]

    def predict(rows: Sequence[Row]) -> np.ndarray:
        return probability(matrix(rows)) * magnitude.predict(rows)

    return Fitted("V13", predict,
                  {"params": params, "magnitude_spec": magnitude.spec,
                   "non_zero_rows": len(moving)})
