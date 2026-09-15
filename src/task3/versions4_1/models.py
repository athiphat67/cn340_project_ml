"""Small fixed classifier set for the v4.1 proof of concept."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Sequence

import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler


@dataclass
class DistributionModel:
    name: str
    codes: tuple[int, ...]
    predict_proba: Callable[[np.ndarray], np.ndarray]
    sidecar: dict[str, Any]


def _constant_probabilities(code: int, codes: Sequence[int]) -> Callable[[np.ndarray], np.ndarray]:
    position = tuple(codes).index(code)

    def predict(matrix: np.ndarray) -> np.ndarray:
        out = np.zeros((len(matrix), len(codes)), dtype=float)
        out[:, position] = 1.0
        return out

    return predict


def fit_multinomial(x: np.ndarray, labels: np.ndarray, codes: Sequence[int], *, c: float,
                    max_iter: int) -> DistributionModel:
    """Multinomial logistic probabilities expanded to the complete frozen support."""
    codes = tuple(int(value) for value in codes)
    scaler = StandardScaler().fit(x)
    unique = np.unique(labels)
    if unique.size == 1:
        predict = _constant_probabilities(int(unique[0]), codes)
        return DistributionModel("MULTINOMIAL_LOGIT", codes, predict,
                                 {"constant_class": int(unique[0]), "fit_rows": len(x)})

    model = LogisticRegression(C=c, max_iter=max_iter, solver="lbfgs", random_state=0)
    model.fit(scaler.transform(x), labels)
    positions = [codes.index(int(value)) for value in model.classes_]

    def predict(matrix: np.ndarray) -> np.ndarray:
        partial = model.predict_proba(scaler.transform(matrix))
        out = np.zeros((len(matrix), len(codes)), dtype=float)
        out[:, positions] = partial
        return out

    return DistributionModel(
        "MULTINOMIAL_LOGIT", codes, predict,
        {"C": c, "max_iter": max_iter, "solver": "lbfgs", "fit_rows": len(x),
         "observed_classes": [int(value) for value in model.classes_]},
    )


def fit_ordinal(x: np.ndarray, labels: np.ndarray, codes: Sequence[int], *, c: float,
                max_iter: int) -> DistributionModel:
    """Cumulative logistic heads with monotonic repair, decoded as a distribution."""
    codes = tuple(int(value) for value in codes)
    scaler = StandardScaler().fit(x)
    scaled = scaler.transform(x)
    heads: list[Callable[[np.ndarray], np.ndarray]] = []
    constant_heads = 0
    for threshold in codes[:-1]:
        binary = (labels > threshold).astype(int)
        unique = np.unique(binary)
        if unique.size == 1:
            value = float(unique[0])
            heads.append(lambda matrix, fixed=value: np.full(len(matrix), fixed))
            constant_heads += 1
            continue
        model = LogisticRegression(C=c, max_iter=max_iter, solver="lbfgs", random_state=0)
        model.fit(scaled, binary)
        positive = list(model.classes_).index(1)
        heads.append(lambda matrix, fitted=model, column=positive:
                     fitted.predict_proba(scaler.transform(matrix))[:, column])

    def predict(matrix: np.ndarray) -> np.ndarray:
        cumulative = np.column_stack([head(matrix) for head in heads])
        cumulative = np.minimum.accumulate(np.clip(cumulative, 0.0, 1.0), axis=1)
        padded = np.column_stack([np.ones(len(matrix)), cumulative, np.zeros(len(matrix))])
        probabilities = padded[:, :-1] - padded[:, 1:]
        total = probabilities.sum(axis=1, keepdims=True)
        return np.divide(probabilities, total, out=np.zeros_like(probabilities), where=total > 0)

    return DistributionModel(
        "ORDINAL_LOGIT", codes, predict,
        {"C": c, "max_iter": max_iter, "solver": "lbfgs", "fit_rows": len(x),
         "thresholds": list(codes[:-1]), "constant_heads": constant_heads},
    )


def assert_probabilities(probabilities: np.ndarray) -> None:
    if probabilities.ndim != 2 or not np.isfinite(probabilities).all():
        raise ValueError("classifier probabilities must be a finite matrix")
    if np.any(probabilities < -1e-12) or not np.allclose(probabilities.sum(axis=1), 1.0,
                                                        atol=1e-10):
        raise ValueError("classifier probabilities are outside the simplex")

