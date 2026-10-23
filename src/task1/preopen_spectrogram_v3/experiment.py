"""Frozen four-candidate, nested chronological CNN readout/resolution study."""
from __future__ import annotations

import argparse
import json
import subprocess
import time
import warnings
from datetime import datetime, timezone
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from threadpoolctl import threadpool_limits

from ..preopen_cnn.data import sha256
from ..preopen_cnn.evaluate import chronological_splits
from ..preopen_spectrogram.audit import quality_report
from ..preopen_spectrogram.experiment import training_indices
from ..preopen_spectrogram.features import build_packs, load_daily
from ..preopen_spectrogram_v2.experiment import (checkpoint, environment,
                                               load_config as base_config,
                                               source_hashes as base_hashes)
from ..preopen_v3.evaluate import metrics
from .training import fit_candidate, predict_members, predict_probability

ROOT = Path(__file__).resolve().parents[3]
CONFIG_PATH = Path(__file__).with_name("config.json")


def load_config(path=CONFIG_PATH):
    overrides = json.loads(Path(path).read_text(encoding="utf-8"))
    config = base_config(ROOT/overrides["base_config"])
    config.update(overrides)
    config["config_path"] = str(Path(path).resolve())
    config["feature_profiles"] = {"price10": config["feature_profiles"]["price10"]}
    config["histories"] = {"extended": config["histories"]["extended"]}
    if (config["fixed_history"] != "extended" or config["fixed_profile"] != "price10"
            or config["fixed_normalization"] != "standard" or config["fixed_image_mode"] != "combined"
            or config["fixed_window"] != "hann" or config["frequency_bands"] != 3
            or config["readouts"] != ["original", "frequency_bands"]
            or config["resolutions"] != [{"n_fft": 16, "hop": 4}, {"n_fft": 8, "hop": 2}]):
        raise ValueError("Unapproved controlled experiment")
    return config


def candidates(config):
    result = []
    # Frozen order: incumbent N16/original wins exact metric ties.
    for readout in config["readouts"]:
        for resolution in config["resolutions"]:
            result.append({**config["architecture"], **resolution,
                           "id": f"N{resolution['n_fft']}_{readout}", "readout": readout,
                           "frequency_bands": config["frequency_bands"], "representation": "spectrogram",
                           "history": config["fixed_history"], "profile": config["fixed_profile"],
                           "columns": config["feature_profiles"][config["fixed_profile"]],
                           "normalization": config["fixed_normalization"], "lookback": 60,
                           "image_mode": config["fixed_image_mode"], "window": config["fixed_window"]})
    return result


def source_hashes(config):
    hashes = base_hashes(config)
    paths = [*Path(__file__).parent.glob("*.py"),
             * (ROOT/"tests/task1/preopen_spectrogram_v3").glob("test_*.py"),
             ROOT/"src/task1/preopen_spectrogram_v2/config.json"]
    for item in config["previous_runs"].values():
        paths.extend(ROOT/item["path"]/name for name in ("manifest.json", "predictions.csv"))
    hashes.update({p.resolve().relative_to(ROOT).as_posix(): sha256(p) for p in paths})
    return hashes


def rank(row):
    return row["accuracy"], row["balanced_accuracy"], -row["order"]


def select(pack, indices, specs, config, path, progress):
    """Only INNER scores can select the winner; no outer feedback is accessible."""
    path = Path(path)
    end = str(pack.target_dates[indices[-1]].date())
    rows = []
    if path.exists():
        saved = json.loads(path.read_text(encoding="utf-8"))
        if saved["training_end"] != end:
            raise ValueError("Cached training prefix differs")
        rows = saved["scores"]
        if len(rows) > len(specs) or any(r["candidate"] != specs[i] or r["order"] != i for i, r in enumerate(rows)):
            raise ValueError("Cached candidate order differs")
    for order, spec in enumerate(specs):
        if order < len(rows):
            continue
        start = time.monotonic()
        predictions, fits = [], []
        for train, valid in chronological_splits(indices, config, inner=True):
            with warnings.catch_warnings(record=True) as caught:
                warnings.simplefilter("always")
                fitted = fit_candidate(pack, train, spec, config)
            probability = predict_probability(fitted, pack, valid, config)
            predictions.extend({"target_date": str(pack.target_dates[i].date()), "target": int(pack.y[i]),
                                "probability_odd": float(p)} for i, p in zip(valid, probability, strict=True))
            fits.append({**fitted.diagnostics, "valid_start": str(pack.target_dates[valid[0]].date()),
                         "valid_end": str(pack.target_dates[valid[-1]].date()),
                         "warnings": [f"{w.category.__name__}: {w.message}" for w in caught]})
        rows.append({"candidate": spec, "order": order, "fits": fits, "inner_predictions": predictions,
                     **metrics([r["target"] for r in predictions], [r["probability_odd"] for r in predictions], config["threshold"])})
        checkpoint(path, {"training_end": end, "scores": rows})
        print(f"{progress} {spec['id']} inner={rows[-1]['accuracy']:.4f} {time.monotonic()-start:.1f}s", flush=True)
    return max(rows, key=rank)["candidate"], rows


def evaluate_symbol(pack, specs, config, output, resume):
    predictions, selections = [], []
    for fold, (train, valid) in enumerate(chronological_splits(np.arange(len(pack)), config, inner=False)):
        path = output/f"{pack.symbol}_outer{fold}_done.json"
        if resume and path.exists():
            document = json.loads(path.read_text(encoding="utf-8"))
            predictions.extend(document["predictions"])
            selections.append(document["selection"])
            print(f"REUSE {pack.symbol} outer{fold}", flush=True)
            continue
        chosen, _ = select(pack, train, specs, config, output/f"{pack.symbol}_outer{fold}_search.json",
                           f"{pack.symbol} outer{fold}")
        probabilities, details = {}, {}
        for spec in specs:
            fitted = fit_candidate(pack, train, spec, config)
            members = predict_members(fitted, pack, valid, config)
            probabilities[spec["id"]] = members.mean(axis=0)
            details[spec["id"]] = {"candidate": spec, **fitted.diagnostics}
            if spec == chosen:
                probabilities["selected"] = members.mean(axis=0)
                probabilities.update({f"selected_seed_{seed}": members[i] for i, seed in enumerate(config["seeds"])})
        probabilities["majority_extended"] = np.full(len(valid), pack.y[train].mean())
        probabilities["previous_integer_parity"] = pack.previous[valid]
        block = [{"symbol": pack.symbol, "fold": fold, "workflow": name,
                  "target_date": str(pack.target_dates[i].date()), "target": int(pack.y[i]), "probability_odd": float(p)}
                 for name, values in probabilities.items() for i, p in zip(valid, values, strict=True)]
        record = {"fold": fold, "training_end": str(pack.target_dates[train[-1]].date()),
                  "valid_start": str(pack.target_dates[valid[0]].date()), "valid_end": str(pack.target_dates[valid[-1]].date()),
                  "selected": chosen, "workflows": details}
        checkpoint(path, {"selection": record, "predictions": block})
        predictions.extend(block)
        selections.append(record)
        print(f"COMPLETE {pack.symbol} outer{fold}; outer scoring deferred", flush=True)
    return predictions, selections


def run(config_path=CONFIG_PATH, output=None, resume=False):
    from .audit import comparisons, intraday_inventory, previous_predictions, verify_artifacts
    config = load_config(config_path)
    output = Path(output or ROOT/config["output"])
    hashes, env = source_hashes(config), environment()
    specs = candidates(config)
    if output.exists():
        if not resume:
            raise FileExistsError("Refusing to overwrite experiment")
        registration = json.loads((output/"registration.json").read_text(encoding="utf-8"))
        if registration["config"] != config or registration["source_hashes"] != hashes or registration["environment"] != env:
            raise ValueError("Resume requires identical source/config/environment")
        if (output/"verification.json").exists():
            raise FileExistsError("Completed experiment must not be overwritten")
    else:
        if resume:
            raise FileNotFoundError("No experiment to resume")
        output.mkdir(parents=True, exist_ok=False)
        checkpoint(output/"registration.json", {"config": config, "source_hashes": hashes, "environment": env,
                   "candidates": specs, "created_at_utc": datetime.now(timezone.utc).isoformat(),
                   "selection_rule": "inner accuracy, balanced accuracy, frozen order",
                   "outer_scores_used_as_feedback": False})
    daily, cleaning = load_daily(config)
    packs, _, catalog = build_packs(daily, config, sessions=cleaning["session_dates"])
    quality = quality_report(packs, config)
    checkpoint(output/"cleaning_report.json", cleaning)
    checkpoint(output/"feature_quality.json", quality)
    pd.DataFrame(catalog).to_csv(output/"feature_dictionary.csv", index=False)
    checkpoint(output/"intraday_inventory.json", intraday_inventory(config))
    predictions, symbols, models = [], {}, {}
    with threadpool_limits(limits=config["training"]["cpu_threads"]):
        for symbol in config["symbols"]:
            pack = packs["extended"][symbol]
            print(f"START {symbol}: four fixed candidates; {len(pack)} eligible dates", flush=True)
            rows, selections = evaluate_symbol(pack, specs, config, output, resume)
            predictions.extend(rows)
            indices = np.arange(len(pack))
            chosen, scores = select(pack, indices, specs, config, output/f"{symbol}_final_search.json", f"{symbol} final")
            models[symbol] = fit_candidate(pack, indices, chosen, config)
            symbols[symbol] = {"outer_selections": selections, "final_candidate": chosen,
                               "final_inner_accuracy": max(scores, key=rank)["accuracy"],
                               "final_diagnostics": models[symbol].diagnostics}
    # No saved old OOF feedback is read until every selection and refit finishes.
    frame = pd.DataFrame(predictions)
    old, evidence = previous_predictions(frame, config)
    frame = pd.concat([frame, old], ignore_index=True)
    summary = [{"symbol": s, "workflow": w, **metrics(g.target, g.probability_odd, config["threshold"])}
               for (s, w), g in frame.groupby(["symbol", "workflow"], sort=False)]
    for symbol in config["symbols"]:
        symbols[symbol]["paired_comparisons"] = comparisons(frame.loc[frame.symbol.eq(symbol)], config)
    if hashes != source_hashes(config):
        raise RuntimeError("Registered sources changed during training")
    frame.to_csv(output/"predictions.csv", index=False)
    pd.DataFrame(summary).to_csv(output/"summary.csv", index=False)
    metadata = {"release_id": config["release_id"], "status": "EXPLORATORY_CONTROLLED_READOUT_CNN_NOT_LIVE",
                "research_decision": "NO_PROMOTION_WITHOUT_INDEPENDENT_VALIDATION", "source_hashes": hashes,
                "environment": env, "git_head": subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
                **{k: config[k] for k in ("target_definition", "deadline_exclusive", "timezone", "sealed_start", "goal_accuracy", "daily_sha256")},
                "outer_scores_used_as_feedback": False, "test_prices_loaded_or_scored_by_this_experiment": False,
                "whole_source_file_hashed": True, "eligible_rows": quality, "symbols": symbols, "metrics": summary,
                "previous_run_evidence": evidence,
                "development_goal_met": {s: next(r["accuracy"] for r in summary if r["symbol"] == s and r["workflow"] == "selected") >= config["goal_accuracy"] for s in config["symbols"]},
                "limitations": ["Repeated Development evaluation is not an independent Test.",
                                "Daily availability assumes prior EOD18:00; publication timing is not proven.",
                                "Pre2021 calendar is provider-inferred; corporate actions not independently verified.",
                                "Earlier audit saw sealed-period legacy metadata; it did not drive this experiment.",
                                "Three overlapping adaptive frequency bands are not a complete position-preserving readout.",
                                "Band readout has 32 more weights at width8; this is not a parameter-matched causal experiment.",
                                "No intraday/external/volume admission, raw bypass, threshold tuning or seed selection."]}
    joblib.dump({"metadata": metadata, "config": config, "models": models, "catalog": catalog}, output/"research_models.joblib", compress=3)
    checkpoint(output/"manifest.json", {**metadata, "bundle_sha256": sha256(output/"research_models.joblib")})
    verify_artifacts(output, packs, config)
    print("COMPLETE ALL: deferred scoring and verification finished", flush=True)
    return metadata


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", default=str(CONFIG_PATH))
    parser.add_argument("--output")
    parser.add_argument("--resume", action="store_true")
    args = parser.parse_args()
    run(args.config, args.output, args.resume)


if __name__ == "__main__":
    main()
