"""Frozen-development refits and descriptive historical-test reporting.

Run with PYTHONPATH=src/task2. This module is deliberately separate from the
development campaigns: it neither modifies their records nor ranks by test.
"""

from __future__ import annotations

import argparse
import copy
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import time

import numpy as np
import pandas as pd
import torch

from cnn_arch.comparison import metrics, write_json
from cnn_arch.data import file_hash, original_history
from next_day_arch.dataset import assemble_next_session_dataset
from next_day_arch.target import NEXT_SESSION_OPEN_CLOSE_TARGET, configured_target
from spectral_v2_arch.runtime import batch_scores, resolve_device, runtime_info
from v3_arch.features import FEATURE_BAR_TIMES
from v3_arch.sample_weight import sample_weight_from_dates


ROOT = Path(__file__).resolve().parent
PROTOCOL = "frozen_development_decisions_then_resolved_development_refit_v1"


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def resolved_partition(prediction_dates, outcome_dates, split) -> tuple[np.ndarray, np.ndarray]:
    """Keep the saved test intact and purge any unresolved development label."""
    prediction = pd.Series(pd.to_datetime(prediction_dates)).reset_index(drop=True)
    outcome = pd.Series(pd.to_datetime(outcome_dates)).reset_index(drop=True)
    split = pd.Series(split).reset_index(drop=True)
    if not (len(prediction) == len(outcome) == len(split)) or prediction.isna().any() or outcome.isna().any():
        raise ValueError("unaligned or missing dates")
    if not prediction.is_monotonic_increasing or not outcome.is_monotonic_increasing:
        raise ValueError("historical rows must be chronological")
    if prediction.duplicated().any() or not prediction.lt(outcome).all():
        raise ValueError("each prediction must precede its unique next-session outcome")
    if set(split.unique()) != {"train", "valid", "test"}:
        raise ValueError("the established three split assignments are required")
    if not split.map({"train": 0, "valid": 1, "test": 2}).is_monotonic_increasing:
        raise ValueError("development must precede a contiguous historical test in train/valid/test order")
    test = np.flatnonzero(split.eq("test"))
    development = np.flatnonzero(split.isin(["train", "valid"]))
    if development[-1] >= test[0] or not np.array_equal(test, np.arange(test[0], len(split))):
        raise ValueError("development must precede a contiguous historical test")
    train = development[outcome.iloc[development].lt(prediction.iloc[test[0]]).to_numpy()]
    if not len(train):
        raise ValueError("no resolved development outcomes before the historical test")
    return train, test


def final_specification(record: dict, family: str, cfg: dict) -> dict:
    """Select only the last fold's inner decision, without inspecting test data."""
    if family not in {"base", "spectral", "paper"}:
        raise ValueError("unsupported CNN family")
    if not record.get("complete") or len(record.get("folds", [])) != 8:
        raise ValueError("a complete eight-fold development record is required")
    if record.get("test_scored", False) or record.get("provenance", {}).get("test_scored", False):
        raise ValueError("CNN decisions must come from development-only records")
    target = record.get("target", record.get("provenance", {}).get("target"))
    if target != NEXT_SESSION_OPEN_CLOSE_TARGET or configured_target(cfg) != target:
        raise ValueError("development record has the wrong target")
    if cfg["ensemble"]["seeds"] != [42, 43, 44] or cfg["training"]["device"] != "cuda":
        raise ValueError("full three-seed CUDA development configuration required")
    folds = record["folds"]
    numbers = [fold.get("number", fold.get("fold")) for fold in folds]
    if numbers != list(range(1, 9)):
        raise ValueError("development folds must be ordered one through eight")
    budget = 20 if family == "paper" else 50
    for fold in folds:
        study = fold if family == "paper" else fold["study"]
        trials = study["trials"]
        if len(trials) != budget or any(trial["state"] != "COMPLETE" for trial in trials):
            raise ValueError("development tuning budget is incomplete")
    last = folds[-1]
    params = last["best_parameters"] if family == "paper" else last["study"]["best_params"]
    epochs = int(last["selected_epochs"])
    if not 1 <= epochs <= cfg["training"]["max_epochs"]:
        raise ValueError("selected epoch count is outside the configured budget")
    spec = {"family": family, "symbol": record["symbol"], "architecture": record["architecture"],
            "representation": (record["architecture"] if family == "paper"
                               else last.get("representation", "return_power")),
            "params": copy.deepcopy(params), "epochs": epochs, "threshold": 0.5,
            "selection_fold": 8, "selection_scope": "last development fold inner validation only",
            "development_mean_ba": record.get("mean_balanced_accuracy", record.get("mean_fold_ba")),
            "configuration": copy.deepcopy(cfg)}
    if family == "paper":
        spec["logreg_selection"] = copy.deepcopy(last["logreg_selection"]["selected"])
    return spec


def collect_jobs(paper_run: str) -> tuple[list[dict], dict]:
    """Freeze all candidate decisions before building any historical-test input."""
    from cnn_arch.config import default_config as base_config
    from spectral_v2_arch.config import default_config as spectral_config
    from cnn_arch.comparison import implementation_hash as base_hash
    from spectral_v2_arch.comparison import implementation_hash as spectral_hash
    from paper_cnn_arch.comparison import implementation_hash as paper_hash
    from v3_arch.config import config_hash

    jobs, sources = [], {}

    def load(path):
        value = read_json(path)
        sources[str(path)] = file_hash(path)
        return value

    def attach(record, family, cfg, name, provenance):
        spec = final_specification(record, family, cfg)
        expected_hash = {"base": base_hash, "spectral": spectral_hash, "paper": paper_hash}[family]()
        if provenance["implementation_hash"] != expected_hash or provenance["config_hash"] != config_hash(cfg):
            raise ValueError("development source/configuration provenance differs")
        if provenance["runtime"]["device"] != "cuda":
            raise ValueError("development training did not use CUDA")
        spec.update(name=name, input_hashes=provenance["input_hashes"],
                    development_implementation_hash=expected_hash)
        jobs.append(spec)

    base_cfg = base_config()
    spectral_cfg = spectral_config()
    for key in ("reports_dir", "artifacts_dir"):
        spectral_cfg["outputs"][key] = str(Path(spectral_cfg["outputs"][key]) / "cuda")
    summary = Path(spectral_cfg["outputs"]["summary_path"])
    spectral_cfg["outputs"]["summary_path"] = str(summary.with_name(f"{summary.stem}_cuda{summary.suffix}"))
    paper_root = ROOT / "paper_cnn_arch/reports/next_session_open_close/cuda" / paper_run
    manifest = load(paper_root / "manifest.json")
    if not manifest.get("complete") or not manifest.get("input_hashes_verified_after_run"):
        raise ValueError("paper CNN full campaign is not verified complete")
    paper_cfg = manifest["configuration"]
    for symbol in base_cfg["data"]["symbols"]:
        for architecture in base_cfg["comparison"]["architectures"]:
            record = load(Path(base_cfg["outputs"]["reports_dir"]) / f"{symbol}_{architecture}.json")
            attach(record, "base", base_cfg, architecture, record["provenance"])
        spectral = load(Path(spectral_cfg["outputs"]["reports_dir"]) / f"{symbol}_comparison.json")
        if not spectral.get("complete") or spectral.get("target") != NEXT_SESSION_OPEN_CLOSE_TARGET:
            raise ValueError("spectral campaign is incomplete or target differs")
        for record in [*spectral["representation_runs"], spectral["selected_residual"], *spectral["architecture_runs"]]:
            # Spectral aggregate records inherit their verified parent's target.
            record = {**record, "target": spectral["target"]}
            name = f"{record['architecture']}_{record['representation']}"
            attach(record, "spectral", spectral_cfg, name, spectral["provenance"])
        for architecture in paper_cfg["comparison"]["architectures"]:
            record = load(paper_root / f"{symbol}_{architecture}.json")
            attach(record, "paper", paper_cfg, architecture, record["provenance"])
    if len({json.dumps(job["input_hashes"], sort_keys=True) for job in jobs}) != 1:
        raise ValueError("development campaigns used different original inputs")
    return jobs, sources


def collect_tabular_jobs(cfg: dict, input_hashes: dict) -> tuple[list[dict], dict]:
    """Keep existing development decisions; refit with the boundary purge."""
    from next_day_arch.comparison import adapter_for
    from v3_arch.config import config_hash

    jobs, sources = [], {}
    for symbol in cfg["data"]["symbols"]:
        for model in ("mlp", "logreg", "histgb"):
            path = Path(cfg["outputs"]["reports_dir"]) / f"comparison_{symbol}_{model}.json"
            record = read_json(path)
            if (record.get("target") != NEXT_SESSION_OPEN_CLOSE_TARGET
                or record["config_hash"] != config_hash(cfg) or len(record["folds"]) != 8):
                raise ValueError("tabular development target/configuration/folds differ")
            adapter = adapter_for(model, cfg, "cuda" if model == "mlp" else "cpu")
            bundle_path = Path(record["development_bundle_path"])
            bundle = adapter.load(bundle_path)
            metadata = bundle["metadata"]
            for key in ("target", "features", "params", "threshold", "seeds"):
                if metadata[key] != record[key]:
                    raise ValueError("tabular development bundle differs from its record")
            if len(bundle["states"]) != len(record["seeds"]):
                raise ValueError("tabular development ensemble is incomplete")
            epochs = None
            if model == "mlp":
                selected = {int(state["epochs_trained"]) for state in bundle["states"]}
                if len(selected) != 1 or any(state["device"] != "cuda" for state in bundle["states"]):
                    raise ValueError("MLP needs matching fixed development epochs and CUDA provenance")
                epochs = selected.pop()
            sources[str(path)] = file_hash(path)
            sources[str(bundle_path)] = file_hash(bundle_path)
            jobs.append({"symbol": symbol, "family": "tabular", "name": model, "architecture": model,
                         "representation": "development_selected_tabular_features", "target": NEXT_SESSION_OPEN_CLOSE_TARGET,
                         "features": record["features"], "params": record["params"], "seeds": record["seeds"],
                         "epochs": epochs, "threshold": record["threshold"],
                         "threshold_policy": "frozen original development threshold; no recalibration or test tuning",
                         "selection_scope": "original train/validation feature, parameter, epoch and threshold decisions",
                         "development_mean_ba": float(np.mean([fold["balanced_accuracy"] for fold in record["folds"]])),
                         "configuration": cfg, "input_hashes": input_hashes})
    return jobs, sources


def spectral_inputs(own: pd.DataFrame, dates, lookback: int, representation: str, cfg: dict) -> np.ndarray:
    """Use existing transforms on each own-stock cutoff-bounded price prefix."""
    from cnn_arch.spectral import spectrogram
    from spectral_v2_arch.representations import transform

    own = own.sort_values("timestamp", kind="stable")
    visible = own.loc[own.timestamp.dt.time.isin(FEATURE_BAR_TIMES)]
    sessions = list(visible.groupby("trade_date", sort=True))
    positions = {pd.Timestamp(date): index for index, (date, _) in enumerate(sessions)}
    values = []
    for date in pd.to_datetime(dates):
        endpoint = positions[pd.Timestamp(date)]
        start = endpoint - int(lookback) + 1
        if start < 1:
            raise ValueError("insufficient cutoff history; no historical row may be dropped")
        chunks = [frame.close.to_numpy(dtype=np.float64) for _, frame in sessions[start:endpoint + 1]]
        if any(len(chunk) != len(FEATURE_BAR_TIMES) for chunk in chunks):
            raise ValueError("incomplete cutoff session")
        prices = np.r_[float(sessions[start - 1][1].close.iloc[-1]), np.concatenate(chunks)]
        values.append(spectrogram(prices, cfg["window"], cfg["hop"]) if representation == "return_power"
                      else transform(prices, representation, cfg))
    return np.stack(values)


def refit_frozen(spec: dict, X_train, y_train, weights, X_test, artifact: Path) -> tuple[np.ndarray, dict]:
    """The fitting boundary accepts training labels only; test truth is absent."""
    cfg, params = spec["configuration"], spec["params"]
    device = resolve_device(cfg)
    if device.type != "cuda":
        raise ValueError("neural historical refits require CUDA")
    artifact.parent.mkdir(parents=True, exist_ok=True)
    family, architecture = spec["family"], spec["architecture"]
    if family == "base":
        from cnn_arch.training import refit_predict, make_model
        from cnn_arch.spectral import SpectralNormalizer
        seed_scores, states, norm, count = refit_predict(architecture, params, cfg, X_train, y_train,
                                                        weights, X_test, spec["epochs"])
        bundle = {"architecture": architecture, "target": NEXT_SESSION_OPEN_CLOSE_TARGET,
                  "params": params, "states": states, "normalizer_mean": norm.mean,
                  "normalizer_std": norm.std, "epochs": spec["epochs"], "seeds": cfg["ensemble"]["seeds"]}
        torch.save(bundle, artifact)
        saved = torch.load(artifact, map_location="cpu", weights_only=False)
        normalizer = SpectralNormalizer(cfg["preprocessing"]["std_floor"])
        normalizer.mean, normalizer.std = saved["normalizer_mean"], saved["normalizer_std"]
        normalized = normalizer.transform(X_test)
        restored = []
        for seed, state in zip(saved["seeds"], saved["states"]):
            model = make_model(architecture, saved["params"], seed).to(device)
            model.load_state_dict(state)
            restored.append(batch_scores(model, normalized, device, cfg["training"]["inference_batch_size"]))
        restored = np.mean(restored, axis=0)
    elif family == "spectral":
        from spectral_v2_arch.training import refit_predict, predict_bundle
        seed_scores, bundle, count = refit_predict(architecture, params, cfg, X_train, y_train,
                                                   weights, X_test, spec["epochs"])
        torch.save(bundle, artifact)
        restored = predict_bundle(str(artifact), X_test, "cuda")
    elif family == "paper":
        from paper_cnn_arch.preprocessing import ImagePreprocessor
        from paper_cnn_arch.training import fit_model, cpu_state
        from paper_cnn_arch.predict import predict_bundle
        prep = ImagePreprocessor(architecture, cfg).fit(X_train, y_train)
        train, test = prep.transform(X_train), prep.transform(X_test)
        states, seed_scores = [], []
        for seed in cfg["ensemble"]["seeds"]:
            model, trace = fit_model(architecture, cfg, params, train, y_train, seed, spec["epochs"])
            seed_scores.append(batch_scores(model, test, device, cfg["training"]["inference_batch_size"]))
            states.append(cpu_state(model))
        count = trace["parameters"]
        bundle = {"architecture": architecture, "target": NEXT_SESSION_OPEN_CLOSE_TARGET,
                  "configuration": cfg, "preprocessing": prep.state(), "states": states,
                  "input_shape": list(train.shape[1:]), "lookback": params.get("lookback"),
                  "parameters": params, "selected_epochs": spec["epochs"], "seeds": cfg["ensemble"]["seeds"]}
        torch.save(bundle, artifact)
        restored = predict_bundle(artifact, X_test, "cuda")
    else:
        raise ValueError("unsupported CNN family")
    prediction = np.mean(seed_scores, axis=0)
    np.testing.assert_allclose(prediction, restored, atol=1e-7, rtol=1e-6)
    if not np.isfinite(prediction).all() or ((prediction < 0) | (prediction > 1)).any():
        raise ValueError("invalid historical scores")
    bundle.update(frozen_specification=spec, protocol=PROTOCOL, threshold=0.5,
                  training_device="cuda", prediction_scope="fixed development refit for historical test; no test fitting")
    torch.save(bundle, artifact)
    return prediction, {"parameters": count, "restoration_verified": True,
                        "maximum_restore_difference": float(np.max(np.abs(prediction - restored))),
                        "artifact": str(artifact), "artifact_sha256": file_hash(artifact)}


def refit_tabular(spec: dict, X_train, y_train, weights, X_test, artifact: Path) -> tuple[np.ndarray, dict]:
    """Refit frozen tabular specifications without any historical-test label."""
    from next_day_arch.comparison import adapter_for

    adapter = adapter_for(spec["name"], spec["configuration"], "cuda" if spec["name"] == "mlp" else "cpu")
    states = [adapter.fit_full(X_train, y_train, weights, spec["params"], seed, epochs=spec["epochs"])
              for seed in spec["seeds"]]
    scores = np.mean([adapter.predict_proba(state, X_test) for state in states], axis=0)
    artifact = artifact.with_suffix(".joblib")
    adapter.save(states, {"target": NEXT_SESSION_OPEN_CLOSE_TARGET, "frozen_specification": spec,
                         "protocol": PROTOCOL, "threshold": spec["threshold"],
                         "prediction_scope": "resolved development refit; no test fitting"}, artifact)
    saved = adapter.load(artifact)
    restored = np.mean([adapter.predict_proba(state, X_test) for state in saved["states"]], axis=0)
    np.testing.assert_allclose(scores, restored, atol=1e-7, rtol=1e-6)
    if not np.isfinite(scores).all() or ((scores < 0) | (scores > 1)).any():
        raise ValueError("invalid tabular historical scores")
    return scores, {"restoration_verified": True,
                    "maximum_restore_difference": float(np.max(np.abs(scores - restored))),
                    "artifact": str(artifact), "artifact_sha256": file_hash(artifact)}


def score_job(spec: dict, combined: pd.DataFrame, data, train, test, output: Path, frozen_hash: str) -> dict:
    cfg = spec["configuration"]
    own = combined.loc[combined.symbol.eq(spec["symbol"])]
    all_indices = np.r_[train, test]
    n_train = len(train)
    dates = data.prediction_date.iloc[all_indices]
    paper_raw = None
    if spec["family"] == "tabular":
        values = data.X.iloc[all_indices].loc[:, spec["features"]].to_numpy(dtype=np.float64)
    elif spec["family"] == "paper":
        from paper_cnn_arch.data import raw_inputs
        paper_raw, _, previous = raw_inputs(own, dates, cfg)
        values = paper_raw[spec["architecture"]]
        if spec["architecture"] == "jia":
            values = values[spec["params"]["lookback"]]
    else:
        values = spectral_inputs(own, dates, spec["params"]["lookback"], spec["representation"], cfg["representation"])
    weight = sample_weight_from_dates(data.target_return.iloc[train].reset_index(drop=True),
                                     data.outcome_date.iloc[train].reset_index(drop=True),
                                     cfg.get("preprocessing", {}).get("sample_weight_lambda", 0.01)).to_numpy(np.float32)
    name = f"{spec['symbol']}_{spec['family']}_{spec['name']}"
    y_train = data.target.iloc[train].to_numpy(int)
    neural = spec["family"] != "tabular" or spec["name"] == "mlp"
    device_name = "cuda" if neural else "cpu"
    print(f"Historical refit {name}: {len(train)} development rows, frozen settings, {device_name}", flush=True)
    fit = refit_tabular if spec["family"] == "tabular" else refit_frozen
    prediction, info = fit(spec, values[:n_train], y_train, weight, values[n_train:], output / "artifacts" / f"{name}.pt")
    # Test truth first enters evaluation here, after the final model is fixed.
    truth = data.target.iloc[test].to_numpy(int)
    from v3_arch.evaluate import evaluate
    test_metrics = (evaluate(truth, prediction, threshold=spec["threshold"])
                    if spec["family"] == "tabular" else metrics(truth, prediction))
    majority = int(np.sum(y_train) > len(y_train) / 2)
    baselines = {"development_majority": metrics(truth, np.full(len(test), majority))}
    extra_scores = {}
    if paper_raw is not None:
        from paper_cnn_arch.preprocessing import ImagePreprocessor
        from paper_cnn_arch.comparison import _logreg
        selected = spec["logreg_selection"]
        log_raw = paper_raw[spec["architecture"]]
        if spec["architecture"] == "jia":
            log_raw = log_raw[selected["lookback"]]
        prep = ImagePreprocessor(spec["architecture"], cfg).fit(log_raw[:n_train], y_train)
        log_scores, log_info = _logreg(prep.transform(log_raw[:n_train]), y_train,
                                     prep.transform(log_raw[n_train:]), cfg, selected["C"])
        extra_scores = {"same_input_logreg_score": log_scores, "previous_direction": previous[n_train:]}
        baselines.update(same_input_logreg=metrics(truth, log_scores), previous_direction=metrics(truth, previous[n_train:]))
        baselines["same_input_logreg_fit"] = log_info
    frame = pd.DataFrame({"prediction_date": data.prediction_date.iloc[test].to_numpy(),
                          "outcome_date": data.outcome_date.iloc[test].to_numpy(), "truth": truth,
                          "score_up": prediction, "predicted_up": (prediction >= spec["threshold"]).astype(int), **extra_scores})
    csv_path = output / f"{name}_predictions.csv"
    frame.to_csv(csv_path, index=False)
    result = {"symbol": spec["symbol"], "family": spec["family"], "name": spec["name"],
              "architecture": spec["architecture"], "representation": spec["representation"],
              "target": NEXT_SESSION_OPEN_CLOSE_TARGET, "protocol": PROTOCOL, "threshold": spec["threshold"],
              "frozen_manifest_sha256": frozen_hash, "development_mean_ba": spec["development_mean_ba"],
              "n_train": len(train), "n_test": len(test),
              "train_prediction_start": str(data.prediction_date.iloc[train[0]].date()),
              "train_prediction_end": str(data.prediction_date.iloc[train[-1]].date()),
              "train_outcome_start": str(data.outcome_date.iloc[train[0]].date()),
              "train_outcome_end": str(data.outcome_date.iloc[train].max().date()),
              "test_prediction_start": str(data.prediction_date.iloc[test[0]].date()),
              "test_outcome_start": str(data.outcome_date.iloc[test[0]].date()),
              "test_outcome_end": str(data.outcome_date.iloc[test[-1]].date()),
              "test_metrics": test_metrics, "baselines": baselines,
              "runtime": (runtime_info(cfg) if spec["family"] != "tabular" else
                          {"device": device_name, "algorithm": spec["name"], "torch": torch.__version__,
                           "gpu_name": torch.cuda.get_device_name(0) if neural else None}),
              "input_hashes": spec["input_hashes"],
              "predictions": str(csv_path), "predictions_sha256": file_hash(csv_path),
              "test_scored": True, "eligible_for_live_orders": False,
              "historical_test_previously_exposed": True, **info}
    write_json(output / f"{name}.json", result)
    return result


def report(results: list[dict], output: Path) -> None:
    lines = ["# Corrected next-session target: historical test", "",
             "Up(d) = close(d+1) > open(d+1), where d+1 is the next trading session.", "",
             f"Scored candidates: {len(results)}. Full completion is confirmed only by `verification.json`.", "",
             "All CNN settings and epochs were frozen from the last development fold's inner validation. "
             "Refits use only development outcomes strictly before the first test prediction; "
             "preprocessing is fitted on that same prefix. CNN thresholds are fixed at 0.5. "
             "Tabular candidates retain their original development-selected features, settings, epochs and numerical thresholds, "
             "then refit using the same resolved-development boundary purge. "
             "These previously exposed historical periods are descriptive. No winner is selected using test scores.", "",
             "| Stock | Workflow | Model | Development mean BA | Test BA | Accuracy | F1 Up | Test rows |",
             "|---|---|---|---:|---:|---:|---:|---:|"]
    rows = []
    for result in results:
        m = result["test_metrics"]
        rows.append({"symbol": result["symbol"], "workflow": result["family"], "model": result["name"],
                     "development_mean_ba": result["development_mean_ba"], "test_ba": m["balanced_accuracy"],
                     "test_accuracy": m["accuracy"], "test_f1_up": m["f1_up"], "n_test": m["n_samples"]})
        lines.append(f"| {result['symbol']} | {result['family']} | {result['name']} | "
                     f"{result['development_mean_ba']:.4f} | {m['balanced_accuracy']:.4f} | "
                     f"{m['accuracy']:.4f} | {m['f1_up']:.4f} | {m['n_samples']} |")
    pd.DataFrame(rows).to_csv(output / "RESULTS.csv", index=False)
    (output / "RESULTS.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def evaluate_campaign(output: Path, paper_run: str) -> list[dict]:
    from cnn_arch.config import default_config
    from v3_arch.config import load_config

    torch.set_num_threads(1)
    resolve_device({"training": {"device": "cuda"}})
    jobs, sources = collect_jobs(paper_run)
    reference_cfg = load_config(default_config()["reference_config_path"])
    tabular_jobs, tabular_sources = collect_tabular_jobs(reference_cfg, jobs[0]["input_hashes"])
    jobs.extend(tabular_jobs)
    sources.update(tabular_sources)
    plan = {"protocol": PROTOCOL, "target": NEXT_SESSION_OPEN_CLOSE_TARGET,
            "evaluator_sha256": file_hash(__file__), "source_records": sources, "jobs": jobs}
    output.mkdir(parents=True, exist_ok=True)
    frozen_path = output / "frozen_development_decisions.json"
    if frozen_path.exists():
        if read_json(frozen_path) != plan:
            raise ValueError("frozen decisions/source changed; refusing to overwrite historical evaluation")
    else:
        write_json(frozen_path, plan)
    frozen_hash = file_hash(frozen_path)
    combined, hashes = original_history(default_config())
    if hashes != jobs[0]["input_hashes"]:
        raise ValueError("original inputs differ from the frozen development campaigns")
    results = []
    for symbol in reference_cfg["data"]["symbols"]:
        data = assemble_next_session_dataset(combined, symbol, reference_cfg["preprocessing"]["sample_weight_lambda"],
                                             target_name=NEXT_SESSION_OPEN_CLOSE_TARGET)
        train, test = resolved_partition(data.prediction_date, data.outcome_date, data.split)
        for spec in (job for job in jobs if job["symbol"] == symbol):
            path = output / f"{symbol}_{spec['family']}_{spec['name']}.json"
            if path.exists():
                result = read_json(path)
                if (result["frozen_manifest_sha256"] != frozen_hash or not result["restoration_verified"]
                    or file_hash(result["artifact"]) != result["artifact_sha256"]
                    or file_hash(result["predictions"]) != result["predictions_sha256"]):
                    raise ValueError("cached historical result provenance differs")
            else:
                result = score_job(spec, combined, data, train, test, output, frozen_hash)
            results.append(result)
            report(results, output)
    if original_history(default_config())[1] != hashes or any(file_hash(path) != value for path, value in sources.items()):
        raise ValueError("original input or frozen development records changed during historical evaluation")
    if file_hash(__file__) != plan["evaluator_sha256"]:
        raise ValueError("historical evaluator source changed during execution")
    report(results, output)
    write_json(output / "verification.json", {"complete": True, "protocol": PROTOCOL,
        "target": NEXT_SESSION_OPEN_CLOSE_TARGET, "cnn_models_scored": len(jobs) - len(tabular_jobs),
        "tabular_models_refitted_and_scored": len(tabular_jobs), "input_hashes_verified": hashes,
        "all_restoration_verified": all(r["restoration_verified"] for r in results),
        "frozen_manifest_sha256": frozen_hash, "finished_utc": datetime.now(timezone.utc).isoformat()})
    return results


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--paper-run", default="full-corrected-target-20261017")
    parser.add_argument("--output", type=Path, default=ROOT / "next_day_arch/reports/next_session_open_close/historical_test")
    parser.add_argument("--campaign-status", type=Path)
    args = parser.parse_args(argv)
    status_path = args.output / "scoring_status.json"
    args.output.mkdir(parents=True, exist_ok=True)
    def status(state, **extra):
        write_json(status_path, {"status": state, "target": NEXT_SESSION_OPEN_CLOSE_TARGET,
                                "updated_utc": datetime.now(timezone.utc).isoformat(), **extra})
    try:
        if args.campaign_status:
            status("waiting_for_full_training", campaign_status=str(args.campaign_status))
            while True:
                campaign = read_json(args.campaign_status)
                if campaign["status"] == "failed":
                    raise RuntimeError(f"training campaign failed: {campaign.get('error')}")
                if campaign["status"] == "training_complete":
                    break
                time.sleep(30)
        status("running")
        results = evaluate_campaign(args.output, args.paper_run)
        status("complete", models=len(results), results=str(args.output / "RESULTS.md"))
    except BaseException as error:
        status("failed", error=str(error))
        raise


if __name__ == "__main__":
    main()
