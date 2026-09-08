from __future__ import annotations

import numpy as np

from logreg_arch.model import LogisticRegressionAdapter


def test_logreg_round_trip(tmp_path):
    rng = np.random.default_rng(3)
    X = rng.normal(size=(80, 4))
    y = (X[:, 0] > 0).astype(int)
    adapter = LogisticRegressionAdapter()
    state = adapter.fit_full(X, y, np.ones(len(y)), {"C": 1.0}, 42)
    expected = adapter.predict_proba(state, X)
    path = adapter.save([state], {"features": ["a", "b", "c", "d"]}, tmp_path / "model.joblib")
    restored = adapter.load(path)
    np.testing.assert_allclose(adapter.predict_proba(restored["states"][0], X), expected)
