"""T06 HPO tests: Optuna study writes best_hparams JSON and retrains final ensemble."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from v3_arch import optimize
from v3_arch.models import torch_training as tt
from v3_arch.run_experiment import run_experiment


@pytest.fixture(scope="module")
def hpo_config(tmp_path_factory):
    from test_run_experiment import _write_test_config

    return _write_test_config(tmp_path_factory.mktemp("v3_hpo"), "KBANK")


def test_run_optimize_writes_best_hparams_and_final_bundle(hpo_config):
    assert optimize.run_optimize(str(hpo_config), "KBANK", "mlp", seed=42, device=None, ensemble_size=1) == 0
    reports = Path(hpo_config).parent / "reports"
    best_path = reports / "best_hparams_KBANK_mlp.json"
    assert best_path.exists()
    best = json.loads(best_path.read_text(encoding="utf-8"))
    assert {"lr", "weight_decay", "dropout", "units", "sample_weight_lambda"} <= set(best)


def test_pruning_hook_reports_to_trial():
    class _Trial:
        def __init__(self):
            self.reported = []
            self._prune = False

        def report(self, value, step):
            self.reported.append((step, value))

        def should_prune(self):
            return self._prune

        def raise_prune(self):
            self._prune = True

    trial = _Trial()
    hook = optimize._pruning_hook(trial)
    hook(0, 0.6)
    hook(1, 0.5)
    assert trial.reported == [(0, -0.6), (1, -0.5)]
    trial.raise_prune()
    import optuna

    with pytest.raises(optuna.exceptions.TrialPruned):
        hook(2, 0.4)


def test_persisted_scaler_roundtrip_matches_transform():
    rng = np.random.RandomState(42)
    X = rng.normal(size=(120, 4))
    scaler = tt.QuantileScaler().fit(X)
    state = scaler.state()
    rebuilt = tt.QuantileScaler.from_state(state)
    assert np.allclose(scaler.transform(X), rebuilt.transform(X), atol=1e-12)