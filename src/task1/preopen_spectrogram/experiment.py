"""Frozen, nested chronological comparison of price sequences and spectrograms."""
from __future__ import annotations

import argparse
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
from threadpoolctl import threadpool_limits

from ..preopen_cnn.data import sha256, write_json
from ..preopen_cnn.evaluate import chronological_splits
from ..preopen_cnn.model import device_for
from ..preopen_cnn_v2.experiment import load_config as base_config
from ..preopen_v3.evaluate import metrics
from .audit import illustrate, paired_comparisons, quality_report, verify_artifacts
from .features import build_packs, load_daily
from .model import fit_candidate, predict_members, predict_probability

ROOT = Path(__file__).resolve().parents[3]
CONFIG_PATH = Path(__file__).with_name("config.json")


def load_config(path=CONFIG_PATH):
    overrides = json.loads(Path(path).read_text(encoding="utf-8"))
    config = base_config(ROOT / overrides["base_config"])
    config.update(overrides)
    config["config_path"] = str(Path(path).resolve())
    config["daily_path"] = str((ROOT / config["daily_path"]).resolve())
    if config["histories"] != {"recent": "2021-01-04", "extended": "2016-08-25"}:
        raise ValueError("Unapproved history definition")
    if (config["lookbacks"] != [60] or config["normalizations"] != ["standard", "robust"]
            or config["source_seam"] != "2021-01-01" or config["sources"] != ["yahoo_chart", "setsmart_eod"]):
        raise ValueError("Unapproved data/preprocessing contract")
    allowed = {"position_mod2_sin", "position_mod2_cos", "atr_baht_20", "previous_move_baht",
               "previous_close_location", "momentum5_atr20", "mean_abs_move20_baht", "previous_range_baht",
               "boundary_up_atr20", "boundary_down_atr20", "tick_size_baht", "empirical_odd_probability60"}
    previous = []
    for size in (8, 10, 12):
        names = config["feature_profiles"][f"price{size}"]
        if len(names) != size or len(set(names)) != size or not set(names).issubset(allowed) or names[:len(previous)] != previous:
            raise ValueError("Expected nested, distinct price-only 8/10/12 channels")
        previous = names
    if (config["spectrograms"] != [{"n_fft": 16, "hop": 4}, {"n_fft": 32, "hop": 8}]
            or config["spectral_std_floor"] <= 0):
        raise ValueError("Unapproved STFT grid")
    return config


def source_hashes(config):
    paths = [*Path(__file__).parent.glob("*.py"), Path(config["config_path"]),
             ROOT / "src/task1/preopen_cnn_v2/config.json", ROOT / "src/task1/preopen_cnn/config.json",
             ROOT / "requirements.txt", ROOT / "src/task1/requirements_task1.txt", ROOT / "src/task1/target.py"]
    for directory in ("preopen_cnn", "preopen_cnn_v2"):
        paths.extend((ROOT / "src/task1" / directory).glob("*.py"))
    paths.extend(ROOT / "src/task1/preopen_v3" / f"{name}.py" for name in ("data", "features", "models", "target", "evaluate"))
    return {str(p.resolve().relative_to(ROOT)).replace("\\", "/"): sha256(p) for p in paths}


def candidates(config):
    specs = []
    for history in config["histories"]:
        for profile in config["feature_profiles"]:
            for normalization in config["normalizations"]:
                common = {**config["architecture"], "history": history, "profile": profile,
                          "normalization": normalization, "lookback": 60}
                for transform in [None, *config["spectrograms"]]:
                    representation = "sequence" if transform is None else "spectrogram"
                    spec = {**common, "representation": representation, **(transform or {})}
                    suffix = "" if transform is None else f"/N{transform['n_fft']}/H{transform['hop']}"
                    spec["id"] = f"{representation}/{history}/{profile}/{normalization}/L60{suffix}"
                    specs.append(spec)
    if len({spec["id"] for spec in specs}) != len(specs):
        raise ValueError("Duplicate registered candidate")
    return specs


def groups(config):
    result = {f"selected_{r}": {"representation": r} for r in ("sequence", "spectrogram")}
    result.update({f"{r}_{h}": {"representation": r, "history": h}
                   for r in ("sequence", "spectrogram") for h in config["histories"]})
    return result


def choose(scores, request):
    permitted = [row for row in scores if all(row["candidate"][k] == v for k, v in request.items())]
    if not permitted:
        raise ValueError("Empty registered selection group")
    return max(permitted, key=lambda row: (row["accuracy"], row["balanced_accuracy"], -row["order"]))["candidate"]


def training_indices(pack, end):
    return np.flatnonzero(pack.target_dates <= end)


def select_candidates(stocks, end, specs, config, progress):
    scores, expected_dates = [], None
    for order, spec in enumerate(specs):
        started = time.monotonic()
        pack = stocks[spec["history"]]
        indices = training_indices(pack, end)
        splits = list(chronological_splits(indices, config, inner=True))
        dates = [list(pack.target_dates[v].astype(str)) for _, v in splits]
        if expected_dates is not None and dates != expected_dates:
            raise ValueError("History candidates must use identical inner scoring dates")
        expected_dates = dates
        truth, probability, fits = [], [], []
        for training, valid in splits:
            with warnings.catch_warnings(record=True) as caught:
                warnings.simplefilter("always")
                model = fit_candidate(pack, training, spec, config)
            truth.extend(pack.y[valid].tolist())
            probability.extend(predict_probability(model, pack, valid, config).tolist())
            fits.append({**model.diagnostics, "valid_start": str(pack.target_dates[valid[0]].date()),
                         "valid_end": str(pack.target_dates[valid[-1]].date()),
                         "warnings": [f"{w.category.__name__}: {w.message}" for w in caught]})
        score = {"order": order, "candidate": spec, "fits": fits,
                 **metrics(truth, probability, config["threshold"])}
        scores.append(score)
        print(f"{progress} [{order+1}/{len(specs)}] {spec['id']} inner={score['accuracy']:.4f} {time.monotonic()-started:.1f}s", flush=True)
    return {name: choose(scores, request) for name, request in groups(config).items()}, scores


def fixed_workflows(specs, config):
    reference = config["matched_reference"]
    result = {}
    for h in config["histories"]:
        for r in ("sequence", "spectrogram"):
            found = [s for s in specs if s["history"] == h and s["representation"] == r
                     and s["profile"] == reference["profile"] and s["normalization"] == reference["normalization"]
                     and (r == "sequence" or (s["n_fft"] == reference["n_fft"] and s["hop"] == reference["hop"]))]
            if len(found) != 1:
                raise ValueError("Nonunique matched reference")
            result[f"fixed_{r}_{h}"] = found[0]
    return result


def nested_evaluation(stocks, specs, config, output, symbol):
    recent = stocks["recent"]
    rows, selections = [], []
    for fold, (train, valid) in enumerate(chronological_splits(np.arange(len(recent)), config, inner=False)):
        end = recent.target_dates[train[-1]]
        selected, scores = select_candidates(stocks, end, specs, config, f"{symbol} outer{fold}")
        requests = {**selected, **fixed_workflows(specs, config)}
        fitted, probabilities, details = {}, {}, {}
        for name, spec in requests.items():
            pack = stocks[spec["history"]]
            if spec["id"] not in fitted:
                fitted[spec["id"]] = fit_candidate(pack, training_indices(pack, end), spec, config)
            model = fitted[spec["id"]]
            positions = pack.target_dates.get_indexer(recent.target_dates[valid])
            if (positions < 0).any():
                raise ValueError("Missing common outer target date")
            probabilities[name] = predict_probability(model, pack, positions, config)
            details[name] = {"candidate": spec, **model.diagnostics}
        for representation in ("sequence", "spectrogram"):
            spec = selected[f"selected_{representation}"]
            pack = stocks[spec["history"]]
            positions = pack.target_dates.get_indexer(recent.target_dates[valid])
            members = predict_members(fitted[spec["id"]], pack, positions, config)
            probabilities.update({f"{representation}_seed_{seed}": members[i]
                                  for i, seed in enumerate(config["seeds"])})
        probabilities.update({f"majority_{h}": np.full(len(valid), p.y[training_indices(p, end)].mean())
                              for h, p in stocks.items()})
        probabilities["previous_integer_parity"] = recent.previous[valid]
        for name, probability in probabilities.items():
            rows.extend({"symbol": symbol, "fold": fold, "workflow": name,
                         "target_date": str(recent.target_dates[index].date()), "target": int(recent.y[index]),
                         "probability_odd": float(value)} for index, value in zip(valid, probability, strict=True))
        record = {"fold": fold, "train_end": str(end.date()),
                  "valid_start": str(recent.target_dates[valid[0]].date()),
                  "valid_end": str(recent.target_dates[valid[-1]].date()), "workflows": details,
                  "metrics": {name: metrics(recent.y[valid], prob, config["threshold"]) for name, prob in probabilities.items()}}
        selections.append(record)
        write_json(output / f"{symbol}_outer{fold}.json", {"selection": record, "inner_scores": scores})
        pd.DataFrame(rows).to_csv(output / f"{symbol}_through_outer{fold}_predictions.csv", index=False)
        print(f"COMPLETE {symbol} outer{fold}: spectrogram={record['metrics']['selected_spectrogram']['accuracy']:.4f}, sequence={record['metrics']['selected_sequence']['accuracy']:.4f}", flush=True)
    return pd.DataFrame(rows), selections


def run(config_path=CONFIG_PATH, output=None):
    config = load_config(config_path)
    output = Path(output or ROOT / config["output"])
    if output.exists():
        raise FileExistsError(f"Refusing to overwrite experiment: {output}")
    hashes = source_hashes(config)
    daily, cleaning = load_daily(config)
    packs, frames, catalog = build_packs(daily, config, sessions=cleaning["session_dates"])
    quality = quality_report(packs, config)
    specs = candidates(config)
    output.mkdir(parents=True, exist_ok=False)
    write_json(output / "registration.json", {"config": config, "source_hashes": hashes,
                                             "candidates": specs, "groups": groups(config),
                                             "fixed_workflows": fixed_workflows(specs, config)})
    write_json(output / "cleaning_report.json", cleaning)
    write_json(output / "feature_quality.json", quality)
    pd.DataFrame(catalog).to_csv(output / "feature_dictionary.csv", index=False)
    for history, frame in frames.items():
        # Store price-only channels and timing metadata, not unused volume extras.
        names = ["symbol", "target_date", "max_used_at", "previous_close", *packs[history][config["symbols"][0]].columns]
        frame[list(dict.fromkeys(names))].to_parquet(output / f"{history}_features.parquet", index=False)
    image_spec = fixed_workflows(specs, config)["fixed_spectrogram_recent"]
    write_json(output / "illustrations.json", illustrate(packs, image_spec, config, output))
    models, symbol_details, predictions = {}, {}, []
    with threadpool_limits(limits=config["training"]["cpu_threads"]):
        for symbol in config["symbols"]:
            stocks = {h: p[symbol] for h, p in packs.items()}
            print(f"START {symbol}: {len(specs)} registered candidates; {device_for(config)}", flush=True)
            prediction, selections = nested_evaluation(stocks, specs, config, output, symbol)
            predictions.append(prediction)
            pd.concat(predictions, ignore_index=True).to_csv(output / "predictions.csv", index=False)
            # Fresh inner selection on all Development; NO outer score enters here.
            final, scores = select_candidates(stocks, stocks["recent"].target_dates[-1], specs, config, f"{symbol} final")
            write_json(output / f"{symbol}_final_inner_scores.json", scores)
            models[symbol], final_details = {}, {}
            for representation in ("sequence", "spectrogram"):
                spec = final[f"selected_{representation}"]
                pack = stocks[spec["history"]]
                model = fit_candidate(pack, np.arange(len(pack)), spec, config)
                models[symbol][representation] = model
                final_details[representation] = {"candidate": spec, **model.diagnostics}
            symbol_details[symbol] = {"outer_selections": selections, "final_models": final_details,
                                      "paired_comparisons": paired_comparisons(prediction, config)}
    if hashes != source_hashes(config):
        raise RuntimeError("Executable source/config changed during registered run")
    all_predictions = pd.concat(predictions, ignore_index=True)
    summaries = [{"symbol": symbol, "workflow": workflow, **metrics(g.target, g.probability_odd, config["threshold"])}
                 for (symbol, workflow), g in all_predictions.groupby(["symbol", "workflow"], sort=False)]
    pd.DataFrame(summaries).to_csv(output / "summary.csv", index=False)
    metadata = {"release_id": config["release_id"], "status": "EXPLORATORY_SPECTROGRAM_RESEARCH_NOT_LIVE",
                "research_decision": "NO_PROMOTION_WITHOUT_INDEPENDENT_VALIDATION",
                "target_definition": config["target_definition"], "class_mapping": {"0": "Even", "1": "Odd"},
                "deadline_exclusive": config["deadline_exclusive"], "timezone": config["timezone"],
                "sealed_start": config["sealed_start"], "sealed_prices_loaded_or_scored_by_this_experiment": False,
                "whole_input_file_hashed": True, "daily_sha256": config["daily_sha256"], "source_hashes": hashes,
                "git_head": subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
                "environment": {"python": platform.python_version(), "torch": str(torch.__version__),
                                "sklearn": sklearn.__version__, "numpy": np.__version__, "pandas": pd.__version__,
                                "joblib": joblib.__version__, "cuda": torch.version.cuda, "device": device_for(config),
                                "gpu": torch.cuda.get_device_name(0) if torch.cuda.is_available() else None,
                                "packages": {d.metadata["Name"]: d.version for d in package_metadata.distributions()}},
                "eligible_rows": quality, "symbols": symbol_details, "metrics": summaries,
                "limitations": ["Development repeatedly reused; exploratory, no independent Test or promotion.",
                                "Earlier read-only source audit opened a legacy diff containing some sealed-period entries; no model selection or scoring used them.",
                                "Daily publication availability assumed 18:00, not historically verified.",
                                "Pre-2021 calendar provider-inferred; original raw payloads unavailable locally for independent revalidation.",
                                "Yahoo/SETSMART source seam retained; volume excluded from all registered inputs.",
                                "Raw/unadjusted basis relies on release provenance; no retroactive adjustment of labels.",
                                "Power spectrogram loses phase/sign; no raw/latest-price bypass in the 2D CNN.",
                                "Overlapping images are dependent; do not treat pixels/windows as independent labels.",
                                "1D and 2D networks have different parameter counts and inductive biases; comparison is a pipeline comparison.",
                                "Image-channel scaling fits training images only; sequence scaling fits unique training-session rows.",
                                "Early-stopping tail uses the same fraction rule, so longer histories have longer stopping tails.",
                                "Research inference only, not a real-time clock-guarded live prediction adapter."]}
    joblib.dump({"metadata": metadata, "config": config, "models": models, "catalog": catalog}, output / "research_models.joblib", compress=3)
    write_json(output / "manifest.json", {**metadata, "bundle_sha256": sha256(output / "research_models.joblib")})
    verify_artifacts(output, packs, config)
    print("COMPLETE ALL: artifacts verified; summary.csv ready", flush=True)
    return metadata


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", default=str(CONFIG_PATH))
    parser.add_argument("--output", help="New directory only; existing output is refused")
    args = parser.parse_args()
    run(args.config, args.output)


if __name__ == "__main__":
    main()
