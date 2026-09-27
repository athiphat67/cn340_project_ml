from __future__ import annotations

import numpy as np
from sklearn.preprocessing import QuantileTransformer, StandardScaler

from next_day_arch.logreg_model import NextSessionLogisticRegressionAdapter


def test_logreg_adapter_uses_configured_scaler_and_weighted_fit():
    adapter = NextSessionLogisticRegressionAdapter()
    X = np.array([[-2.0], [-1.0], [1.0], [2.0]])
    y = np.array([0, 0, 1, 1])
    weights = np.array([0.5, 1.0, 1.0, 0.5])

    standard = adapter.fit_full(
        X,
        y,
        weights,
        {"C": 1.0, "class_weight": "balanced", "scaler": "standard"},
        seed=42,
    )
    quantile = adapter.fit_full(
        X,
        y,
        weights,
        {"C": 1.0, "class_weight": "balanced", "scaler": "quantile"},
        seed=42,
    )

    assert isinstance(standard.named_steps["scale"], StandardScaler)
    assert isinstance(quantile.named_steps["scale"], QuantileTransformer)
    assert adapter.predict_proba(standard, X).shape == (4,)


def test_logreg_adapter_rejects_unknown_scaler():
    adapter = NextSessionLogisticRegressionAdapter()

    try:
        adapter._pipeline({"scaler": "unknown"}, seed=42)
    except ValueError as error:
        assert "unknown Logistic Regression scaler" in str(error)
    else:
        raise AssertionError("unknown scaler must be rejected")
