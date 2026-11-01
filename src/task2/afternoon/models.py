"""Fixed-budget candidates; learned preprocessing is fitted on training only."""

from __future__ import annotations

import warnings
import os

import numpy as np
from sklearn.dummy import DummyClassifier
from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.neural_network import MLPClassifier
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.impute import SimpleImputer

from .contract import ContractError


def feature_subset(columns: list[str], group: str) -> list[str]:
    if group == "all":
        return list(columns)
    if group == "base":
        return [c for c in columns if not c.startswith("amseq_")]
    if group == "daily":
        return [c for c in columns if c.startswith("daily_")]
    if group == "morning":
        return [c for c in columns if c.startswith("morning_")]
    raise ContractError(f"Unknown feature group: {group}")


def make_model(candidate: dict, seed: int, threads: int):
    family = candidate["family"]
    params = {k: v for k, v in candidate.items() if k not in {"id", "family", "features"}}
    if family == "majority":
        return DummyClassifier(strategy="prior")
    if family == "logistic":
        return make_pipeline(StandardScaler(), LogisticRegression(max_iter=2000, random_state=seed, **params))
    if family == "forest":
        return RandomForestClassifier(n_jobs=threads, random_state=seed, **params)
    if family == "hist_gradient":
        return HistGradientBoostingClassifier(early_stopping=False, random_state=seed, **params)
    if family == "catboost":
        from catboost import CatBoostClassifier
        return CatBoostClassifier(loss_function="Logloss", verbose=False, allow_writing_files=False,
                                  thread_count=threads, random_seed=seed, **params)
    if family == "mlp":
        # sklearn's early_stopping=True makes a random validation split; use
        # fixed-iteration L-BFGS and the explicit chronological inner folds.
        params["hidden_layer_sizes"] = tuple(params["hidden_layer_sizes"])
        return make_pipeline(StandardScaler(), MLPClassifier(solver="lbfgs", early_stopping=False,
                                                            random_state=seed, **params))
    if family == "torch_tcn":
        from .sequence import SmallTCNClassifier
        return SmallTCNClassifier(random_state=seed, threads=threads, **params)
    if family == "tabpfn":
        os.environ["TABPFN_DISABLE_TELEMETRY"] = "1"
        os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
        os.environ["DO_NOT_TRACK"] = "1"
        os.environ["TABPFN_ALLOW_CPU_LARGE_DATASET"] = "1"
        from tabpfn import TabPFNClassifier
        return TabPFNClassifier(random_state=seed, n_jobs=threads, **params)
    raise ContractError(f"Unknown model family: {family}")


def up_probability(model, values) -> np.ndarray:
    probabilities = np.asarray(model.predict_proba(values), dtype=float)
    classes = list(model.classes_)
    if 1 not in classes:
        return np.zeros(len(values))
    return probabilities[:, classes.index(1)]


def fit_component(candidate: dict, X, y, columns: list[str], settings: dict) -> dict:
    selected = feature_subset(columns, candidate["features"])
    if not selected:
        raise ContractError("Empty model feature subset")
    # Repeating deterministic logistic/majority fits provides no seed evidence.
    seeds = settings["seeds"][:1] if candidate["family"] in {"majority", "logistic", "tabpfn"} else settings["seeds"]
    models, caught = [], []
    for seed in seeds:
        model = make_model(candidate, seed, settings["threads"])
        if len(np.unique(y)) < 2:
            model = DummyClassifier(strategy="prior")
        if settings.get("context", {}).get("impute_train_only", False):
            model = make_pipeline(SimpleImputer(strategy="median", add_indicator=True, keep_empty_features=True), model)
        with warnings.catch_warnings(record=True) as notices:
            warnings.simplefilter("always")
            model.fit(X[selected].to_numpy(dtype=float), np.asarray(y, dtype=int))
        caught.extend(str(n.message) for n in notices)
        models.append(model)
    return {"candidate": candidate, "columns": selected, "seeds": seeds, "models": models, "fit_warnings": caught}


def component_probability(component: dict, X) -> np.ndarray:
    values = X[component["columns"]].to_numpy(dtype=float)
    return np.mean([up_probability(model, values) for model in component["models"]], axis=0)
