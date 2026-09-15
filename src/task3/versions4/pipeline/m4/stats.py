"""Uncertainty for M4 (m3_hypotheses.json ``statistics``).

M2's ``paired_block_bootstrap`` resamples non-overlapping blocks and reports no
p-value; M3 asks for overlapping blocks and a one-sided p. M2 is frozen, so the
overlapping version lives here rather than as an edit over there.
"""

from __future__ import annotations

from typing import Any, Sequence

import numpy as np


def loss_differential(candidate: Sequence[float], comparator: Sequence[float]) -> np.ndarray:
    """Per-day squared 2-decimal price error, candidate minus comparator."""
    a = np.asarray(candidate, dtype=float)
    b = np.asarray(comparator, dtype=float)
    return a ** 2 - b ** 2


def moving_block_bootstrap(difference: Sequence[float], block_length: int,
                           replicates: int, seed: int) -> dict[str, Any]:
    """Overlapping blocks, no circular wrap, one-sided against E[d] < 0."""
    d = np.asarray(difference, dtype=float)
    n = d.size
    if n == 0:
        return {"n": 0, "mean_difference": None, "p_value": None,
                "ci_low": None, "ci_high": None, "replicates": 0}
    length = min(block_length, n)
    starts = np.arange(0, n - length + 1)               # overlapping, no wrap
    draws_per_replicate = int(np.ceil(n / length))
    rng = np.random.default_rng(seed)
    picked = rng.integers(0, starts.size, size=(replicates, draws_per_replicate))
    windows = np.asarray([d[start:start + length] for start in starts])
    means = windows[picked].reshape(replicates, -1)[:, :n].mean(axis=1)
    return {
        "n": int(n),
        "mean_difference": float(d.mean()),
        "p_value": float((1 + int((means >= 0).sum())) / (replicates + 1)),
        "ci_low": float(np.percentile(means, 2.5)),
        "ci_high": float(np.percentile(means, 97.5)),
        "replicates": int(replicates),
        "block_length": int(length),
        "seed": int(seed),
        "alternative": "one-sided, candidate better, E[d] < 0",
    }


def benjamini_hochberg(p_values: dict[str, float], q: float) -> dict[str, Any]:
    """Step-up procedure over the specs actually run for one symbol."""
    if not p_values:
        return {"q": q, "m": 0, "threshold": None, "rejected": []}
    ordered = sorted(p_values.items(), key=lambda item: (item[1], item[0]))
    m = len(ordered)
    cut = 0
    for rank, (_, value) in enumerate(ordered, start=1):
        if value <= rank / m * q:
            cut = rank
    return {
        "q": q,
        "m": m,
        "threshold": ordered[cut - 1][1] if cut else None,
        "rejected": sorted(name for name, _ in ordered[:cut]),
        "ranked": [{"spec": name, "p_value": value, "critical": rank / m * q}
                   for rank, (name, value) in enumerate(ordered, start=1)],
    }
