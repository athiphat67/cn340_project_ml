"""L2 Logistic Regression adapter for the shared comparison workflow."""

from __future__ import annotations

from pathlib import Path

import joblib
import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import QuantileTransformer


class LogisticRegressionAdapter:
    name = "logreg"
    ensemble_size = 1

    @staticmethod
    def _pipeline(params: dict, seed: int) -> Pipeline:
        return Pipeline(
            [
                ("scale", QuantileTransformer(output_distribution="normal", random_state=0)),
                (
                    "model",
                    LogisticRegression(
                        C=float(params.get("C", 1.0)),
                        class_weight=params.get("class_weight"),
                        solver="lbfgs",
                        max_iter=int(params.get("max_iter", 2000)),
                        random_state=seed,
                    ),
                ),
            ]
        )

    def rank(self, X, y, sample_weight, feature_names, seed):
        model = self._pipeline({"C": 1.0}, seed)
        model.fit(X, y, model__sample_weight=sample_weight)
        importance = np.abs(model.named_steps["model"].coef_).ravel()
        return [feature_names[index] for index in np.argsort(importance, kind="stable")]

    def fit_decision(self, X_train, y_train, w_train, X_valid, y_valid, params, seed):
        model = self._pipeline(params, seed)
        model.fit(X_train, y_train, model__sample_weight=w_train)
        return {"state": model, "valid_proba": model.predict_proba(X_valid)[:, 1], "epochs": None}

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
            "class_weight": trial.suggest_categorical("class_weight", [None, "balanced"]),
        }

    def save(self, states, metadata, path):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        joblib.dump({"model": self.name, "states": states, "metadata": metadata}, path)
        return path

    def load(self, path):
        return joblib.load(path)
