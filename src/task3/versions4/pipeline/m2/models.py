"""Baselines and the two reference estimators (protocol §8, D07).

Fixed registered parameters, no search, no early stopping, no hidden inner
tuning (§4.3). Every learned object — the scaler included — is fitted on the
training rows of one block and then frozen for that block (§5).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Sequence

import numpy as np

from .features import F0

BASELINES = ("B0_RW", "B1_DRIFT", "B2_OLS_F0")
MODELS = ("RIDGE", "ET_ENS5")


@dataclass
class Fitted:
    """One fitted spec plus the sidecar that proves what it was fitted on."""

    spec: str
    predict: Any
    sidecar: dict[str, Any]
    spread: Any = None  # across-seed dispersion, for the ensemble only


def fit_spec(spec: str, params: dict[str, Any], names: Sequence[str],
             x_train: np.ndarray, y_train: np.ndarray) -> Fitted:
    """Fit one spec on one block's training rows."""
    if spec == "B0_RW":
        return Fitted(spec, lambda x: np.zeros(len(x)), {"gap_prediction": 0.0})

    if spec == "B1_DRIFT":
        drift = float(y_train.mean()) if len(y_train) else 0.0
        return Fitted(spec, lambda x, value=drift: np.full(len(x), value), {"drift": drift})

    if spec == "B2_OLS_F0":
        columns = [names.index(name) for name in F0]
        design = _with_intercept(x_train[:, columns])
        beta, *_ = np.linalg.lstsq(design, y_train, rcond=None)
        return Fitted(
            spec,
            lambda x, b=beta, c=columns: _with_intercept(x[:, c]) @ b,
            {"features": list(F0), "coefficients": beta.tolist(), "solver": "lstsq/pseudoinverse"},
        )

    if spec == "RIDGE":
        from sklearn.linear_model import Ridge
        from sklearn.preprocessing import StandardScaler

        scaler = StandardScaler().fit(x_train)
        settings = params["params"]
        model = Ridge(**{key: settings[key] for key in ("alpha", "fit_intercept", "solver")})
        model.fit(scaler.transform(x_train), y_train)
        return Fitted(
            spec,
            lambda x, s=scaler, m=model: m.predict(s.transform(x)),
            {"params": dict(settings), "scaler_mean": scaler.mean_.tolist(),
             "scaler_scale": scaler.scale_.tolist(), "coefficients": model.coef_.tolist(),
             "intercept": float(model.intercept_)},
        )

    if spec == "ET_ENS5":
        from sklearn.ensemble import ExtraTreesRegressor

        keys = ("n_estimators", "max_features", "min_samples_leaf", "bootstrap", "n_jobs")
        seeds = list(params["seeds"])
        forests = []
        for seed in seeds:
            forest = ExtraTreesRegressor(random_state=seed,
                                         **{key: params["params"][key] for key in keys})
            forest.fit(x_train, y_train)
            forests.append(forest)

        def predict(x, models=forests):
            stack = np.vstack([model.predict(x) for model in models])
            return stack.mean(axis=0)

        def spread(x, models=forests):
            stack = np.vstack([model.predict(x) for model in models])
            return stack.std(axis=0, ddof=1)

        return Fitted(spec, predict,
                      {"params": dict(params["params"]), "seeds": seeds,
                       "combination": "mean of the five seed predictions"},
                      spread=spread)

    raise ValueError(f"unregistered spec: {spec}")


def _with_intercept(x: np.ndarray) -> np.ndarray:
    return np.column_stack([np.ones(len(x)), x])
