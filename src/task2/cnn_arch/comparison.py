"""Public audited comparison workflow; outer labels are only used for scoring."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import numpy as np
import optuna
import pandas as pd
import torch
from sklearn.metrics import roc_auc_score

from v3_arch.config import config_hash
from v3_arch.evaluate import evaluate, moving_block_bootstrap_interval
from next_day_arch.target import configured_target
from spectral_v2_arch.runtime import runtime_info

from .config import default_config, validate_config
from .data import file_hash, inner_partition, original_history, prepare_data
from .spectral import SpectralNormalizer
from .training import normalizer_hash, refit_predict, select_epochs


def metrics(y: np.ndarray, scores: np.ndarray) -> dict:
    """Use the established unweighted metrics, adding ROC AUC when defined."""
    result = evaluate(y, scores, threshold=0.5)
    result["roc_auc"] = float(roc_auc_score(y, scores)) if len(np.unique(y)) == 2 else None
    return result


def suggest_params(trial: optuna.Trial, cfg: dict) -> dict:
    """Bounded search shared by both families; transforms are fixed except history."""
    params = {name: trial.suggest_categorical(name, cfg["search"][name])
              for name in ("width", "dense", "dropout", "batch_size")}
    for name in ("lr", "weight_decay"):
        params[name] = trial.suggest_float(name, *cfg["search"][name], log=True)
    params["lookback"] = trial.suggest_categorical("lookback", cfg["representation"]["lookbacks"])
    return params


def write_json(path: Path, value: Any) -> None:
    """Atomically publish a complete local record, never partial JSON."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(value, indent=2, allow_nan=False), encoding="utf-8")
    temporary.replace(path)


def implementation_hash() -> str:
    digest = hashlib.sha256()
    root = Path(__file__).parent.parent
    paths = list(Path(__file__).parent.glob("*.py"))
    for package in ("next_day_arch", "v3_arch"):
        paths.extend((root / package).glob("*.py"))
        paths.extend((root / package / "models").glob("*.py"))
    for path in sorted(paths):
        digest.update(str(path.relative_to(root)).encode())
        digest.update(path.read_bytes())
    return digest.hexdigest()


def _fit_fold(data, fold, architecture: str, cfg: dict, save_dir: Path | None,
              report_dir: Path | None = None) -> dict:
    train, valid = inner_partition(data, fold.train, cfg)
    normalizers = {key: SpectralNormalizer(cfg["preprocessing"]["std_floor"]).fit(value[train])
                   for key, value in data.tensors.items()}
    inner_train = {key: norm.transform(data.tensors[key][train]) for key, norm in normalizers.items()}
    inner_valid = {key: norm.transform(data.tensors[key][valid]) for key, norm in normalizers.items()}
    weights = data.weights(train, cfg["preprocessing"]["sample_weight_lambda"])

    def objective(trial: optuna.Trial) -> float:
        params = suggest_params(trial, cfg)
        lookback = params["lookback"]
        epochs, score = select_epochs(architecture, params, cfg, inner_train[lookback], data.y[train],
                                      weights, inner_valid[lookback], data.y[valid], trial)
        trial.set_user_attr("selected_epochs", epochs)
        return score

    study = optuna.create_study(direction="maximize", sampler=optuna.samplers.TPESampler(seed=cfg["seed"]),
                                 pruner=optuna.pruners.NopPruner())
    study.optimize(objective, n_trials=int(cfg["comparison"]["n_trials"]), catch=(ValueError, RuntimeError))
    completed = [trial for trial in study.trials if trial.state == optuna.trial.TrialState.COMPLETE]
    trial_records = [{"number": trial.number, "state": trial.state.name, "value": trial.value,
                      "params": trial.params, "selected_epochs": trial.user_attrs.get("selected_epochs")}
                     for trial in study.trials]
    study_record = {"budget": cfg["comparison"]["n_trials"], "completed": len(completed),
                    "failed": sum(t.state == optuna.trial.TrialState.FAIL for t in study.trials),
                    "pruned": sum(t.state == optuna.trial.TrialState.PRUNED for t in study.trials),
                    "trials": trial_records}
    if report_dir is not None:
        write_json(report_dir / f"{data.symbol}_{architecture}_study{fold.fold}.json", study_record)
    if not completed:
        raise ValueError("study has no valid completed trial")
    params = study.best_params
    epochs = int(study.best_trial.user_attrs["selected_epochs"])
    lookback = params["lookback"]
    seed_scores, states, normalizer, count = refit_predict(
        architecture, params, cfg, data.tensors[lookback][fold.train], data.y[fold.train],
        data.weights(fold.train, cfg["preprocessing"]["sample_weight_lambda"]), data.tensors[lookback][fold.valid], epochs)
    scores = seed_scores.mean(axis=0)
    if not np.isfinite(scores).all():
        raise ValueError("outer predictions contain nonfinite scores")
    if save_dir is not None:
        save_dir.mkdir(parents=True, exist_ok=True)
        torch.save({"architecture": architecture, "target": configured_target(cfg),
                    "runtime": runtime_info(cfg), "params": params, "states": states,
                    "normalizer_mean": normalizer.mean, "normalizer_std": normalizer.std,
                    "epochs": epochs, "seeds": cfg["ensemble"]["seeds"], "threshold": 0.5,
                    "identity_hash": data.identity_hash}, save_dir / f"{data.symbol}_{architecture}_fold{fold.fold}.pt")
    return {"number": fold.fold, "n_train": len(fold.train), "n_valid": len(fold.valid),
            "inner": {"n_train": len(train), "n_valid": len(valid), "purge_rows": 1,
                      "train_outcome_end": str(data.outcome_date.iloc[train[-1]].date()),
                      "validation_prediction_start": str(data.prediction_date.iloc[valid[0]].date()),
                      "normalizer_hash": normalizer_hash(normalizers[lookback])},
            "study": {**study_record, "best_params": params, "inner_balanced_accuracy": study.best_value},
            "selected_epochs": epochs, "model_parameters": count, "tensor_shape": list(data.tensors[lookback].shape[1:]),
            "normalizer_hash": normalizer_hash(normalizer),
            "normalizer_fit_prediction_end": str(data.prediction_date.iloc[fold.train[-1]].date()),
            "prediction_dates": [str(value.date()) for value in data.prediction_date.iloc[fold.valid]],
            "outcome_dates": [str(value.date()) for value in data.outcome_date.iloc[fold.valid]],
            "truth": data.y[fold.valid].tolist(), "probability_up": scores.tolist(),
            "seed_metrics": {str(seed): metrics(data.y[fold.valid], proba)
                             for seed, proba in zip(cfg["ensemble"]["seeds"], seed_scores)},
            "metrics": metrics(data.y[fold.valid], scores)}


def run_experiment(cfg: dict, symbol: str, architecture: str, *, combined: pd.DataFrame | None = None,
                   output_dir: str | Path | None = None, audit_receipt: dict | None = None) -> dict:
    """Public seam for isolated fitting, provenance and complete/smoke reporting."""
    validate_config(cfg)
    if architecture not in cfg["comparison"]["architectures"]:
        raise ValueError("architecture is not configured")
    torch.set_num_threads(int(cfg["training"]["torch_threads"]))
    optuna.logging.set_verbosity(optuna.logging.WARNING)
    hashes = {}
    original_inputs = combined is None
    if combined is None:
        combined, hashes = original_history(cfg)
    data = prepare_data(combined, symbol, cfg)
    implementation = implementation_hash()
    identity = config_hash(cfg)
    digest = hashlib.sha256(data.y.tobytes() + data.returns.to_numpy(dtype=np.float64).tobytes())
    for lookback, tensor in sorted(data.tensors.items()):
        digest.update(str(lookback).encode())
        digest.update(tensor.tobytes())
    content_hash = digest.hexdigest()
    reference_config_hash = file_hash(cfg["reference_config_path"])
    run_key = hashlib.sha256(json.dumps([identity, implementation, data.identity_hash, content_hash,
                                        reference_config_hash, hashes], sort_keys=True).encode()).hexdigest()
    folds = data.folds[:cfg["comparison"]["fold_limit"]]
    records = []
    root = Path(output_dir) if output_dir is not None else None
    for fold in folds:
        path = root / f"{symbol}_{architecture}_fold{fold.fold}.json" if root is not None else None
        if path is not None and path.exists():
            cached = json.loads(path.read_text(encoding="utf-8"))
            if cached.get("run_key") != run_key:
                raise ValueError(f"stale checkpoint {path.name}; use a different reports directory")
            record = cached["fold"]
        else:
            print(f"{symbol} {architecture} fold {fold.fold}/{len(folds)}: {cfg['comparison']['n_trials']} trials", flush=True)
            try:
                record = _fit_fold(data, fold, architecture, cfg,
                                   Path(cfg["outputs"]["artifacts_dir"]) if root else None, root)
            except Exception as error:
                if root is not None:
                    write_json(root / f"{symbol}_{architecture}_failure{fold.fold}.json",
                               {"status": "failed", "run_key": run_key, "symbol": symbol,
                                "architecture": architecture, "fold": fold.fold, "error": str(error),
                                "complete": False, "observed_success": None})
                raise
            if path is not None:
                write_json(path, {"run_key": run_key, "fold": record})
        records.append(record)
    scores = [row["metrics"]["balanced_accuracy"] for row in records]
    audit_matches = (audit_receipt is not None and audit_receipt.get("pass") is True
                     and audit_receipt.get("input_hashes") == hashes
                     and audit_receipt.get("stocks", {}).get(symbol, {}).get("identity_hash") == data.identity_hash)
    full = (original_inputs and audit_matches and cfg["run_mode"] == "full" and len(records) == 8
            and cfg["comparison"]["n_trials"] == 50 and cfg["ensemble"]["seeds"] == [42, 43, 44]
            and cfg["training"]["max_epochs"] >= default_config()["training"]["max_epochs"])
    truth = np.concatenate([row["truth"] for row in records])
    proba = np.concatenate([row["probability_up"] for row in records])
    bootstrap = cfg["bootstrap"]
    uncertainty = moving_block_bootstrap_interval(truth, (proba >= 0.5).astype(int),
        block_length=min(bootstrap["block_length"], len(truth)), iterations=bootstrap["iterations"],
        seed=cfg["seed"], confidence_level=bootstrap["confidence_level"]) if len(np.unique(truth)) == 2 else None
    if hashes:
        _, after = original_history(cfg)
        if after != hashes:
            raise ValueError("original datasets changed during the experiment")
    record = {"symbol": symbol, "target": configured_target(cfg), "architecture": architecture, "complete": full,
              "observed_success": bool(np.mean(scores) > 0.5) if full else None,
              "threshold": 0.5, "test_scored": False, "eligible_for_live_orders": False,
              "folds": records, "mean_balanced_accuracy": float(np.mean(scores)),
              "worst_balanced_accuracy": float(np.min(scores)), "std_balanced_accuracy": float(np.std(scores)),
              "mean_roc_auc": (float(np.mean([row["metrics"]["roc_auc"] for row in records if row["metrics"]["roc_auc"] is not None]))
                               if any(row["metrics"]["roc_auc"] is not None for row in records) else None),
              "pooled_metrics": metrics(truth, proba), "pooled_balanced_accuracy_interval": uncertainty,
              "interval_scope": "pooled chronological outer predictions; not the arithmetic mean of fold scores",
              "provenance": {"target": configured_target(cfg), "runtime": runtime_info(cfg),
                  "input_hashes": hashes, "identity_hash": data.identity_hash,
                  "config_hash": identity, "implementation_hash": implementation, "run_key": run_key,
                  "content_hash": content_hash, "reference_config_hash": reference_config_hash,
                  "run_mode": cfg["run_mode"], "original_inputs": original_inputs, "input_audit_pass": audit_matches,
                  "train_rows": int(data.split.eq("train").sum()), "valid_rows": int(data.split.eq("valid").sum()),
                  "configuration": cfg, "seeds": cfg["ensemble"]["seeds"]}}
    if root is not None:
        write_json(root / f"{symbol}_{architecture}.json", record)
    return record
