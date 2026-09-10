"""Small-sample model factory for Task 1 V2."""

from __future__ import annotations

from typing import Any
from warnings import catch_warnings, simplefilter

import numpy as np
import pandas as pd
from sklearn.base import BaseEstimator, TransformerMixin
from sklearn.ensemble import (
    GradientBoostingClassifier,
    HistGradientBoostingClassifier,
    RandomForestClassifier,
)
from sklearn.linear_model import LogisticRegression
from sklearn.feature_selection import f_classif, mutual_info_classif
from sklearn.neural_network import MLPClassifier
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import RobustScaler, StandardScaler


class FoldSafeFeatureSelector(BaseEstimator, TransformerMixin):
    """Select a fixed number of columns using only the rows passed to ``fit``.

    The selector deliberately lives inside the sklearn pipeline.  During nested
    validation sklearn therefore fits it on the current chronological training
    fold and only transforms the later validation/test fold.
    """

    def __init__(
        self,
        *,
        method: str = "none",
        k: int | None = None,
        random_seed: int = 0,
        l1_c: float = 0.05,
    ) -> None:
        self.method = method
        self.k = k
        self.random_seed = random_seed
        self.l1_c = l1_c

    def fit(
        self, features: pd.DataFrame | np.ndarray, target: pd.Series | np.ndarray
    ) -> "FoldSafeFeatureSelector":
        matrix = np.asarray(features, dtype=float)
        if matrix.ndim != 2 or matrix.shape[1] == 0:
            raise ValueError("Feature selector requires a non-empty 2D matrix")
        if not np.isfinite(matrix).all():
            raise ValueError("Feature selector received non-finite values")
        labels = np.asarray(target, dtype=int)
        if len(labels) != len(matrix):
            raise ValueError("Feature selector rows and targets do not match")

        feature_count = matrix.shape[1]
        if self.method == "none":
            scores = np.zeros(feature_count, dtype=float)
            selected_count = feature_count
        else:
            if self.k is None or int(self.k) <= 0:
                raise ValueError("A positive selector k is required")
            variable = np.ptp(matrix, axis=0) > 0.0
            variable_count = int(variable.sum())
            if variable_count == 0:
                raise ValueError("Feature selector received only constant columns")
            selected_count = min(int(self.k), variable_count)
            scores = np.full(feature_count, -np.inf, dtype=float)
            if self.method == "f_classif":
                with catch_warnings():
                    simplefilter("ignore", category=RuntimeWarning)
                    simplefilter("ignore", category=UserWarning)
                    variable_scores, _ = f_classif(matrix[:, variable], labels)
                scores[variable] = variable_scores
            elif self.method == "mutual_info":
                scores[variable] = mutual_info_classif(
                    matrix[:, variable],
                    labels,
                    discrete_features=False,
                    random_state=int(self.random_seed),
                )
            elif self.method == "l1":
                scaled = StandardScaler().fit_transform(matrix[:, variable])
                ranker = LogisticRegression(
                    solver="liblinear",
                    # sklearn >=1.8 expresses L1 through l1_ratio; this also
                    # avoids the deprecated penalty/l1_ratio conflict.
                    l1_ratio=1.0,
                    C=float(self.l1_c),
                    max_iter=3000,
                    random_state=int(self.random_seed),
                ).fit(scaled, labels)
                scores[variable] = np.abs(
                    np.asarray(ranker.coef_, dtype=float)
                ).max(axis=0)
            else:
                raise ValueError(f"Unsupported feature selector: {self.method}")

        finite_scores = np.nan_to_num(
            np.asarray(scores, dtype=float), nan=-np.inf, neginf=-np.inf
        )
        # mergesort makes equal-score ties deterministic by original column order.
        order = np.argsort(-finite_scores, kind="mergesort")[:selected_count]
        support = np.zeros(feature_count, dtype=bool)
        support[order] = True
        self.n_features_in_ = feature_count
        self.scores_ = finite_scores
        self.support_ = support
        return self

    def transform(
        self, features: pd.DataFrame | np.ndarray
    ) -> pd.DataFrame | np.ndarray:
        if not hasattr(self, "support_"):
            raise ValueError("Feature selector must be fitted before transform")
        if isinstance(features, pd.DataFrame):
            return features.iloc[:, self.support_]
        matrix = np.asarray(features)
        return matrix[:, self.support_]

    def get_support(self, indices: bool = False) -> np.ndarray:
        if not hasattr(self, "support_"):
            raise ValueError("Feature selector must be fitted before get_support")
        return np.flatnonzero(self.support_) if indices else self.support_.copy()


def _normalize_parameters(name: str, parameters: dict[str, Any]) -> dict[str, Any]:
    normalized = dict(parameters)
    if name == "mlp" and isinstance(normalized.get("hidden_layer_sizes"), list):
        normalized["hidden_layer_sizes"] = tuple(normalized["hidden_layer_sizes"])
    return normalized


def build_estimator(
    name: str, parameters: dict[str, Any], *, random_seed: int
) -> Pipeline:
    """Build a deterministic sklearn pipeline without random-time preprocessing."""

    values = _normalize_parameters(name, parameters)
    values.pop("blend_weight", None)
    selector_method = str(values.pop("selector_method", "none"))
    selector_k_raw = values.pop("selector_k", None)
    selector_l1_c = float(values.pop("selector_l1_c", 0.05))
    selector = FoldSafeFeatureSelector(
        method=selector_method,
        k=None if selector_k_raw is None else int(selector_k_raw),
        random_seed=random_seed,
        l1_c=selector_l1_c,
    )
    if name == "logistic_regression":
        model: BaseEstimator = LogisticRegression(
            solver="lbfgs", max_iter=3000, random_state=random_seed, **values
        )
        scaler: BaseEstimator | str = RobustScaler()
    elif name == "gradient_boosting":
        model = GradientBoostingClassifier(random_state=random_seed, **values)
        scaler = "passthrough"
    elif name == "random_forest":
        model = RandomForestClassifier(
            random_state=random_seed, n_jobs=1, **values
        )
        scaler = "passthrough"
    elif name == "hist_gradient_boosting":
        model = HistGradientBoostingClassifier(random_state=random_seed, **values)
        scaler = "passthrough"
    elif name == "mlp":
        # sklearn's early_stopping creates a random internal validation split.
        # It is disabled so all validation remains explicitly chronological.
        model = MLPClassifier(
            random_state=random_seed,
            early_stopping=False,
            shuffle=False,
            tol=1e-5,
            **values,
        )
        scaler = StandardScaler()
    else:
        raise ValueError(f"Unsupported Task 1 V2 model: {name}")
    return Pipeline([("select", selector), ("scale", scaler), ("model", model)])


def selected_feature_names(
    estimator: Pipeline, columns: tuple[str, ...]
) -> tuple[str, ...]:
    """Return the fitted selector's columns in original input order."""

    selector = estimator.named_steps["select"]
    support = np.asarray(selector.get_support(), dtype=bool)
    if len(support) != len(columns):
        raise ValueError("Selector support does not match the input feature contract")
    return tuple(column for column, keep in zip(columns, support, strict=True) if keep)


def probability_odd(estimator: Pipeline, features: pd.DataFrame) -> np.ndarray:
    classes = np.asarray(estimator.classes_, dtype=int)
    matches = np.flatnonzero(classes == 1)
    if len(matches) != 1:
        raise ValueError(f"Unexpected fitted classes: {classes.tolist()}")
    probabilities = np.asarray(estimator.predict_proba(features), dtype=float)
    return probabilities[:, int(matches[0])]


def blend_with_poisson_baseline(
    model_probability_odd: np.ndarray,
    features: pd.DataFrame,
    *,
    blend_weight: float,
) -> np.ndarray:
    """Blend an ML probability with the point-in-time Poisson parity baseline."""

    weight = float(blend_weight)
    if not 0.0 <= weight <= 1.0:
        raise ValueError("blend_weight must be inside [0, 1]")
    baseline = features["poisson_odd_probability"].to_numpy(dtype=float)
    model = np.asarray(model_probability_odd, dtype=float)
    if len(model) != len(baseline):
        raise ValueError("Model and baseline probabilities must have equal lengths")
    return (1.0 - weight) * baseline + weight * model
