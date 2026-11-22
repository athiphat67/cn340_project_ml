"""Model factories limited to candidates documented for Task 1."""

from __future__ import annotations

from typing import Any

from sklearn.base import BaseEstimator
from sklearn.dummy import DummyClassifier
from sklearn.ensemble import GradientBoostingClassifier, RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.neural_network import MLPClassifier
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler


SUPPORTED_MODELS = frozenset(
    {"majority", "logistic_regression", "random_forest", "gradient_boosting", "mlp"}
)


def _normalize_mlp_parameters(parameters: dict[str, Any]) -> dict[str, Any]:
    normalized = dict(parameters)
    hidden = normalized.get("hidden_layer_sizes")
    if isinstance(hidden, list):
        normalized["hidden_layer_sizes"] = tuple(int(value) for value in hidden)
    return normalized


def build_estimator(
    name: str, *, random_seed: int, parameters: dict[str, Any] | None = None
) -> Pipeline:
    """Build one deterministic sklearn pipeline."""

    if name not in SUPPORTED_MODELS:
        raise ValueError(f"Unsupported Task 1 model: {name}")
    model_parameters = dict(parameters or {})

    if name == "majority":
        model: BaseEstimator = DummyClassifier(strategy="most_frequent")
        steps = [("model", model)]
    elif name == "logistic_regression":
        model_parameters.setdefault("random_state", random_seed)
        model = LogisticRegression(**model_parameters)
        steps = [("scale", StandardScaler()), ("model", model)]
    elif name == "random_forest":
        model_parameters.setdefault("random_state", random_seed)
        model = RandomForestClassifier(**model_parameters)
        steps = [("model", model)]
    elif name == "gradient_boosting":
        model_parameters.setdefault("random_state", random_seed)
        model = GradientBoostingClassifier(**model_parameters)
        steps = [("model", model)]
    else:
        model_parameters = _normalize_mlp_parameters(model_parameters)
        model_parameters.setdefault("random_state", random_seed)
        # sklearn MLP early stopping uses a random internal validation split.
        model_parameters.setdefault("early_stopping", False)
        model = MLPClassifier(**model_parameters)
        steps = [("scale", StandardScaler()), ("model", model)]

    return Pipeline(steps)


def prefixed_parameter_grid(parameters: dict[str, list[Any]]) -> dict[str, list[Any]]:
    """Translate human-readable model parameters to sklearn Pipeline names."""

    return {f"model__{name}": values for name, values in parameters.items()}


def unprefix_parameters(parameters: dict[str, Any]) -> dict[str, Any]:
    """Remove sklearn Pipeline prefixes for experiment reports."""

    return {
        name.removeprefix("model__"): value for name, value in parameters.items()
    }
