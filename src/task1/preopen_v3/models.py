"""Fold-local imputation, redundancy removal, selection, scaling and estimators."""
from __future__ import annotations

import warnings

import numpy as np
from sklearn.base import BaseEstimator, TransformerMixin
from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
from sklearn.exceptions import ConvergenceWarning
from sklearn.feature_selection import f_classif
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.neural_network import MLPClassifier
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import RobustScaler, StandardScaler


class TrainFeatureSelector(TransformerMixin, BaseEstimator):
    """Fit constant/correlation filters and ANOVA ranking only on supplied training rows."""

    def __init__(self, correlation_threshold=0.98, maximum_features=24):
        self.correlation_threshold = correlation_threshold
        self.maximum_features = maximum_features

    def fit(self, X, y):
        X = np.asarray(X, dtype=float)
        nonconstant = np.flatnonzero(np.var(X, axis=0) > 1e-12)
        if not len(nonconstant):
            raise ValueError("All candidate features are constant on this training fold")
        correlation = np.abs(np.corrcoef(X[:, nonconstant], rowvar=False)) if len(nonconstant) > 1 else np.ones((1, 1))
        kept = []
        for i, column in enumerate(nonconstant):
            if not any(correlation[i, j] >= self.correlation_threshold for j, _ in kept):
                kept.append((i, column))
        columns = np.array([column for _, column in kept])
        if len(columns) > self.maximum_features:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", RuntimeWarning)
                scores, _ = f_classif(X[:, columns], y)
            scores = np.nan_to_num(scores, nan=-np.inf, posinf=np.finfo(float).max)
            selected = np.argsort(-scores, kind="stable")[:self.maximum_features]
            columns = np.sort(columns[selected])
        self.columns_ = columns
        self.n_features_in_ = X.shape[1]
        return self

    def transform(self, X):
        return np.asarray(X, dtype=float)[:, self.columns_]


def candidates(config: dict, catalog: list[dict]) -> list[dict]:
    has_minutes = any(row["family"] == "intraday" for row in catalog)
    values = [{"name": "majority", "profile": "position"},
              {"name": "previous_parity", "profile": "position"}]
    for profile in config["feature_profiles"]:
        if profile == "intraday" and not has_minutes:
            continue
        for model in config["models"]:
            for normalization in config.get("normalizations", [None]):
                value = {**model, "profile": profile}
                if normalization is not None:
                    value["normalization"] = normalization
                values.append(value)
    for value in values:
        value["id"] = f"{value['profile']}/{value['name']}"
        if "normalization" in value:
            value["id"] += f"/{value['normalization']}"
    return values


def fit_candidate(spec: dict, training, columns: list[str], config: dict):
    y = training.target.to_numpy(dtype=int)
    if spec["name"] in ("majority", "previous_parity"):
        return {"baseline": spec["name"], "probability_odd": float(y.mean())}, None
    if len(np.unique(y)) < 2:
        return None, "Training target has one class"
    params = {k: v for k, v in spec.items() if k not in ("name", "id", "profile", "normalization")}
    normalizers = {"none": "passthrough", "standard": StandardScaler(), "robust": RobustScaler()}
    normalization = spec.get("normalization", "standard")
    if normalization not in normalizers:
        raise ValueError(f"Unknown normalization {normalization}")
    if spec["name"] == "logistic":
        estimator = LogisticRegression(random_state=config["seed"], **params)
    elif spec["name"] == "forest":
        estimator = RandomForestClassifier(random_state=config["seed"], n_jobs=1, **params)
    elif spec["name"] == "hist_gradient":
        estimator = HistGradientBoostingClassifier(random_state=config["seed"], early_stopping=False, **params)
    elif spec["name"] == "mlp":
        params["hidden_layer_sizes"] = tuple(params["hidden_layer_sizes"])
        estimator = MLPClassifier(random_state=config["seed"], early_stopping=False, **params)
    else:
        raise ValueError(f"Unknown estimator {spec['name']}")
    pipeline = Pipeline([
        ("imputer", SimpleImputer(strategy="median", keep_empty_features=True)),
        ("selector", TrainFeatureSelector(**config["preprocessing"])),
        ("scaler", normalizers[normalization]), ("model", estimator),
    ])
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always", ConvergenceWarning)
        try:
            pipeline.fit(training[columns], y)
        except ValueError as error:
            if "All candidate features are constant" in str(error):
                return None, str(error)
            raise
    failures = [str(w.message) for w in caught if issubclass(w.category, ConvergenceWarning)]
    return (None, "; ".join(failures)) if failures else (pipeline, None)


def predict_probability(model, frame, columns):
    if isinstance(model, dict):
        if model["baseline"] == "previous_parity":
            return frame.previous_integer_parity.to_numpy(dtype=float)
        return np.full(len(frame), model["probability_odd"])
    classes = list(model.classes_)
    return model.predict_proba(frame[columns])[:, classes.index(1)]


def retained_columns(model, columns):
    if isinstance(model, dict):
        return ["previous_integer_parity"] if model["baseline"] == "previous_parity" else []
    return [columns[i] for i in model.named_steps["selector"].columns_]
