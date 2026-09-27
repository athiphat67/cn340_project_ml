"""Next-session weighted Logistic Regression adapter.

This adapter is local to the next-session workflow so its train-score
calibration and scaler choices cannot change the consumed v3 experiment.
"""

from __future__ import annotations

from pathlib import Path

import joblib
import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import QuantileTransformer, StandardScaler


class NextSessionLogisticRegressionAdapter:
    name = "logreg"
    ensemble_size = 1
    training_score_quantile = True

    @staticmethod
    def _scaler(params: dict):
        name = str(params.get("scaler", "standard"))
        if name == "standard":
            return StandardScaler()
        if name == "quantile":
            return QuantileTransformer(
                n_quantiles=250,
                output_distribution="normal",
                random_state=0,
            )
        raise ValueError(f"unknown Logistic Regression scaler: {name}")

    @classmethod
    def _pipeline(cls, params: dict, seed: int) -> Pipeline:
        return Pipeline(
            [
                ("scale", cls._scaler(params)),
                (
                    "model",
                    LogisticRegression(
                        C=float(params.get("C", 1.0)),
                        class_weight=params.get("class_weight", "balanced"),
                        solver="lbfgs",
                        max_iter=int(params.get("max_iter", 3000)),
                        random_state=seed,
                    ),
                ),
            ]
        )

    def rank(self, X, y, sample_weight, feature_names, seed):
        model = self._pipeline(
            {"C": 1.0, "class_weight": "balanced", "scaler": "standard"},
            seed,
        )
        model.fit(X, y, model__sample_weight=sample_weight)
        importance = np.abs(model.named_steps["model"].coef_).ravel()
        return [feature_names[index] for index in np.argsort(importance, kind="stable")]

    def fit_decision(self, X_train, y_train, w_train, X_valid, y_valid, params, seed):
        model = self._pipeline(params, seed)
        model.fit(X_train, y_train, model__sample_weight=w_train)
        return {
            "state": model,
            "valid_proba": model.predict_proba(X_valid)[:, 1],
            "epochs": None,
        }

    def fit_full(self, X, y, sample_weight, params, seed, epochs=None):
        model = self._pipeline(params, seed)
        model.fit(X, y, model__sample_weight=sample_weight)
        return model

    def predict_proba(self, state, X):
        return state.predict_proba(X)[:, 1]

    def suggest(self, trial, base_params):
        return {
            **base_params,
            "C": trial.suggest_float("C", 1e-3, 1e2, log=True),
            "scaler": trial.suggest_categorical("scaler", ["standard", "quantile"]),
            "class_weight": "balanced",
        }

    def save(self, states, metadata, path):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        joblib.dump({"model": self.name, "states": states, "metadata": metadata}, path)
        return path

    def load(self, path):
        return joblib.load(path)
