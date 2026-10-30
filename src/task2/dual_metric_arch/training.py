"""Fresh, nested chronological selection and exact frozen-ensemble decisions."""
from __future__ import annotations

import hashlib
import warnings

import numpy as np
import optuna
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.exceptions import ConvergenceWarning

from .config import PROFILE, threshold_grid
from .decision import partition, metric_values, choose_threshold, decision_key
from .models import representation, preprocessor
from .neural import fit_neural, ensemble_scores


def raw_inputs(data, variant):
    return data.inputs[representation(variant)]


def simple_scores(data, train, valid):
    majority = float(data.identity.target.iloc[train].mean() > .5)
    previous = np.nan_to_num(data.inputs["previous_direction"][valid], nan=majority)
    return {"majority": np.full(len(valid), majority), "morning_persistence": previous}


def baseline_metrics(y, values):
    return {name: metric_values(y, scores) for name, scores in values.items()}


def unique_columns(X):
    """Exact duplicate columns, identified solely on the fitting prefix."""
    flat = np.asarray(X, dtype=float).reshape(len(X), -1)
    found, columns = set(), []
    for index in range(flat.shape[1]):
        column = np.ascontiguousarray(flat[:, index])
        key = hashlib.sha256(column.tobytes()).digest()
        if key not in found:
            found.add(key)
            columns.append(index)
    return np.asarray(columns, dtype=int)


def fit_linear(X, y, C, cfg):
    """Fit an unweighted linear comparator and exact deduplication on this prefix."""
    flat = np.asarray(X).reshape(len(X), -1)
    columns = unique_columns(flat)
    estimator = make_pipeline(SimpleImputer(strategy="median", keep_empty_features=True), StandardScaler(),
                             LogisticRegression(C=C, max_iter=cfg["paper"]["comparison"]["logreg_max_iter"],
                                                random_state=cfg["paper"]["seed"]))
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always", ConvergenceWarning)
        estimator.fit(flat[:, columns], y)
    if any(issubclass(w.category, ConvergenceWarning) for w in caught):
        raise ValueError("Logistic Regression did not converge under its declared fitting budget")
    return {"estimator": estimator, "columns": columns, "C": C,
            "iterations": estimator[-1].n_iter_.tolist(), "convergence_verified": True}


def linear_scores(fitted, X):
    flat = np.asarray(X).reshape(len(X), -1)
    return fitted["estimator"].predict_proba(flat[:, fitted["columns"]])[:, 1]


def select_linear(train, ytrain, valid, yvalid, baselines, cfg):
    """Choose C against the two causal nonlearned controls on earlier selection data."""
    choices = []
    for C in cfg["paper"]["comparison"]["logreg_C"]:
        fitted = fit_linear(train, ytrain, C, cfg)
        choice = choose_threshold(yvalid, linear_scores(fitted, valid), baselines, threshold_grid(cfg))
        choices.append((choice, C, fitted))
    best = max(choices, key=lambda row: (*decision_key(row[0]), -row[1]))
    trace = [{"C": C, **{k: v for k, v in choice.items() if k != "frontier"}} for choice, C, _ in choices]
    return best[1], best[0], trace


def _partition_record(data, p):
    row = {}
    for name, indices in [("fit", p.fit), ("selection", p.selection), ("refit", p.refit), ("decision", p.decision)]:
        row[name + "_count"] = len(indices)
        row[name + "_first_prediction"] = str(data.identity.prediction_date.iloc[indices[0]].date())
        row[name + "_last_outcome"] = str(data.identity.outcome_date.iloc[indices[-1]].date())
    return row


def _entries(y, values, thresholds=None):
    thresholds = thresholds or {}
    return {name: {"scores": scores.tolist(), "threshold": thresholds.get(name, .5),
                   "decisions": (scores >= thresholds.get(name, .5)).astype(int).tolist(),
                   "metrics": metric_values(y, scores, thresholds.get(name, .5))}
            for name, scores in values.items()}


def fit_fold(data, fold, variant: str, cfg: dict):
    """Select earlier, refit before the decision block, then freeze ensemble/threshold."""
    interval = getattr(data, "interval", cfg["timeframes"][0])
    p = partition(data, fold.train, cfg)
    raw, y = raw_inputs(data, variant), data.identity.target.to_numpy(dtype=int)
    inner_prep = preprocessor(variant, cfg).fit(raw[p.fit], y[p.fit])
    inner_train, inner_valid = inner_prep.transform(raw[p.fit]), inner_prep.transform(raw[p.selection])
    inner_baselines = baseline_metrics(y[p.selection], simple_scores(data, p.fit, p.selection))
    C, inner_linear_choice, linear_trace = select_linear(inner_train, y[p.fit], inner_valid, y[p.selection], inner_baselines, cfg)
    inner_baselines["matching_logreg"] = inner_linear_choice["metrics"]
    paper = cfg["paper"]

    def objective(trial):
        params = {"lr": trial.suggest_float("lr", *paper["search"]["lr"], log=True),
                  "weight_decay": trial.suggest_float("weight_decay", *paper["search"]["weight_decay"], log=True),
                  "batch_size": trial.suggest_categorical("batch_size", paper["search"]["batch_size"])}
        if variant == "temporal":
            params.update(width=trial.suggest_categorical("width", cfg["temporal"]["widths"]),
                          depth=trial.suggest_categorical("depth", cfg["temporal"]["depths"]))
        _, trace = fit_neural(variant, cfg, params, inner_train, y[p.fit], paper["seed"],
                              paper["training"]["max_epochs"], interval,
                              selection=(inner_valid, y[p.selection], inner_baselines))
        trace["best_selection"].pop("frontier", None)
        trial.set_user_attr("training", trace)
        return trace["best_selection"]["minimum_margin"]

    study = optuna.create_study(direction="maximize", sampler=optuna.samplers.TPESampler(seed=paper["seed"]))
    study.optimize(objective, n_trials=paper["comparison"]["n_trials"])
    winner = max(study.trials, key=lambda t: (*decision_key(t.user_attrs["training"]["best_selection"]), -t.number))
    params = dict(winner.params)
    epochs = winner.user_attrs["training"]["selected_epochs"]
    prep = preprocessor(variant, cfg).fit(raw[p.refit], y[p.refit])
    train = prep.transform(raw[p.refit])
    decision, outer = prep.transform(raw[p.decision]), prep.transform(raw[fold.valid])
    states, traces = [], []
    for seed in paper["ensemble"]["seeds"]:
        state, trace = fit_neural(variant, cfg, params, train, y[p.refit], seed, epochs, interval)
        states.append(state)
        traces.append(trace)
    bundle = {"profile": PROFILE, "target": cfg["target"], "information_boundary": cfg["information_boundary"],
              "variant": variant, "configuration": cfg, "preprocessor": prep, "states": states,
              "shape": tuple(train.shape[1:]), "interval": interval, "parameters": params,
              "epochs": epochs, "seeds": list(paper["ensemble"]["seeds"]), "partitions": _partition_record(data, p),
              "parameter_count": traces[0]["parameters"], "training_traces": traces}
    comparator = fit_linear(train, y[p.refit], C, cfg)
    decision_base_scores = simple_scores(data, p.refit, p.decision)
    decision_baselines = baseline_metrics(y[p.decision], decision_base_scores)
    comparator_decision_scores = linear_scores(comparator, decision)
    comparator_choice = choose_threshold(y[p.decision], comparator_decision_scores, decision_baselines, threshold_grid(cfg))
    decision_baselines["matching_logreg"] = comparator_choice["metrics"]
    decision_scores = ensemble_scores(bundle, decision)
    choice = choose_threshold(y[p.decision], decision_scores, decision_baselines, threshold_grid(cfg))
    bundle.update(threshold=choice["threshold"], comparator=comparator, comparator_threshold=comparator_choice["threshold"])
    scores = ensemble_scores(bundle, outer)
    outer_baselines = simple_scores(data, p.refit, fold.valid)
    outer_baselines["matching_logreg"] = linear_scores(comparator, outer)
    return {"bundle": bundle, "scores": scores,
            "baselines": _entries(y[fold.valid], outer_baselines, {"matching_logreg": comparator_choice["threshold"]}),
            "decision": choice, "comparator_decision": comparator_choice,
            "trials": [{"number": t.number, "state": t.state.name, "value": t.value,
                        "parameters": t.params, **t.user_attrs} for t in study.trials],
            "linear_selection": linear_trace, "partition": p, "inner_preprocessor": inner_prep,
            "decision_scores": decision_scores}


def fit_blend(data, fold, base: dict, cfg: dict):
    """Choose a convex blend on held-out decision data without refitting its bases."""
    p = base["partition"]
    y, tab = data.identity.target.to_numpy(dtype=int), data.inputs["tabular"]
    variant = base["bundle"]["variant"]
    raw = raw_inputs(data, variant)
    simple_inner = baseline_metrics(y[p.selection], simple_scores(data, p.fit, p.selection))
    tab_C, _, tab_trace = select_linear(tab[p.fit], y[p.fit], tab[p.selection], y[p.selection], simple_inner, cfg)
    tabular = fit_linear(tab[p.refit], y[p.refit], tab_C, cfg)
    tab_decision, tab_outer = linear_scores(tabular, tab[p.decision]), linear_scores(tabular, tab[fold.valid])

    def union(prep, indices):
        image = prep.transform(raw[indices]).reshape(len(indices), -1)
        return np.concatenate([image, tab[indices]], axis=1)
    inner_prep, prep = base["inner_preprocessor"], base["bundle"]["preprocessor"]
    C, _, union_trace = select_linear(union(inner_prep, p.fit), y[p.fit], union(inner_prep, p.selection),
                                      y[p.selection], simple_inner, cfg)
    comparator = fit_linear(union(prep, p.refit), y[p.refit], C, cfg)
    simple_decision_scores = simple_scores(data, p.refit, p.decision)
    decision_baselines = baseline_metrics(y[p.decision], simple_decision_scores)
    comparator_choice = choose_threshold(y[p.decision], linear_scores(comparator, union(prep, p.decision)),
                                         decision_baselines, threshold_grid(cfg))
    tab_choice = choose_threshold(y[p.decision], tab_decision, decision_baselines, threshold_grid(cfg))
    decision_baselines["matching_logreg"] = comparator_choice["metrics"]
    choices = []
    for weight in cfg["blend_weights"]:
        scores = weight * base["decision_scores"] + (1 - weight) * tab_decision
        choices.append({"weight": weight, **choose_threshold(y[p.decision], scores, decision_baselines, threshold_grid(cfg))})
    choice = max(choices, key=lambda row: (*decision_key(row), -row["weight"]))
    scores = choice["weight"] * base["scores"] + (1 - choice["weight"]) * tab_outer
    bundle = {"profile": PROFILE, "target": cfg["target"], "information_boundary": cfg["information_boundary"],
              "variant": "blend_" + variant, "configuration": cfg, "cnn": base["bundle"], "tabular": tabular,
              "weight": choice["weight"], "threshold": choice["threshold"], "comparator": comparator,
              "comparator_threshold": comparator_choice["threshold"], "partitions": base["bundle"]["partitions"],
              "interval": base["bundle"]["interval"], "epochs": base["bundle"]["epochs"],
              "seeds": base["bundle"]["seeds"], "parameters": base["bundle"]["parameters"],
              "parameter_count": base["bundle"]["parameter_count"]}
    outer_baselines = simple_scores(data, p.refit, fold.valid)
    outer_baselines["matching_logreg"] = linear_scores(comparator, union(prep, fold.valid))
    controls = [{"weight": row["weight"], "threshold": row["threshold"],
                 "decision": {k: v for k, v in row.items() if k not in {"frontier", "weight"}},
                 "metrics": metric_values(y[fold.valid], row["weight"] * base["scores"] + (1 - row["weight"]) * tab_outer,
                                          row["threshold"])} for row in choices]
    return {"bundle": bundle, "scores": scores, "decision": choice,
            "baselines": _entries(y[fold.valid], outer_baselines, {"matching_logreg": comparator_choice["threshold"]}),
            "comparator_decision": comparator_choice, "linear_selection": union_trace,
            "tabular_selection": tab_trace, "fixed_weight_controls": controls,
            "component_controls": {"cnn": metric_values(y[fold.valid], base["scores"], base["bundle"]["threshold"]),
                                   "tabular": metric_values(y[fold.valid], tab_outer, tab_choice["threshold"])},
            "trials": [], "partition": p}
