"""MLP adapter for the shared expanding comparison workflow."""

from __future__ import annotations

from pathlib import Path

import joblib
import numpy as np
from sklearn.linear_model import LogisticRegression

from .models import torch_training as tt
from .models.torch_mlp import (
    build_mlp_from_bundle,
    train_mlp,
    train_mlp_fixed_epochs,
)


class MLPAdapter:
    name = "mlp"
    ensemble_size = 3

    def __init__(self, training: dict, model: dict, device: str | None = None) -> None:
        self.training = dict(training)
        self.model = dict(model)
        self.device = device

    def _cfg(self, params: dict) -> dict:
        training = {**self.training, **{k: v for k, v in params.items() if k in self.training}}
        model = {**self.model, **{k: v for k, v in params.items() if k in self.model}}
        return {"training": training, **model}

    def rank(self, X, y, sample_weight, feature_names, seed):
        scaled = tt.QuantileScaler().fit_transform(X)
        proxy = LogisticRegression(max_iter=1000, solver="lbfgs", random_state=seed)
        proxy.fit(scaled, y, sample_weight=sample_weight)
        order = np.argsort(np.abs(proxy.coef_).ravel(), kind="stable")
        return [feature_names[index] for index in order]

    def fit_decision(self, X_train, y_train, w_train, X_valid, y_valid, params, seed):
        model, bundle = train_mlp(
            X_train, y_train, w_train, X_valid, y_valid, None,
            self._cfg(params), seed, device=self.device,
        )
        scaler = tt.QuantileScaler.from_state(bundle["scaler"])
        probability = tt.predict_proba_up(
            model, scaler.transform(X_valid), tt.resolve_device(self.device)
        )
        return {"state": bundle, "valid_proba": probability, "epochs": bundle["best_epoch"]}

    def fit_full(self, X, y, sample_weight, params, seed, epochs=None):
        if epochs is None:
            raise ValueError("MLP full refit requires an inner-selected epoch count")
        _, bundle = train_mlp_fixed_epochs(
            X, y, sample_weight, self._cfg(params), seed, int(epochs), device=self.device,
        )
        return bundle

    def predict_proba(self, state, X):
        model = build_mlp_from_bundle(state, self.device)
        scaler = tt.QuantileScaler.from_state(state["scaler"])
        return tt.predict_proba_up(model, scaler.transform(X), tt.resolve_device(self.device))

    def suggest(self, trial, base_params):
        return {
            **base_params,
            "lr": trial.suggest_float("lr", 1e-4, 5e-3, log=True),
            "weight_decay": trial.suggest_float("weight_decay", 1e-6, 1e-2, log=True),
            "dropout": trial.suggest_float("dropout", 0.1, 0.5),
            "hidden_units": trial.suggest_categorical("hidden_units", [32, 64, 128]),
            "batch_size": trial.suggest_categorical("batch_size", [32, 64, 128]),
        }

    def save(self, states, metadata, path):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        joblib.dump({"model": self.name, "states": states, "metadata": metadata}, path)
        return path

    def load(self, path):
        return joblib.load(path)
