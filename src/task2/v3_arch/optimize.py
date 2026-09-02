"""Optuna HPO for the v3 pipeline.

``run_optimize`` runs a study that maximises validation balanced accuracy over
learning rate, weight decay, dropout, hidden units and the sample-weight decay,
pruning unpromising trials with ``MedianPruner`` via an epoch-level pruning hook.
On completion it writes the best hyperparameters to
``best_hparams_{symbol}_{model}.json``, retrains + bundles the final best model as
an ensemble, and reports the study.
"""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

import optuna
import yaml

from v3_arch.config import get_section, load_config
from v3_arch.run_experiment import run_experiment
from v3_arch.models import torch_training as tt

optuna.logging.set_verbosity(optuna.logging.WARNING)

_OBJECTIVE_SPACE = ["lr", "weight_decay", "dropout", "units", "sample_weight_lambda"]


def _build_trial_config(cfg: dict, model: str, trial: optuna.Trial) -> dict:
    trial_cfg = dict(cfg)
    training = dict(get_section(cfg, "training"))
    training["lr"] = trial.suggest_float("lr", 1e-5, 1e-2, log=True)
    training["weight_decay"] = trial.suggest_float("weight_decay", 1e-6, 1e-1, log=True)
    trial_cfg["training"] = training

    preproc = dict(cfg.get("preprocessing", {}))
    preproc["sample_weight_lambda"] = trial.suggest_float("sample_weight_lambda", 1e-4, 1e0, log=True)
    trial_cfg["preprocessing"] = preproc

    model_cfg = dict(get_section(get_section(cfg, "models"), model))
    model_cfg["dropout"] = trial.suggest_float("dropout", 0.1, 0.5)
    units = int(trial.suggest_categorical("units", [32, 64, 128]))
    if model == "mlp":
        model_cfg["hidden_units"] = units
    else:
        model_cfg["hidden_size"] = units
    trial_cfg["models"] = {model: model_cfg}

    # HPO runs single-seed trials; the final retrain uses the configured ensemble.
    trial_cfg["ensemble"] = dict(get_section(cfg, "ensemble"))
    trial_cfg["seed"] = cfg.get("seed", 42)
    return trial_cfg


def make_objective(cfg: dict, symbol: str, model: str, device: str | None):
    def objective(trial: optuna.Trial) -> float:
        trial_cfg = _build_trial_config(cfg, model, trial)
        config_path = _write_temp_config(trial_cfg)
        result = run_experiment(
            config_path, symbol, model, seed=trial_cfg["seed"], device=device, ensemble_size=1,
            report_step=_pruning_hook(trial),
        )
        return float(result["record"]["val_metrics"]["balanced_accuracy"])

    return objective


def _pruning_hook(trial: optuna.Trial):
    def report(epoch: int, val_loss: float) -> None:
        trial.report(-val_loss, epoch)
        if trial.should_prune():
            raise optuna.exceptions.TrialPruned()
    return report


def _write_temp_config(cfg: dict) -> str:
    fd, path = tempfile.mkstemp(suffix=".yaml", prefix="v3_hpo_")
    with open(path, "w", encoding="utf-8") as handle:
        yaml.safe_dump(cfg, handle)
    import os

    os.close(fd)
    return path


def run_optimize(config_path: str, symbol: str, model: str, seed: int | None = None, device: str | None = None, ensemble_size: int | None = None) -> int:
    """Run the Optuna study, write best hparams, and retrain the final ensemble."""
    cfg = load_config(config_path)
    opt_cfg = get_section(cfg, "optimize")
    n_trials = int(opt_cfg.get("n_dry_run_trials", 3)) if bool(opt_cfg.get("dry_run", False)) else int(opt_cfg.get("n_trials", 50))
    warmup = int(opt_cfg.get("n_warmup_steps", 10))

    sampler = optuna.samplers.TPESampler(seed=42, n_startup_trials=1)
    pruner = optuna.pruners.MedianPruner(n_warmup_steps=warmup)
    study = optuna.create_study(direction="maximize", sampler=sampler, pruner=pruner)
    objective = make_objective(cfg, symbol, model, device)
    study.optimize(objective, n_trials=n_trials, show_progress_bar=False)

    out_dir = Path(get_section(cfg, "paths")["reports_dir"])
    out_dir.mkdir(parents=True, exist_ok=True)
    json_path = out_dir / f"best_hparams_{symbol}_{model}.json"
    json_path.write_text(json.dumps(study.best_params, indent=2, sort_keys=True), encoding="utf-8")

    result = run_experiment(config_path, symbol, model, seed=seed, device=device, ensemble_size=ensemble_size or 1)
    print(f"[{symbol}/{model}] best hparams -> {json_path}")
    print(f"[{symbol}/{model}] val_balanced_accuracy={study.best_value:.4f}; final bundle={result['bundle_path']}")
    return 0