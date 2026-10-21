"""Equal-budget nested tuning; outer outcomes are used only after refitting."""
from __future__ import annotations

import hashlib
from pathlib import Path
import warnings

import numpy as np
import optuna
import torch
from sklearn.exceptions import ConvergenceWarning
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import balanced_accuracy_score

from cnn_arch.comparison import implementation_hash as legacy_hash, write_json
from cnn_arch.data import file_hash
from spectral_v2_arch.runtime import batch_scores, resolve_device, runtime_info
from v3_arch.config import config_hash
from next_day_arch.target import configured_target

from .data import inner_partition
from .evaluation import metrics, paired_intervals
from .predict import predict_bundle
from .preprocessing import ImagePreprocessor
from .training import cpu_state, fit_model


def implementation_hash() -> str:
    digest = hashlib.sha256(legacy_hash().encode())
    for directory in (Path(__file__).parent, Path(__file__).parent.parent / "spectral_v2_arch"):
        for path in sorted(directory.glob("*.py")):
            digest.update(path.name.encode())
            digest.update(path.read_bytes())
    return digest.hexdigest()


def _raw(data, architecture, lookback):
    return data.inputs[architecture][lookback] if architecture == "jia" else data.inputs[architecture]


def _logreg(train, y_train, valid, cfg, C):
    estimator = LogisticRegression(C=C, max_iter=cfg["comparison"]["logreg_max_iter"], random_state=cfg["seed"])
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always", ConvergenceWarning)
        estimator.fit(train.reshape(len(train), -1), y_train)
    scores = estimator.predict_proba(valid.reshape(len(valid), -1))[:, 1]
    return scores, {"C": C, "iterations": estimator.n_iter_.tolist(),
                    "convergence_warning": any(issubclass(w.category, ConvergenceWarning) for w in caught)}


def fit_fold(data, fold, architecture: str, cfg: dict, reports: Path, artifacts: Path, provenance: dict) -> dict:
    left, right = inner_partition(data, fold.train, cfg)
    lookbacks = cfg["representation"]["jia"]["lookbacks"] if architecture == "jia" else [None]
    inner = {}
    for lookback in lookbacks:
        raw = _raw(data, architecture, lookback)
        prep = ImagePreprocessor(architecture, cfg).fit(raw[left], data.y[left])
        inner[lookback] = (prep.transform(raw[left]), prep.transform(raw[right]))

    def objective(trial):
        parameters = {"lr": trial.suggest_float("lr", *cfg["search"]["lr"], log=True),
                      "weight_decay": trial.suggest_float("weight_decay", *cfg["search"]["weight_decay"], log=True),
                      "batch_size": trial.suggest_categorical("batch_size", cfg["search"]["batch_size"])}
        lookback = trial.suggest_categorical("lookback", lookbacks) if architecture == "jia" else None
        train, valid = inner[lookback]
        model, trace = fit_model(architecture, cfg, parameters, train, data.y[left], cfg["seed"],
                                 cfg["training"]["max_epochs"], (valid, data.y[right]), trial)
        del model
        trial.set_user_attr("training", trace)
        return trace["best_inner_balanced_accuracy"]

    study = optuna.create_study(direction="maximize", sampler=optuna.samplers.TPESampler(seed=cfg["seed"]))
    study.optimize(objective, n_trials=cfg["comparison"]["n_trials"])
    best = study.best_trial
    lookback = best.params.get("lookback")
    raw = _raw(data, architecture, lookback)
    outer_prep = ImagePreprocessor(architecture, cfg).fit(raw[fold.train], data.y[fold.train])
    train, valid = outer_prep.transform(raw[fold.train]), outer_prep.transform(raw[fold.valid])
    epochs = best.user_attrs["training"]["selected_epochs"]
    states, scores, traces = [], [], []
    device = resolve_device(cfg)
    for seed in cfg["ensemble"]["seeds"]:
        model, trace = fit_model(architecture, cfg, best.params, train, data.y[fold.train], seed, epochs)
        scores.append(batch_scores(model, valid, device, cfg["training"]["inference_batch_size"]))
        states.append(cpu_state(model))
        traces.append(trace)
        del model
    prediction = np.mean(scores, axis=0)

    # The comparator receives exactly the CNN's transformed information. Its C
    # and (for Jia) context are selected using inner validation, never outer y.
    logistic_candidates = []
    for context, (inner_train, inner_valid) in inner.items():
        for C in cfg["comparison"]["logreg_C"]:
            score, info = _logreg(inner_train, data.y[left], inner_valid, cfg, C)
            logistic_candidates.append({**info, "lookback": context,
                "inner_balanced_accuracy": float(balanced_accuracy_score(data.y[right], score >= 0.5))})
    winner = max(logistic_candidates, key=lambda record: record["inner_balanced_accuracy"])
    log_raw = _raw(data, architecture, winner["lookback"])
    # Selection for Tatane is shared with the CNN, fitted on the same prefix.
    log_prep = ImagePreprocessor(architecture, cfg).fit(log_raw[fold.train], data.y[fold.train])
    logistic, log_info = _logreg(log_prep.transform(log_raw[fold.train]), data.y[fold.train],
                                log_prep.transform(log_raw[fold.valid]), cfg, winner["C"])
    majority = int(np.count_nonzero(data.y[fold.train] == 1) > len(fold.train) / 2)
    name = f"{data.symbol}_{architecture}_fold{fold.fold}"
    bundle = {"architecture": architecture, "target": configured_target(cfg), "configuration": cfg, "preprocessing": outer_prep.state(),
              "states": states, "input_shape": list(train.shape[1:]), "lookback": lookback,
              "parameters": best.params, "selected_epochs": epochs, "seeds": cfg["ensemble"]["seeds"],
              "identity_hash": data.identity_hash, "feature_names": data.feature_names if architecture == "tatane" else None,
              "provenance": provenance, "prediction_scope": "development-fold model, not production approved"}
    path = artifacts / f"{name}.pt"
    torch.save(bundle, path)
    restored = predict_bundle(path, raw[fold.valid], cfg["training"]["device"], expected_target=configured_target(cfg))
    np.testing.assert_allclose(prediction, restored, atol=1e-7, rtol=1e-6)
    identity = data.identities
    selected = outer_prep.selected
    result = {
        "symbol": data.symbol, "architecture": architecture, "fold": fold.fold,
        "prediction_dates": identity.prediction_date.iloc[fold.valid].astype(str).tolist(),
        "outcome_dates": identity.outcome_date.iloc[fold.valid].astype(str).tolist(),
        "truth": data.y[fold.valid].tolist(), "scores": prediction.tolist(),
        "seed_scores": [value.tolist() for value in scores],
        "baselines": {"majority": [majority] * len(fold.valid),
                      "previous_direction": data.previous_direction[fold.valid].tolist(),
                      "logreg": logistic.tolist()},
        "metrics": metrics(data.y[fold.valid], prediction), "logreg_metrics": metrics(data.y[fold.valid], logistic),
        "inner_train_last_outcome": str(identity.outcome_date.iloc[left].max()),
        "inner_validation_first_prediction": str(identity.prediction_date.iloc[right[0]]),
        "outer_train_last_outcome": str(identity.outcome_date.iloc[fold.train].max()),
        "outer_validation_first_prediction": str(identity.prediction_date.iloc[fold.valid[0]]),
        "n_train": len(fold.train), "n_inner_train": len(left), "n_inner_valid": len(right),
        "input_shape": list(train.shape[1:]), "model_parameters": traces[0]["parameters"],
        "selected_epochs": epochs, "best_parameters": best.params, "refit_traces": traces,
        "trials": [{"number": t.number, "state": t.state.name, "value": t.value,
                    "parameters": t.params, **t.user_attrs} for t in study.trials],
        "logreg_selection": {"candidates": logistic_candidates, "selected": winner, "refit": log_info},
        "selected_feature_names": [data.feature_names[i] for i in selected] if selected is not None else None,
        "selection_intersection_k": outer_prep.intersection_k,
        "preprocessing_hash": hashlib.sha256(outer_prep.mean.tobytes() + outer_prep.std.tobytes()
                                             + (selected.tobytes() if selected is not None else b"")).hexdigest(),
        "bundle_path": str(path), "bundle_sha256": file_hash(path), "restoration_verified": True,
        "maximum_restore_difference": float(np.max(np.abs(prediction - restored))), "provenance": provenance,
    }
    write_json(reports / f"{name}.json", result)
    return result


def run_model(data, architecture: str, cfg: dict, reports: Path, artifacts: Path, hashes: dict) -> dict:
    provenance = {"target": configured_target(cfg), "config_hash": config_hash(cfg), "implementation_hash": implementation_hash(),
                  "input_hashes": hashes, "identity_hash": data.identity_hash, "runtime": runtime_info(cfg),
                  "test_scored": False}
    limit = cfg["comparison"]["fold_limit"]
    folds = [fit_fold(data, fold, architecture, cfg, reports, artifacts, provenance) for fold in data.folds[:limit]]
    truth = np.concatenate([fold["truth"] for fold in folds])
    scores = np.concatenate([fold["scores"] for fold in folds])
    baselines = {name: (np.concatenate([fold["baselines"][name] for fold in folds]) >= 0.5).astype(int)
                 for name in ("majority", "previous_direction", "logreg")}
    result = {"symbol": data.symbol, "architecture": architecture, "folds": folds,
              "complete": cfg.get("run_mode") == "full" and len(folds) == cfg["comparison"]["n_folds"],
              "provenance": provenance, "mean_fold_ba": float(np.mean([f["metrics"]["balanced_accuracy"] for f in folds])),
              "worst_fold_ba": float(min(f["metrics"]["balanced_accuracy"] for f in folds)),
              "pooled_metrics": metrics(truth, scores), "uncertainty": paired_intervals(truth, scores >= 0.5, baselines, cfg["bootstrap"], cfg["seed"]),
              "single_class_folds": sum(f["metrics"]["single_class_predictions"] for f in folds)}
    if implementation_hash() != provenance["implementation_hash"]:
        raise RuntimeError("source changed during run; do not reuse this campaign")
    write_json(reports / f"{data.symbol}_{architecture}.json", result)
    return result
