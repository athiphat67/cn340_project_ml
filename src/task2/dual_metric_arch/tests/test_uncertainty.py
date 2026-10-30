"""Deterministic paired diagnostics for an independently known perfect model."""
import numpy as np

from dual_metric_arch.config import default_config
from dual_metric_arch.uncertainty import paired_intervals


def test_paired_equal_window_diagnostics_are_reproducible():
    cfg = default_config()
    cfg["bootstrap"].update(iterations=100, block_lengths=[5, 10])
    folds = []
    for length in [20, 40]:
        y = np.tile([0, 1], length // 2).tolist()
        folds.append({"truth": y, "scores": y, "threshold": .5,
                      "baselines": {"majority": {"decisions": [0] * length}}})
    a = paired_intervals(folds, cfg)
    assert a == paired_intervals(folds, cfg)
    assert a["blocks"]["5"]["mean_balanced_accuracy"] == [1, 1]
    assert min(a["blocks"]["5"]["accuracy_margin"]) > 0
    assert a["paired_baselines"] == ["majority"]
