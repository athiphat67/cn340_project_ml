"""Registered stage-1 experiment; no sealed-Test scoring or live deployment API."""
from __future__ import annotations

import argparse
import copy
import json
import platform
import subprocess
import time
import warnings
from importlib import metadata as package_metadata
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import sklearn
import torch
from sklearn.ensemble import RandomForestClassifier
from sklearn.exceptions import ConvergenceWarning
from sklearn.linear_model import LogisticRegression
from threadpoolctl import threadpool_limits

from ..preopen_cnn.data import read_development, sha256, write_json
from ..preopen_cnn.evaluate import chronological_splits
from ..preopen_cnn.features import summary_features
from ..preopen_cnn.model import (FittedModel, _train_network, device_for, early_stop_split,
                                 network_for, predict_members, predict_probability)
from ..preopen_v3.evaluate import metrics, paired_block_interval
from .audit import context_readiness, pack_quality
from .features import SequenceNormalizer, feature_frame, make_sequences

ROOT = Path(__file__).resolve().parents[3]
CONFIG_PATH = Path(__file__).with_name("config.json")


def load_config(path=CONFIG_PATH):
    overrides = json.loads(Path(path).read_text(encoding="utf-8"))
    config = json.loads((ROOT / overrides["base_config"]).read_text(encoding="utf-8"))
    config.update(overrides)
    if config["target_definition"] != "floor(raw_official_close_in_baht) % 2":
        raise ValueError("Only approved integer-baht parity is supported")
    if (config["deadline_exclusive"] != "08:30:00" or config["timezone"] != "Asia/Bangkok"
            or config["sealed_start"] != "2026-06-12" or config["selection_metric"] != "accuracy"
            or config["threshold"] != .5):
        raise ValueError("Stage1 preserves the approved target/cutoff/sealed boundary/metrics")
    if (min(config["lookbacks"]) < 2 or max(config["lookbacks"]) != 60
            or config["gap_sessions"] < 1 or config["empirical_move_window"] < 2
            or config["empirical_beta_prior"] <= 0 or config["movement_average_window"] < 2):
        raise ValueError("Invalid registered history or chronology settings")
    if not config["seeds"] or len(set(config["seeds"])) != len(config["seeds"]):
        raise ValueError("Distinct prespecified seeds required")
    for names in config["feature_profiles"].values():
        if not 8 <= len(names) <= 12 or len(set(names)) != len(names):
            raise ValueError("Registered profiles must contain 8-12 distinct input channels")
    return config


def source_hashes(config_path):
    paths = [*Path(__file__).parent.glob("*.py"), Path(config_path), ROOT / load_config(config_path)["base_config"],
             ROOT / "requirements.txt", ROOT / "src/task1/requirements_task1.txt"]
    paths.extend((ROOT / "src/task1/preopen_cnn").glob("*.py"))
    paths.extend(ROOT / "src/task1" / name for name in (
        "preopen_v3/data.py", "preopen_v3/features.py", "preopen_v3/models.py",
        "preopen_v3/evaluate.py", "preopen_v3/target.py", "target.py"))
    return {str(path.resolve().relative_to(ROOT)).replace("\\", "/"): sha256(path) for path in paths}


def candidates(config):
    specs = []
    for profile in config["feature_profiles"]:
        for normalization in config["normalizations"]:
            for lookback in config["lookbacks"]:
                value = {**config["architecture"], "kind": "cnn", "profile": profile,
                         "normalization": normalization, "lookback": lookback}
                value["id"] = f"cnn/{profile}/{normalization}/L{lookback}/{value['name']}"
                specs.append(value)
    for profile in config["feature_profiles"]:
        for baseline in config["baselines"]:
            lookback = config["baseline_lookback"]
            specs.append({**baseline, "kind": "tabular", "profile": profile,
                          "normalization": "standard", "lookback": lookback,
                          "id": f"tabular/{profile}/{baseline['name']}/L{lookback}"})
    if len({spec["id"] for spec in specs}) != len(specs):
        raise ValueError("Duplicate candidate IDs")
    return specs


def matched_workflows(specs, config):
    """Fix other factors; these descriptive outer rows never select the winner."""
    reference = config["matched_reference"]
    requests = {**{f"feature/{name}": {**reference, "profile": name} for name in config["feature_profiles"]},
                **{f"normalization/{name}": {**reference, "normalization": name} for name in config["normalizations"]},
                **{f"lookback/{n}": {**reference, "lookback": n} for n in config["lookbacks"]}}
    workflows = {}
    for name, request in requests.items():
        found = [spec for spec in specs if spec["kind"] == "cnn"
                 and all(spec[key] == value for key, value in request.items())]
        if len(found) != 1:
            raise ValueError(f"Matched workflow requires exactly one registered candidate: {name}")
        workflows[name] = found[0]
    return workflows


def fit_candidate(pack, indices, spec, config):
    """Adapt registered channel lists while reusing V1 CNN/optimizer/stopping."""
    indices = np.asarray(indices, dtype=int)
    def preprocessor():
        return SequenceNormalizer(config["feature_profiles"][spec["profile"]], spec["normalization"],
                                  spec["lookback"], config["preprocessing"]["correlation_threshold"])
    if spec["kind"] == "tabular":
        prep = preprocessor().fit(pack, indices)
        params = {key: value for key, value in spec.items()
                  if key not in ("id", "kind", "profile", "normalization", "lookback", "name")}
        if spec["name"] == "logistic":
            estimator = LogisticRegression(random_state=config["seed"], **params)
        elif spec["name"] == "forest":
            estimator = RandomForestClassifier(random_state=config["seed"], n_jobs=1, **params)
        else:
            raise ValueError("Unknown registered tabular control")
        estimator.fit(summary_features(prep.transform(pack, indices)), pack.y[indices])
        return FittedModel(copy.deepcopy(spec), prep, None, estimator, {"training_rows": len(indices)})
    early_train, early_valid = early_stop_split(indices, config)
    early_prep = preprocessor().fit(pack, early_train)
    early_x, early_v = early_prep.transform(pack, early_train), early_prep.transform(pack, early_valid)
    epochs, curves = [], []
    for seed in config["seeds"]:
        _, selected, history = _train_network(early_x, pack.y[early_train], spec, config, seed,
                                              config["training"]["max_epochs"], (early_v, pack.y[early_valid]))
        epochs.append(selected)
        curves.append(history)
    prep = preprocessor().fit(pack, indices)
    x = prep.transform(pack, indices)
    states, losses = [], []
    for seed, selected in zip(config["seeds"], epochs, strict=True):
        state, _, history = _train_network(x, pack.y[indices], spec, config, seed, selected)
        states.append(state)
        losses.append(history[-1]["train_loss"])
    return FittedModel(copy.deepcopy(spec), prep, states, None, {
        "training_rows": len(indices), "early_training_rows": len(early_train), "early_tail_rows": len(early_valid),
        "early_training_end": str(pack.target_dates[early_train[-1]].date()),
        "early_tail_start": str(pack.target_dates[early_valid[0]].date()), "seeds": config["seeds"],
        "selected_epochs": epochs, "parameters_per_network": sum(p.numel() for p in network_for(spec, x.shape[1]).parameters()),
        "early_retained_channels": early_prep.retained_columns, "final_training_losses": losses, "early_curves": curves})


def choose(scores, kind):
    eligible = [row for row in scores if row["failure"] is None and row["candidate"]["kind"] == kind]
    if not eligible:
        raise ValueError(f"No converged {kind} candidate")
    return max(eligible, key=lambda row: (row["accuracy"], row["balanced_accuracy"], -row["order"]))["candidate"]


def select_candidates(pack, indices, specs, config, *, progress=""):
    splits = list(chronological_splits(indices, config, inner=True))
    scores = []
    for order, spec in enumerate(specs):
        start = time.monotonic()
        truth, probabilities, fits, failure = [], [], [], None
        for training, valid in splits:
            with warnings.catch_warnings(record=True) as caught:
                warnings.simplefilter("always", ConvergenceWarning)
                model = fit_candidate(pack, training, spec, config)
            if any(issubclass(w.category, ConvergenceWarning) for w in caught):
                failure = "Nonconverged estimator; excluded from selection"
                break
            truth.extend(pack.y[valid].tolist())
            probabilities.extend(predict_probability(model, pack, valid, config).tolist())
            fits.append({"training_end": str(pack.target_dates[training[-1]].date()),
                         "valid_start": str(pack.target_dates[valid[0]].date()),
                         "valid_end": str(pack.target_dates[valid[-1]].date()),
                         "retained_channels": model.normalizer.retained_columns, **model.diagnostics,
                         "warnings": [f"{w.category.__name__}: {w.message}" for w in caught]})
        record = {"order": order, "candidate": spec, "failure": failure, "fits": fits}
        if failure is None:
            record.update(metrics(truth, probabilities, config["threshold"]))
        scores.append(record)
        print(f"{progress} [{order+1}/{len(specs)}] {spec['id']} inner={record.get('accuracy', float('nan')):.4f} {time.monotonic()-start:.1f}s", flush=True)
    return {kind: choose(scores, kind) for kind in ("cnn", "tabular")}, scores


def diagnostic(model):
    return {"candidate": model.spec, "retained_channels": model.normalizer.retained_columns, **model.diagnostics}


def nested_evaluation(pack, specs, config, output):
    rows, selections = [], []
    fixed = matched_workflows(specs, config)
    for fold, (training, valid) in enumerate(chronological_splits(np.arange(len(pack)), config, inner=False)):
        selected, scores = select_candidates(pack, training, specs, config, progress=f"{pack.symbol} outer{fold}")
        requests = {"selected_cnn": selected["cnn"], "selected_tabular": selected["tabular"], **fixed}
        fitted, probabilities, details = {}, {}, {}
        for name, spec in requests.items():
            if spec["id"] not in fitted:
                fitted[spec["id"]] = fit_candidate(pack, training, spec, config)
            model = fitted[spec["id"]]
            probabilities[name] = predict_probability(model, pack, valid, config)
            details[name] = diagnostic(model)
        members = predict_members(fitted[selected["cnn"]["id"]], pack, valid, config)
        probabilities.update({f"cnn_seed_{seed}": members[i] for i, seed in enumerate(config["seeds"])})
        probabilities.update(majority=np.full(len(valid), pack.y[training].mean()), previous_integer_parity=pack.previous[valid])
        for name, probability in probabilities.items():
            rows.extend({"symbol": pack.symbol, "fold": fold, "workflow": name,
                         "target_date": str(pack.target_dates[index].date()), "target": int(pack.y[index]),
                         "probability_odd": float(value)} for index, value in zip(valid, probability, strict=True))
        selections.append({"fold": fold, "train_end": str(pack.target_dates[training[-1]].date()),
                           "valid_start": str(pack.target_dates[valid[0]].date()), "valid_end": str(pack.target_dates[valid[-1]].date()),
                           "workflows": details,
                           "metrics": {name: metrics(pack.y[valid], prob, config["threshold"]) for name, prob in probabilities.items()}})
        write_json(output / f"{pack.symbol}_outer{fold}_diagnostics.json", {"selection": selections[-1], "inner_scores": scores})
        pd.DataFrame(rows).to_csv(output / f"{pack.symbol}_through_outer{fold}_predictions.csv", index=False)
        print(f"COMPLETE {pack.symbol} outer{fold}: selected CNN={selections[-1]['metrics']['selected_cnn']['accuracy']:.4f}", flush=True)
    frame = pd.DataFrame(rows)
    frame.to_csv(output / f"{pack.symbol}_predictions.csv", index=False)
    summary = [{"symbol": pack.symbol, "workflow": name, **metrics(part.target, part.probability_odd, config["threshold"])}
               for name, part in frame.groupby("workflow", sort=False)]
    return frame, summary, selections


def paired_comparisons(predictions, config):
    base = predictions.loc[predictions.workflow == "selected_cnn"]
    comparisons = {}
    for name in ("selected_tabular", "majority", "previous_integer_parity", "previous_cnn_v1"):
        other = predictions.loc[predictions.workflow == name]
        if other.empty:
            continue
        paired = base.merge(other, on=["symbol", "fold", "target_date", "target"],
                            suffixes=("_cnn", "_baseline"), validate="one_to_one").sort_values("target_date")
        if len(paired) != config["outer_splits"] * config["outer_test_size"]:
            raise ValueError("Incomplete paired chronological comparison")
        comparisons[name] = paired_block_interval(paired.target, paired.probability_odd_cnn, paired.probability_odd_baseline, config)
    return comparisons


def previous_predictions(symbol, current, config):
    """Only previously saved Development OOF predictions, never a Test reader."""
    path = ROOT / config["previous_run"] / f"{symbol}_predictions.csv"
    old_manifest_path = path.parent / "manifest.json"
    old_manifest = json.loads(old_manifest_path.read_text(encoding="utf-8"))
    if (old_manifest["target_definition"] != config["target_definition"]
            or old_manifest["sealed_start"] != config["sealed_start"]
            or old_manifest["deadline_exclusive"] != config["deadline_exclusive"]):
        raise ValueError("Previous CNN comparison has an incompatible contract")
    old = pd.read_csv(path)
    old = old.loc[old.workflow == "selected_cnn"].copy()
    keys = ["symbol", "fold", "target_date", "target"]
    expected = current.loc[current.workflow == "selected_cnn", keys].sort_values(keys).reset_index(drop=True)
    actual = old[keys].sort_values(keys).reset_index(drop=True)
    if not actual.equals(expected) or (pd.to_datetime(old.target_date) >= pd.Timestamp(config["sealed_start"])).any():
        raise ValueError("Previous CNN predictions must match all current outer dates and labels")
    old["workflow"] = "previous_cnn_v1"
    return old, {"predictions_sha256": sha256(path), "manifest_sha256": sha256(old_manifest_path)}


def run(config_path=CONFIG_PATH, output=None):
    config = load_config(config_path)
    output = Path(output or config["output"])
    if output.exists():
        raise FileExistsError(f"Refusing to overwrite experiment: {output}")
    hashes = source_hashes(config_path)
    daily, cleaning = read_development(config)
    frame, catalog = feature_frame(daily, config, sessions=cleaning["session_dates"])
    packs = make_sequences(daily, frame, catalog, config)
    specs = candidates(config)
    fixed = matched_workflows(specs, config)
    context = context_readiness(config)
    quality, signal = {}, {}
    for symbol, pack in packs.items():
        quality[symbol], signal[symbol] = pack_quality(pack, config)
    output.mkdir(parents=True, exist_ok=False)
    # Register the entire grid, fixed ablations and code before fitting anything.
    write_json(output / "experiment_config.json", {**config, "source_hashes": hashes, "registered_candidates": specs,
                                                  "matched_workflows": fixed, "eligible_rows": quality})
    write_json(output / "cleaning_report.json", cleaning)
    write_json(output / "feature_quality.json", quality)
    write_json(output / "training_prefix_diagnostics.json", signal)
    write_json(output / "context_readiness.json", context)
    pd.DataFrame(catalog).to_csv(output / "feature_dictionary.csv", index=False)
    frame.to_parquet(output / "features.parquet", index=False)
    pd.concat([pd.DataFrame({"symbol": s, "target_date": p.target_dates, "target": p.y})
               for s, p in packs.items()], ignore_index=True).to_parquet(output / "eligible_labels.parquet", index=False)
    models, baselines, summaries, symbols, prior_evidence = {}, {}, [], {}, {}
    with threadpool_limits(limits=config["training"]["cpu_threads"]):
        for symbol, pack in packs.items():
            print(f"START {symbol}: {len(pack)} common labels; {len(specs)} candidates; {device_for(config)}", flush=True)
            predictions, summary, selections = nested_evaluation(pack, specs, config, output)
            old, prior_evidence[symbol] = previous_predictions(symbol, predictions, config)
            predictions = pd.concat([predictions, old], ignore_index=True)
            predictions.to_csv(output / f"{symbol}_predictions.csv", index=False)
            summary.append({"symbol": symbol, "workflow": "previous_cnn_v1", **metrics(old.target, old.probability_odd, config["threshold"])})
            summaries.extend(summary)
            # No outer result is passed to this final inner-only selection.
            selected, scores = select_candidates(pack, np.arange(len(pack)), specs, config, progress=f"{symbol} final")
            write_json(output / f"{symbol}_final_inner_scores.json", scores)
            models[symbol] = fit_candidate(pack, np.arange(len(pack)), selected["cnn"], config)
            baselines[symbol] = fit_candidate(pack, np.arange(len(pack)), selected["tabular"], config)
            symbols[symbol] = {"outer_selections": selections, "final_cnn": diagnostic(models[symbol]),
                               "final_tabular": diagnostic(baselines[symbol]),
                               "paired_accuracy_comparisons": paired_comparisons(predictions, config)}
            pd.DataFrame(summaries).to_csv(output / "summary.csv", index=False)
    if hashes != source_hashes(config_path) or context != context_readiness(config):
        raise RuntimeError("Source/config/context evidence changed during the registered run")
    metadata = {
        "release_id": config["release_id"], "status": "EXPLORATORY_STAGE1_RESEARCH_ONLY_NOT_LIVE",
        "target_definition": config["target_definition"], "class_mapping": {"0": "Even", "1": "Odd"},
        "deadline_exclusive": config["deadline_exclusive"], "timezone": config["timezone"],
        "sealed_start": config["sealed_start"], "sealed_rows_materialized_or_scored": False,
        "whole_source_files_hashed": True, "daily_sha256": cleaning["input_sha256"], "source_hashes": hashes,
        "git_head": subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
        "environment": {"python": platform.python_version(), "torch": str(torch.__version__), "sklearn": sklearn.__version__,
                        "numpy": np.__version__, "pandas": pd.__version__, "joblib": joblib.__version__,
                        "device": device_for(config), "cuda_runtime": torch.version.cuda,
                        "gpu": torch.cuda.get_device_name(0) if torch.cuda.is_available() else None,
                        "packages": {dist.metadata["Name"]: dist.version for dist in package_metadata.distributions()}},
        "eligible_rows": quality, "symbols": symbols, "metrics": summaries,
        "previous_run_evidence": prior_evidence, "context_readiness": context,
        "research_decision": "NO_PROMOTION_WITHOUT_INDEPENDENT_VALIDATION",
        "limitations": ["Development reused across research; no independent Test or statistical promotion.",
                        "Daily availability assumed 18:00; no historical publication proof.",
                        "Only registered daily source; no external context is admitted.",
                        "Boundary distances are continuous geometry, not executable-tick distances.",
                        "Empirical scenarios are historical unconditional baht moves, not a calibrated future density.",
                        "Fixed-factor outer ablations are descriptive and do not select the final CNN.",
                        "Input profiles have 8-12 channels before train-only constant/correlation removal.",
                        "Research bundle only: no approved live inference/deployment adapter in stage1."],
    }
    bundle = output / "research_models.joblib"
    joblib.dump({"metadata": metadata, "config": config, "models": models, "baseline_models": baselines, "catalog": catalog}, bundle, compress=3)
    write_json(output / "manifest.json", {**metadata, "bundle_sha256": sha256(bundle)})
    return metadata


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", default=str(CONFIG_PATH))
    parser.add_argument("--output", help="New output directory; never overwrites an experiment")
    args = parser.parse_args()
    run(args.config, args.output)


if __name__ == "__main__":
    main()
