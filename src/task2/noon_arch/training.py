"""Training-only selection/tuning over existing estimator and CNN interfaces."""
from __future__ import annotations

import itertools

import numpy as np
import optuna
import pandas as pd
from sklearn.impute import SimpleImputer

from histgb_arch.model import HistGradientBoostingAdapter
from next_day_arch.logreg_model import NextSessionLogisticRegressionAdapter
from v3_arch.comparison import backward_select
from v3_arch.evaluate import evaluate, select_threshold
from v3_arch.mlp_adapter import MLPAdapter
from v3_arch.sample_weight import sample_weight_from_dates
from v3_arch.features import V3_FEATURE_ORDER
from paper_cnn_arch.preprocessing import ImagePreprocessor
from paper_cnn_arch.training import fit_model, cpu_state
from spectral_v2_arch.runtime import batch_scores, resolve_device


def adapter_for(model: str, cfg: dict):
    family = cfg["tabular"]
    if model == "mlp":
        return MLPAdapter(family["training"], family["models"]["mlp"], family["training"]["device"])
    if model == "histgb":
        return HistGradientBoostingAdapter()
    if model == "logreg":
        return NextSessionLogisticRegressionAdapter()
    raise ValueError(f"not a tabular model: {model}")


def weights(data, indices: np.ndarray, cfg: dict) -> np.ndarray:
    rows = data.identity.iloc[indices]
    values = sample_weight_from_dates(rows.target_return, rows.outcome_date,
                    cfg["tabular"]["preprocessing"]["sample_weight_lambda"]).to_numpy()
    if not np.isfinite(values).all() or values.sum() <= 0:
        raise ValueError("training return weights must be finite with positive sum")
    return values


def inner_partition(data, indices: np.ndarray, cfg: dict) -> tuple[np.ndarray, np.ndarray]:
    count = max(2, round(len(indices) * cfg["inner_valid_fraction"]))
    left, right = indices[:-count - cfg["purge_rows"]], indices[-count:]
    if len(left) < 4 or len(np.unique(data.identity.target.iloc[left])) != 2:
        raise ValueError("inner training prefix needs sufficient binary history")
    if data.identity.outcome_date.iloc[left].max() >= data.identity.prediction_date.iloc[right[0]]:
        raise ValueError("unresolved outcome at inner boundary")
    return left, right


def base_params(model: str, cfg: dict) -> dict:
    family = cfg["tabular"]
    if model == "mlp":
        return {**family["training"], **family["models"][model]}
    return dict(family["models"][model])


def _quality(y, scores):
    metrics = evaluate(y, scores)
    return metrics["balanced_accuracy"], metrics["accuracy"]


def tune_tabular(data, model: str, cfg: dict) -> dict:
    """Tune once in the first outer training prefix: 50 trials TOTAL.

    Later outer validation outcomes cannot select a setting used by an earlier
    model. Outer windows still measure the locked initial selection strategy.
    """
    left, right = inner_partition(data, data.folds[0].train, cfg)
    raw = data.inputs["tabular"]
    imputer = SimpleImputer(strategy="median", keep_empty_features=True).fit(raw[left])
    train, valid = imputer.transform(raw[left]), imputer.transform(raw[right])
    y = data.identity.target.to_numpy(dtype=int)
    weight = weights(data, left, cfg)
    adapter = adapter_for(model, cfg)
    parameters = base_params(model, cfg)
    seed = cfg["tabular"]["seed"]
    minimum_features = cfg["tabular"]["comparison"]["min_features"]
    names = list(V3_FEATURE_ORDER)
    selected = list(range(len(names)))
    selection = None
    trace = []

    if model == "logreg":
        grid = cfg["tabular"]["comparison"]["logreg_grid"]
        choices = list(itertools.product(grid["scalers"], grid["C"]))
        if cfg["mode"] == "smoke":
            choices = [("standard", 1.)]
        best = None
        current = selected.copy()
        while True:
            subsets = [current] if best is None else [current[:i] + current[i + 1:] for i in range(len(current))]
            level = []
            for subset in subsets:
                for scaler, C in choices:
                    params = {**parameters, "scaler": scaler, "C": C}
                    fitted = adapter.fit_decision(train[:, subset], y[left], weight,
                                                  valid[:, subset], y[right], params, seed)
                    threshold = float(np.median(adapter.predict_proba(fitted["state"], train[:, subset])))
                    quality = evaluate(y[right], fitted["valid_proba"], threshold)
                    entry = {"features": subset, "params": params,
                             "balanced_accuracy": quality["balanced_accuracy"], "accuracy": quality["accuracy"]}
                    level.append(entry)
            winner = max(level, key=lambda row: (row["balanced_accuracy"], row["accuracy"], -len(row["features"])))
            trace.extend(level)
            if best is None or (winner["balanced_accuracy"], winner["accuracy"], -len(winner["features"])) > (
                                best["balanced_accuracy"], best["accuracy"], -len(best["features"])):
                best = winner
            current = winner["features"]
            if not cfg["selection_enabled"] or len(current) <= minimum_features:
                break
        return {"parameters": best["params"], "selected": best["features"], "trials": trace,
                "selection": {"method": "inner_grid_backward", "selected_features": [names[i] for i in best["features"]]},
                "tuning_last_outcome": str(data.identity.outcome_date.iloc[right[-1]].date())}

    if cfg["selection_enabled"]:
        selection = backward_select(adapter, pd.DataFrame(train, columns=names), y[left], weight,
                                    pd.DataFrame(valid, columns=names), y[right], parameters, seed, min_features=minimum_features)
        selected = [names.index(name) for name in selection["selected_features"]]

    def objective(trial):
        params = adapter.suggest(trial, parameters)
        result = adapter.fit_decision(train[:, selected], y[left], weight,
                                      valid[:, selected], y[right], params, seed)
        quality = _quality(y[right], result["valid_proba"])
        trial.set_user_attr("accuracy", quality[1])
        trial.set_user_attr("parameters", params)
        trial.set_user_attr("epochs", result["epochs"])
        return quality[0]

    study = optuna.create_study(direction="maximize", sampler=optuna.samplers.TPESampler(seed=seed))
    study.optimize(objective, n_trials=cfg["tabular"]["comparison"]["n_trials"])
    best_trial = max(study.trials, key=lambda trial: (trial.value, trial.user_attrs["accuracy"]))
    return {"parameters": best_trial.user_attrs["parameters"], "selected": selected, "selection": selection,
            "trials": [{"number": t.number, "value": t.value, "state": t.state.name, **t.user_attrs} for t in study.trials],
            "tuning_last_outcome": str(data.identity.outcome_date.iloc[right[-1]].date())}


def fit_tabular_fold(data, fold, model: str, selection: dict, cfg: dict) -> tuple[dict, np.ndarray, float]:
    left, right = inner_partition(data, fold.train, cfg)
    X, y = data.inputs["tabular"], data.identity.target.to_numpy(dtype=int)
    columns = selection["selected"]
    adapter = adapter_for(model, cfg)
    params = selection["parameters"]
    inner_imputer = SimpleImputer(strategy="median", keep_empty_features=True).fit(X[left])
    inner_train = inner_imputer.transform(X[left])[:, columns]
    inner_valid = inner_imputer.transform(X[right])[:, columns]
    decision = adapter.fit_decision(inner_train, y[left], weights(data, left, cfg), inner_valid, y[right], params, cfg["tabular"]["seed"])
    imputer = SimpleImputer(strategy="median", keep_empty_features=True).fit(X[fold.train])
    train, valid = imputer.transform(X[fold.train])[:, columns], imputer.transform(X[fold.valid])[:, columns]
    seeds = cfg["tabular"]["ensemble"]["seeds"] if model != "logreg" else [cfg["tabular"]["seed"]]
    states = [adapter.fit_full(train, y[fold.train], weights(data, fold.train, cfg), params, seed,
                              epochs=decision["epochs"]) for seed in seeds]
    scores = np.mean([adapter.predict_proba(state, valid) for state in states], axis=0)
    if model == "logreg":
        threshold = float(np.median(adapter.predict_proba(states[0], train)))
    else:
        sweep = cfg["tabular"]["evaluation"]["threshold_sweep"]
        grid = np.arange(sweep["start"], sweep["stop"] + sweep["step"] / 2, sweep["step"]).tolist()
        threshold = select_threshold(y[right], decision["valid_proba"], grid)["threshold"]
    bundle = {"model": model, "imputer": imputer, "selected": columns, "states": states,
              "configuration": cfg, "parameters": params, "seeds": seeds,
              "epochs": decision["epochs"], "threshold": threshold,
              "all_missing_features": np.flatnonzero(np.isnan(X[fold.train]).all(axis=0)).tolist()}
    return bundle, scores, threshold


def fit_cnn_fold(data, fold, model: str, cfg: dict) -> tuple[dict, np.ndarray, float, dict]:
    left, right = inner_partition(data, fold.train, cfg)
    raw, y = data.inputs[model], data.identity.target.to_numpy(dtype=int)
    paper = cfg["paper"]
    seed = paper["seed"]
    prep = ImagePreprocessor(model, paper).fit(raw[left], y[left])
    train, valid = prep.transform(raw[left]), prep.transform(raw[right])

    def objective(trial):
        params = {"lr": trial.suggest_float("lr", *paper["search"]["lr"], log=True),
                  "weight_decay": trial.suggest_float("weight_decay", *paper["search"]["weight_decay"], log=True),
                  "batch_size": trial.suggest_categorical("batch_size", paper["search"]["batch_size"])}
        fitted, trace = fit_model(model, paper, params, train, y[left], seed,
                                  paper["training"]["max_epochs"], (valid, y[right]), trial)
        del fitted
        trial.set_user_attr("training", trace)
        return trace["best_inner_balanced_accuracy"]

    study = optuna.create_study(direction="maximize", sampler=optuna.samplers.TPESampler(seed=seed))
    study.optimize(objective, n_trials=paper["comparison"]["n_trials"])
    winner = study.best_trial
    inner_train, inner_valid = train, valid
    prep = ImagePreprocessor(model, paper).fit(raw[fold.train], y[fold.train])
    train, valid = prep.transform(raw[fold.train]), prep.transform(raw[fold.valid])
    states, scores, traces = [], [], []
    device = resolve_device(paper)
    epochs = winner.user_attrs["training"]["selected_epochs"]
    for seed in paper["ensemble"]["seeds"]:
        fitted, trace = fit_model(model, paper, winner.params, train, y[fold.train], seed, epochs)
        scores.append(batch_scores(fitted, valid, device, paper["training"]["inference_batch_size"]))
        states.append(cpu_state(fitted))
        traces.append(trace)
        del fitted
    # Preserve the existing same-input unweighted Logistic Regression comparator.
    from sklearn.linear_model import LogisticRegression
    a, b = inner_train, inner_valid
    candidates = []
    for C in paper["comparison"]["logreg_C"]:
        comparator = LogisticRegression(C=C, max_iter=paper["comparison"]["logreg_max_iter"], random_state=paper["seed"])
        comparator.fit(a.reshape(len(a), -1), y[left])
        quality = _quality(y[right], comparator.predict_proba(b.reshape(len(b), -1))[:, 1])
        candidates.append((quality, C))
    comparator = LogisticRegression(C=max(candidates)[1], max_iter=paper["comparison"]["logreg_max_iter"], random_state=paper["seed"])
    comparator.fit(train.reshape(len(train), -1), y[fold.train])
    comparator_scores = comparator.predict_proba(valid.reshape(len(valid), -1))[:, 1]
    bundle = {"model": model, "configuration": cfg, "preprocessing": prep.state(), "states": states,
              "shape": tuple(train.shape[1:]), "parameters": winner.params, "seeds": paper["ensemble"]["seeds"],
              "epochs": epochs, "threshold": .5, "comparator": comparator, "training_traces": traces}
    tuning = {"trials": [{"number": t.number, "value": t.value, "state": t.state.name,
                           "parameters": t.params, **t.user_attrs} for t in study.trials],
              "same_input_logreg": evaluate(y[fold.valid], comparator_scores)}
    return bundle, np.mean(scores, axis=0), .5, tuning
