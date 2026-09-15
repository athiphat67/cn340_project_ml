"""Frozen Task 3 v5 baselines, anchors and target transforms."""

from __future__ import annotations

import numpy as np
from sklearn.ensemble import ExtraTreesRegressor
from sklearn.linear_model import Ridge
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler


TARGETS = (
    "T0_RAW_CLOSE",
    "T1_GAP",
    "T2_SIMPLE_RETURN",
    "T3_LOG_RETURN",
)


def transform_target(name: str, official_close: np.ndarray, cutoff_price: np.ndarray) -> np.ndarray:
    official = np.asarray(official_close, dtype=np.float64)
    cutoff = np.asarray(cutoff_price, dtype=np.float64)
    if name == "T0_RAW_CLOSE":
        return official
    if name == "T1_GAP":
        return official - cutoff
    if name == "T2_SIMPLE_RETURN":
        return official / cutoff - 1.0
    if name == "T3_LOG_RETURN":
        return np.log(official / cutoff)
    raise ValueError(f"Unknown target representation: {name}")


def inverse_target(name: str, prediction: np.ndarray, cutoff_price: np.ndarray) -> np.ndarray:
    values = np.asarray(prediction, dtype=np.float64)
    cutoff = np.asarray(cutoff_price, dtype=np.float64)
    if name == "T0_RAW_CLOSE":
        return values
    if name == "T1_GAP":
        return cutoff + values
    if name == "T2_SIMPLE_RETURN":
        return cutoff * (1.0 + values)
    if name == "T3_LOG_RETURN":
        return cutoff * np.exp(values)
    raise ValueError(f"Unknown target representation: {name}")


def no_change_prediction(cutoff_prices: np.ndarray) -> np.ndarray:
    return np.asarray(cutoff_prices, dtype=np.float64).copy()


def predict_training_mean(
    target_name: str, training_target: np.ndarray, *, cutoff_prices: np.ndarray
) -> np.ndarray:
    mean = float(np.mean(np.asarray(training_target, dtype=np.float64)))
    values = np.full(len(cutoff_prices), mean, dtype=np.float64)
    return inverse_target(target_name, values, np.asarray(cutoff_prices, dtype=np.float64))


class OrdinaryLeastSquares:
    """OLS with an intercept solved by the Moore-Penrose pseudoinverse."""

    def fit(self, features: np.ndarray, target: np.ndarray) -> OrdinaryLeastSquares:
        x = np.asarray(features, dtype=np.float64)
        y = np.asarray(target, dtype=np.float64)
        design = np.column_stack([np.ones(x.shape[0]), x])
        coefficients = np.linalg.pinv(design) @ y
        self.intercept_ = float(coefficients[0])
        self.coef_ = coefficients[1:]
        return self

    def predict(self, features: np.ndarray) -> np.ndarray:
        if not hasattr(self, "coef_"):
            raise RuntimeError("OrdinaryLeastSquares must be fit before predict")
        x = np.asarray(features, dtype=np.float64)
        return self.intercept_ + x @ self.coef_


def make_ridge_anchor() -> Pipeline:
    return Pipeline(
        [
            ("scale", StandardScaler()),
            ("model", Ridge(alpha=1.0, fit_intercept=True, solver="auto")),
        ]
    )


def make_extratrees_anchor(*, seed: int) -> ExtraTreesRegressor:
    return ExtraTreesRegressor(
        n_estimators=300,
        min_samples_leaf=5,
        max_features=1.0,
        bootstrap=False,
        random_state=seed,
        n_jobs=1,
    )
