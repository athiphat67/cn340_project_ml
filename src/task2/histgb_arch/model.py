"""HistGradientBoosting adapter for the shared comparison workflow."""

from __future__ import annotations

from pathlib import Path

import joblib
import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.inspection import permutation_importance


class HistGradientBoostingAdapter:
    name = "histgb"
    ensemble_size = 3

    @staticmethod
    def _model(params: dict, seed: int) -> HistGradientBoostingClassifier:
        return HistGradientBoostingClassifier(
            learning_rate=float(params.get("learning_rate", 0.1)),
            max_iter=int(params.get("max_iter", 200)),
            max_leaf_nodes=int(params.get("max_leaf_nodes", 31)),
            max_depth=params.get("max_depth"),
            min_samples_leaf=int(params.get("min_samples_leaf", 20)),
            l2_regularization=float(params.get("l2_regularization", 0.0)),
            max_features=float(params.get("max_features", 0.9)),
            early_stopping=False,
            random_state=seed,
        )

    def rank(self, X, y, sample_weight, feature_names, seed):
        model = self._model({"max_iter": 100}, seed)
        model.fit(X, y, sample_weight=sample_weight)
        result = permutation_importance(
            model, X, y, scoring="balanced_accuracy", n_repeats=3,
            random_state=seed, sample_weight=sample_weight,
        )
        return [feature_names[index] for index in np.argsort(result.importances_mean, kind="stable")]

    def fit_decision(self, X_train, y_train, w_train, X_valid, y_valid, params, seed):
        model = self._model(params, seed)
        model.fit(X_train, y_train, sample_weight=w_train)
        return {"state": model, "valid_proba": model.predict_proba(X_valid)[:, 1], "epochs": None}

    def fit_full(self, X, y, sample_weight, params, seed, epochs=None):
        model = self._model(params, seed)
        model.fit(X, y, sample_weight=sample_weight)
        return model

    def predict_proba(self, state, X):
        return state.predict_proba(X)[:, 1]

    def suggest(self, trial, base_params):
        return {
            **base_params,
            "learning_rate": trial.suggest_float("learning_rate", 0.02, 0.2, log=True),
            "max_iter": trial.suggest_int("max_iter", 100, 400),
            "max_leaf_nodes": trial.suggest_int("max_leaf_nodes", 7, 63),
            "max_depth": trial.suggest_categorical("max_depth", [None, 3, 5, 7]),
            "min_samples_leaf": trial.suggest_int("min_samples_leaf", 10, 50),
            "l2_regularization": trial.suggest_float("l2_regularization", 1e-6, 10.0, log=True),
        }

    def save(self, states, metadata, path):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        joblib.dump({"model": self.name, "states": states, "metadata": metadata}, path)
        return path

    def load(self, path):
        return joblib.load(path)
