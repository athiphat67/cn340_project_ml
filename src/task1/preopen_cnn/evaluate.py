"""Prespecified nested chronological search; outer scores never select a model."""
from __future__ import annotations

import time
import warnings

import numpy as np
import pandas as pd
from sklearn.exceptions import ConvergenceWarning
from sklearn.model_selection import TimeSeriesSplit

from ..preopen_v3.evaluate import metrics, paired_block_interval
from .model import fit_candidate, predict_members, predict_probability


def candidates(config):
    values = []
    for architecture in config["architectures"]:
        for profile in config["feature_profiles"]:
            for normalization in architecture["normalizations"]:
                if normalization not in config["normalizations"]:
                    raise ValueError("Architecture requests an unregistered scaler")
                for lookback in config["lookbacks"]:
                    spec = {key: value for key, value in architecture.items() if key != "normalizations"}
                    spec.update(kind="cnn", profile=profile, normalization=normalization, lookback=lookback)
                    spec["id"] = f"cnn/{profile}/{normalization}/L{lookback}/{architecture['name']}"
                    values.append(spec)
    for profile in config["feature_profiles"]:
        for baseline in config["baselines"]:
            for lookback in config["lookbacks"]:
                values.append({**baseline, "kind": "tabular", "profile": profile, "normalization": "standard",
                               "lookback": lookback, "id": f"tabular/{profile}/{baseline['name']}/L{lookback}"})
    if len({value["id"] for value in values}) != len(values):
        raise ValueError("Duplicate candidate IDs")
    return values


def chronological_splits(indices, config, *, inner):
    prefix = "inner" if inner else "outer"
    indices = np.asarray(indices, dtype=int)
    splitter = TimeSeriesSplit(n_splits=config[f"{prefix}_splits"], test_size=config[f"{prefix}_test_size"],
                              gap=config["gap_sessions"])
    for train, valid in splitter.split(indices):
        yield indices[train], indices[valid]


def select_candidates(pack, indices, specs, config, *, progress=""):
    splits = list(chronological_splits(indices, config, inner=True))
    scores = []
    for order, spec in enumerate(specs):
        started = time.monotonic()
        truth, probabilities, fits = [], [], []
        failure = None
        for training, valid in splits:
            with warnings.catch_warnings(record=True) as caught:
                warnings.simplefilter("always", ConvergenceWarning)
                model = fit_candidate(pack, training, spec, config)
            if any(issubclass(w.category, ConvergenceWarning) for w in caught):
                failure = "Nonconverged sklearn estimator; excluded from selection"
                break
            model.diagnostics["warnings"] = [f"{w.category.__name__}: {w.message}" for w in caught]
            probabilities.extend(predict_probability(model, pack, valid, config).tolist())
            truth.extend(pack.y[valid].tolist())
            fits.append({"training_end": str(pack.target_dates[training[-1]].date()),
                         "valid_start": str(pack.target_dates[valid[0]].date()),
                         "valid_end": str(pack.target_dates[valid[-1]].date()),
                         "retained_channels": model.normalizer.retained_columns, **model.diagnostics})
        record = {"order": order, "candidate": spec, "failure": failure, "fits": fits}
        if failure is None:
            record.update(metrics(truth, probabilities, config["threshold"]))
        scores.append(record)
        print(f"{progress} [{order + 1}/{len(specs)}] {spec['id']} "
              f"inner={record.get('accuracy', float('nan')):.4f} {time.monotonic()-started:.1f}s", flush=True)
    selected = {}
    for kind in ("cnn", "tabular"):
        eligible = [score for score in scores if score["failure"] is None and score["candidate"]["kind"] == kind]
        if not eligible:
            raise ValueError(f"No eligible candidate for {kind}")
        selected[kind] = max(eligible, key=lambda item: (item["accuracy"], item["balanced_accuracy"], -item["order"]))
    return selected, scores


def nested_evaluation(pack, specs, config, *, on_fold=None):
    predictions, selections, all_scores = [], [], []
    indices = np.arange(len(pack))
    for fold, (training, valid) in enumerate(chronological_splits(indices, config, inner=False)):
        selected, scores = select_candidates(pack, training, specs, config, progress=f"{pack.symbol} outer{fold}")
        all_scores.extend({"outer_fold": fold, **score} for score in scores)
        cnn = fit_candidate(pack, training, selected["cnn"]["candidate"], config)
        tabular = fit_candidate(pack, training, selected["tabular"]["candidate"], config)
        members = predict_members(cnn, pack, valid, config)
        probabilities = {
            "selected_cnn": members.mean(axis=0),
            "selected_tabular": predict_probability(tabular, pack, valid, config),
            "majority": np.full(len(valid), pack.y[training].mean()),
            "previous_integer_parity": pack.previous[valid],
            **{f"cnn_seed_{seed}": members[i] for i, seed in enumerate(config["seeds"])},
        }
        for name, probability in probabilities.items():
            for index, value in zip(valid, probability, strict=True):
                predictions.append({"symbol": pack.symbol, "fold": fold, "workflow": name,
                                    "target_date": str(pack.target_dates[index].date()), "target": int(pack.y[index]),
                                    "probability_odd": float(value)})
        selections.append({
            "fold": fold, "train_start": str(pack.target_dates[training[0]].date()),
            "train_end": str(pack.target_dates[training[-1]].date()),
            "valid_start": str(pack.target_dates[valid[0]].date()), "valid_end": str(pack.target_dates[valid[-1]].date()),
            "cnn": {"candidate": cnn.spec, "retained_channels": cnn.normalizer.retained_columns, **cnn.diagnostics},
            "tabular": {"candidate": tabular.spec, "retained_channels": tabular.normalizer.retained_columns},
            "metrics": {name: metrics(pack.y[valid], probability, config["threshold"]) for name, probability in probabilities.items()},
        })
        print(f"{pack.symbol} outer{fold} complete: CNN={selections[-1]['metrics']['selected_cnn']['accuracy']:.4f}", flush=True)
        if on_fold:
            on_fold(fold, pd.DataFrame(predictions), selections, all_scores)
    frame = pd.DataFrame(predictions)
    summary = [{"symbol": pack.symbol, "workflow": name, **metrics(part.target, part.probability_odd, config["threshold"])}
               for name, part in frame.groupby("workflow", sort=False)]
    selected_rows = frame.loc[frame.workflow == "selected_cnn"]
    comparisons = {}
    for name in ("selected_tabular", "majority", "previous_integer_parity"):
        paired = selected_rows.merge(frame.loc[frame.workflow == name], on=["symbol", "fold", "target_date", "target"],
                                     suffixes=("_cnn", "_baseline"), validate="one_to_one").sort_values("target_date")
        if len(paired) != config["outer_splits"] * config["outer_test_size"]:
            raise ValueError("Incomplete paired outer comparison")
        comparisons[name] = paired_block_interval(paired.target, paired.probability_odd_cnn, paired.probability_odd_baseline, config)
    return {"predictions": frame, "summary": summary, "selections": selections,
            "inner_scores": all_scores, "paired_comparisons": comparisons}
