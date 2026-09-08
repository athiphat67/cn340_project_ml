from __future__ import annotations

import numpy as np

from histgb_arch.model import HistGradientBoostingAdapter


def test_histgb_round_trip(tmp_path):
    rng = np.random.default_rng(5)
    X = rng.normal(size=(100, 4))
    y = (X[:, 0] + X[:, 1] ** 2 > 0.5).astype(int)
    adapter = HistGradientBoostingAdapter()
    state = adapter.fit_full(X, y, np.ones(len(y)), {"max_iter": 20}, 42)
    expected = adapter.predict_proba(state, X)
    path = adapter.save([state], {"features": ["a", "b", "c", "d"]}, tmp_path / "model.joblib")
    restored = adapter.load(path)
    np.testing.assert_allclose(adapter.predict_proba(restored["states"][0], X), expected)
