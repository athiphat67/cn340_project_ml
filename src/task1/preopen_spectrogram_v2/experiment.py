"""Frozen adaptive search INSIDE each training prefix; outer is reporting only."""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import platform
import subprocess
import time
import warnings
from datetime import datetime, timezone
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import sklearn
import torch
from threadpoolctl import threadpool_limits

from ..preopen_cnn.data import sha256
from ..preopen_cnn.evaluate import chronological_splits
from ..preopen_cnn.model import device_for
from ..preopen_spectrogram.experiment import (load_config as prior_config,
                                             source_hashes as prior_hashes, training_indices)
from ..preopen_spectrogram.audit import quality_report
from ..preopen_v3.evaluate import metrics
from .features import build_packs, load_daily
from .model import fit_candidate, predict_members, predict_probability

ROOT = Path(__file__).resolve().parents[3]
CONFIG_PATH = Path(__file__).with_name("config.json")


def checkpoint(path, payload):
    """Atomic writes only to this registered experiment's generated artifacts."""
    path = Path(path)
    temporary = path.with_suffix(path.suffix+".tmp")
    temporary.write_text(json.dumps(payload, indent=2, ensure_ascii=False, allow_nan=False), encoding="utf-8")
    temporary.replace(path)


def load_config(path=CONFIG_PATH):
    overrides = json.loads(Path(path).read_text(encoding="utf-8"))
    config = prior_config(ROOT/overrides["base_config"])
    config.update(overrides)
    config["config_path"] = str(Path(path).resolve())
    config["feature_profiles"] = {**config["feature_profiles"], **config["state_profiles"]}
    if config["goal_accuracy"] != .60 or config["threshold"] != .5:
        raise ValueError("Approved goal60 and threshold.5 must remain distinct")
    if config["image_modes"] != ["power", "complex", "combined"] or config["windows"] != ["hann", "rectangular"]:
        raise ValueError("Unregistered image search")
    for name, columns in config["feature_profiles"].items():
        if not 8 <= len(columns) <= 12 or len(set(columns)) != len(columns) or any("volume" in n for n in columns):
            raise ValueError(f"Invalid price-only feature profile: {name}")
    if config["conditional_window"] < 2 or config["conditional_min_pairs"] < 1 or config["conditional_beta"] <= 0:
        raise ValueError("Invalid causal transition settings")
    if config["refinement_steps"] < 0 or config["training_beam"] < 1 or config["refinement_min_accuracy_gain"] <= 0:
        raise ValueError("Invalid bounded refinement")
    if config["minimum_features"] != 8 or config["maximum_features"] != 12:
        raise ValueError("Feature refinement must stay within approved 8-12 range")
    for variant in config["training_variants"]:
        if not (variant["width"] >= 1 and 0 <= variant["dropout"] < 1 and variant["learning_rate"] > 0 and variant["weight_decay"] >= 0):
            raise ValueError("Invalid training variant")
    return config


def source_hashes(config):
    hashes = prior_hashes(config)
    paths = [*Path(__file__).parent.glob("*.py"), ROOT/"src/task1/preopen_spectrogram/config.json",
             ROOT/config["previous_run"]/"manifest.json", ROOT/config["previous_run"]/"predictions.csv"]
    hashes.update({str(p.resolve().relative_to(ROOT)).replace("\\", "/"): sha256(p) for p in paths})
    return hashes


def identify(spec):
    value = copy.deepcopy({k: v for k, v in spec.items() if k != "id"})
    digest = hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()[:16]
    value["id"] = f"{value['image_mode']}/{value['history']}/{value['profile']}/{value['window']}/N{value['n_fft']}/{digest}"
    return value


def apply_variant(spec, variant):
    return identify({**spec, **{k: v for k, v in variant.items() if k != "name"}, "variant": variant["name"]})


def initial_specs(config):
    result = []
    for history in config["histories"]:
        for mode in config["image_modes"]:
            for window in config["windows"]:
                for fft in config["spectrograms"]:
                    result.append(apply_variant({"representation": "spectrogram", "image_mode": mode, "window": window,
                                                  "history": history, "profile": config["initial_profile"],
                                                  "columns": config["feature_profiles"][config["initial_profile"]],
                                                  "normalization": config["initial_normalization"], "lookback": 60,
                                                  "kernel": config["architecture"]["kernel"], **fft}, config["training_variants"][0]))
    return result


def rank(row):
    return row["accuracy"], row["balanced_accuracy"], -row["order"]


def best(scores, **request):
    available = [r for r in scores if all(r["candidate"][k] == v for k, v in request.items())]
    if not available:
        raise ValueError("Empty selection group")
    return max(available, key=rank)


class AdaptiveSearch:
    """No access to outer predictions or scores; all trial feedback is INNER OOF.

    The decision rule is frozen before any fits. Cached candidates are identical
    computations on the SAME training prefix, not scores transferred across time.
    """
    def __init__(self, stocks, end, config, path=None, progress=""):
        self.stocks, self.end, self.config = stocks, end, config
        self.path, self.progress = path, progress
        self.scores, self.rounds, self.cache, self.expected_dates = [], [], {}, None
        if path is not None and Path(path).exists():
            saved = json.loads(Path(path).read_text(encoding="utf-8"))
            if saved["training_end"] != str(end.date()):
                raise ValueError("Checkpoint training prefix mismatch")
            for row in saved["scores"]:
                if row["candidate"] != identify(row["candidate"]) or row["candidate"]["id"] in self.cache:
                    raise ValueError("Invalid cached trial identity")
                self.cache[row["candidate"]["id"]] = row

    def score(self, spec, stage):
        spec = identify(spec)
        if spec["id"] in self.cache:
            row = self.cache[spec["id"]]
            if not any(r["candidate"]["id"] == spec["id"] for r in self.scores):
                # Replay the ORIGINAL decision path. Later-stage cache rows must
                # not become visible to earlier parent selection on resume.
                if row["order"] != len(self.scores):
                    raise ValueError("Cached adaptive decision order differs")
                self.scores.append(row)
            return row
        started = time.monotonic()
        pack = self.stocks[spec["history"]]
        indices = training_indices(pack, self.end)
        splits = list(chronological_splits(indices, self.config, inner=True))
        scoring_dates = [list(pack.target_dates[v].astype(str)) for _, v in splits]
        if self.expected_dates is not None and scoring_dates != self.expected_dates:
            raise ValueError("Histories must have the same INNER scoring dates")
        self.expected_dates = scoring_dates
        truth, probability, dates, fits = [], [], [], []
        for training, valid in splits:
            with warnings.catch_warnings(record=True) as caught:
                warnings.simplefilter("always")
                model = fit_candidate(pack, training, spec, self.config)
            truth.extend(pack.y[valid].tolist())
            probability.extend(predict_probability(model, pack, valid, self.config).tolist())
            dates.extend(str(d.date()) for d in pack.target_dates[valid])
            fits.append({**model.diagnostics, "valid_start": str(pack.target_dates[valid[0]].date()),
                         "valid_end": str(pack.target_dates[valid[-1]].date()),
                         "warnings": [f"{w.category.__name__}: {w.message}" for w in caught]})
        row = {"candidate": spec, "order": len(self.scores), "introduced_in": stage, "fits": fits,
               "inner_predictions": [{"target_date": day, "target": int(y), "probability_odd": float(p)}
                                     for day, y, p in zip(dates, truth, probability, strict=True)],
               **metrics(truth, probability, self.config["threshold"])}
        self.cache[spec["id"]] = row
        self.scores.append(row)
        print(f"{self.progress} {stage} trial{len(self.scores)} {spec['id']} inner={row['accuracy']:.4f} {time.monotonic()-started:.1f}s", flush=True)
        return row

    def save_round(self, name, attempted):
        winner = best(self.scores)
        self.rounds.append({"stage": name, "attempted_ids": attempted,
                            "evaluated_unique_candidates": len(self.scores), "best_candidate": winner["candidate"],
                            "inner_accuracy": winner["accuracy"], "inner_balanced_accuracy": winner["balanced_accuracy"]})
        if self.path is not None:
            checkpoint(self.path, {"training_end": str(self.end.date()), "scores": self.scores, "rounds": self.rounds})

    def run(self):
        ids = [self.score(s, "representation")["candidate"]["id"] for s in initial_specs(self.config)]
        self.save_round("representation", ids)
        parents = [best(self.scores, image_mode=mode)["candidate"] for mode in self.config["image_modes"]]
        ids = []
        for parent in parents:
            for profile, names in self.config["feature_profiles"].items():
                for normalization in self.config["normalizations"]:
                    child = identify({**parent, "profile": profile, "columns": names, "normalization": normalization})
                    ids.append(self.score(child, "features")["candidate"]["id"])
        self.save_round("features", ids)
        parents = [r["candidate"] for r in sorted(self.scores, key=rank, reverse=True)[:self.config["training_beam"]]]
        ids = [self.score(apply_variant(parent, v), "training")["candidate"]["id"]
               for parent in parents for v in self.config["training_variants"]]
        self.save_round("training", ids)
        pool = list(dict.fromkeys(n for names in self.config["feature_profiles"].values() for n in names))
        for iteration in range(self.config["refinement_steps"]):
            previous = best(self.scores)
            parent = previous["candidate"]
            columns = parent["columns"]
            neighbors = []
            if len(columns) < self.config["maximum_features"]:
                neighbors.extend(columns+[n] for n in pool if n not in columns)
            if len(columns) > self.config["minimum_features"]:
                neighbors.extend([n for n in columns if n != removed] for removed in columns)
            ids = []
            for names in neighbors:
                child = identify({**parent, "columns": names, "profile": f"refined{len(names)}"})
                ids.append(self.score(child, f"refine{iteration+1}")["candidate"]["id"])
            self.save_round(f"refine{iteration+1}", ids)
            if best(self.scores)["accuracy"]-previous["accuracy"] < self.config["refinement_min_accuracy_gain"]-1e-12:
                break
        chosen = {f"round{i+1}": r["best_candidate"] for i, r in enumerate(self.rounds[:3])}
        chosen["round4"] = best(self.scores)["candidate"]
        chosen["adaptive"] = best(self.scores)["candidate"]
        chosen["phase"] = max([r for r in self.scores if r["candidate"]["image_mode"] != "power"], key=rank)["candidate"]
        chosen["power"] = best(self.scores, image_mode="power")["candidate"]
        return chosen, self.scores, self.rounds


def matched_specs(config):
    return {f"matched_{s['image_mode']}_{s['history']}": s for s in initial_specs(config)
            if s["window"] == "hann" and s["n_fft"] == 16}


def outer_evaluation(stocks, config, output, symbol, resume=False):
    recent = stocks["recent"]
    rows, selections = [], []
    for fold, (training, valid) in enumerate(chronological_splits(np.arange(len(recent)), config, inner=False)):
        done = output/f"{symbol}_outer{fold}_done.json"
        if resume and done.exists():
            document = json.loads(done.read_text(encoding="utf-8"))
            rows.extend(document["predictions"])
            selections.append(document["selection"])
            print(f"REUSE {symbol} outer{fold} checkpoint", flush=True)
            continue
        end = recent.target_dates[training[-1]]
        search = AdaptiveSearch(stocks, end, config, output/f"{symbol}_outer{fold}_search.json", f"{symbol} outer{fold}")
        selected, _, rounds = search.run()
        requests = {**selected, **matched_specs(config)}
        fitted, probabilities, details, block = {}, {}, {}, []
        for name, spec in requests.items():
            pack = stocks[spec["history"]]
            if spec["id"] not in fitted:
                fitted[spec["id"]] = fit_candidate(pack, training_indices(pack, end), spec, config)
            model = fitted[spec["id"]]
            positions = pack.target_dates.get_indexer(recent.target_dates[valid])
            if (positions < 0).any():
                raise ValueError("Missing common outer dates")
            probabilities[name] = predict_probability(model, pack, positions, config)
            details[name] = {"candidate": spec, **model.diagnostics}
        for name in ("adaptive", "phase"):
            spec = selected[name]
            pack = stocks[spec["history"]]
            positions = pack.target_dates.get_indexer(recent.target_dates[valid])
            members = predict_members(fitted[spec["id"]], pack, positions, config)
            probabilities.update({f"{name}_seed_{seed}": members[i] for i, seed in enumerate(config["seeds"])})
        probabilities.update({f"majority_{h}": np.full(len(valid), p.y[training_indices(p, end)].mean()) for h, p in stocks.items()})
        probabilities["previous_integer_parity"] = recent.previous[valid]
        extended = stocks["extended"]
        positions = extended.target_dates.get_indexer(recent.target_dates[valid])
        for name, column in [("scenario_baseline", "empirical_odd_probability60"), ("conditional_baseline", "conditional_odd_probability60")]:
            values = extended.observations[extended.ends[positions], extended.columns.index(column)]
            probabilities[name] = np.where(np.isfinite(values), values, extended.y[training_indices(extended, end)].mean())
        for name, probability in probabilities.items():
            block.extend({"symbol": symbol, "fold": fold, "workflow": name, "target_date": str(recent.target_dates[i].date()),
                          "target": int(recent.y[i]), "probability_odd": float(p)} for i, p in zip(valid, probability, strict=True))
        record = {"fold": fold, "training_end": str(end.date()), "valid_start": str(recent.target_dates[valid[0]].date()),
                  "valid_end": str(recent.target_dates[valid[-1]].date()), "workflows": details, "rounds": rounds}
        checkpoint(done, {"selection": record, "predictions": block})
        rows.extend(block)
        selections.append(record)
        # Deliberately no outer scores in search progress or feedback.
        print(f"COMPLETE {symbol} outer{fold}; outer scores deferred until ALL search is finished", flush=True)
    return pd.DataFrame(rows), selections


def environment():
    return {"python": platform.python_version(), "torch": str(torch.__version__), "numpy": np.__version__,
            "pandas": pd.__version__, "sklearn": sklearn.__version__, "joblib": joblib.__version__,
            "cuda": torch.version.cuda, "gpu": torch.cuda.get_device_name(0) if torch.cuda.is_available() else None}


def run(config_path=CONFIG_PATH, output=None, resume=False):
    from .audit import illustrate, previous_predictions, comparisons, verify_artifacts
    config = load_config(config_path)
    output = Path(output or ROOT/config["output"])
    hashes, env = source_hashes(config), environment()
    if output.exists():
        if not resume:
            raise FileExistsError(f"Refusing to overwrite experiment: {output}")
        registry = json.loads((output/"registration.json").read_text(encoding="utf-8"))
        if registry["config"] != config or registry["source_hashes"] != hashes or registry["environment"] != env:
            raise ValueError("Resume requires identical source/config/environment")
        if (output/"verification.json").exists():
            raise FileExistsError("Completed experiment must not be overwritten")
    else:
        if resume:
            raise FileNotFoundError("No registered experiment to resume")
        output.mkdir(parents=True, exist_ok=False)
        checkpoint(output/"registration.json", {"config": config, "source_hashes": hashes, "environment": env,
                   "created_at_utc": datetime.now(timezone.utc).isoformat(), "initial_candidates": initial_specs(config),
                   "round_rule": "representation -> best per mode feature/scaler search -> top-beam training search -> bounded add/drop; INNER only",
                   "outer_scores_used_as_feedback": False})
    daily, cleaning = load_daily(config)
    packs, frames, catalog = build_packs(daily, config, sessions=cleaning["session_dates"])
    quality = quality_report(packs, config)
    checkpoint(output/"cleaning_report.json", cleaning)
    checkpoint(output/"feature_quality.json", quality)
    pd.DataFrame(catalog).to_csv(output/"feature_dictionary.csv", index=False)
    checkpoint(output/"illustrations.json", illustrate(packs, config, output))
    models, predictions, symbols = {}, [], {}
    with threadpool_limits(limits=config["training"]["cpu_threads"]):
        for symbol in config["symbols"]:
            stocks = {h: p[symbol] for h, p in packs.items()}
            print(f"START {symbol}: nested four-round search; {device_for(config)}", flush=True)
            prediction, selections = outer_evaluation(stocks, config, output, symbol, resume)
            predictions.append(prediction)
            final_search = AdaptiveSearch(stocks, stocks["recent"].target_dates[-1], config,
                                          output/f"{symbol}_final_search.json", f"{symbol} final")
            chosen, _, rounds = final_search.run()
            models[symbol], final = {}, {}
            fitted = {}
            for name in ("adaptive", "phase"):
                spec = chosen[name]
                pack = stocks[spec["history"]]
                if spec["id"] not in fitted:
                    fitted[spec["id"]] = fit_candidate(pack, np.arange(len(pack)), spec, config)
                model = fitted[spec["id"]]
                models[symbol][name] = model
                final[name] = {"candidate": spec, **model.diagnostics}
            symbols[symbol] = {"outer_selections": selections, "final_models": final, "final_rounds": rounds}
    # Previous saved OOF values are loaded only after all adaptive searches/refits.
    prior_evidence = {}
    for symbol in config["symbols"]:
        old, evidence = previous_predictions(symbol, pd.concat(predictions), config)
        predictions.append(old)
        prior_evidence[symbol] = evidence
    frame = pd.concat(predictions, ignore_index=True)
    summary = [{"symbol": s, "workflow": w, **metrics(g.target, g.probability_odd, config["threshold"])}
               for (s, w), g in frame.groupby(["symbol", "workflow"], sort=False)]
    for symbol in config["symbols"]:
        symbols[symbol]["paired_comparisons"] = comparisons(frame.loc[frame.symbol.eq(symbol)], config)
    if hashes != source_hashes(config):
        raise RuntimeError("Source/config changed during registered experiment")
    frame.to_csv(output/"predictions.csv", index=False)
    pd.DataFrame(summary).to_csv(output/"summary.csv", index=False)
    metadata = {"release_id": config["release_id"], "status": "EXPLORATORY_ADAPTIVE_PHASE_CNN_NOT_LIVE",
                "research_decision": "NO_PROMOTION_WITHOUT_INDEPENDENT_VALIDATION",
                "target_definition": config["target_definition"], "deadline_exclusive": config["deadline_exclusive"],
                "timezone": config["timezone"], "sealed_start": config["sealed_start"], "goal_accuracy": config["goal_accuracy"],
                "development_goal_met": {s: next(r["accuracy"] for r in summary if r["symbol"] == s and r["workflow"] == "adaptive") >= config["goal_accuracy"] for s in config["symbols"]},
                "test_prices_loaded_or_scored_by_this_experiment": False, "whole_source_file_hashed": True,
                "outer_scores_used_as_feedback": False, "source_hashes": hashes, "daily_sha256": config["daily_sha256"],
                "environment": env, "git_head": subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
                "eligible_rows": quality, "symbols": symbols, "metrics": summary, "previous_run_evidence": prior_evidence,
                "limitations": ["Repeated Development research, not an independent Test or proof of true accuracy >=60%.",
                                "Earlier audit opened legacy metadata/diff entries in the sealed period; no scores/selection used them.",
                                "Daily availability assumes prior EOD18:00; no historical publication proof.",
                                "Pre2021 calendar provider-inferred; raw payloads absent for independent corporate-action checks.",
                                "No volume/external data admitted. Price basis follows raw release provenance.",
                                "Complex coefficient images preserve sign/phase before the CNN, not a guarantee the network uses it.",
                                "More image channels reflect Fourier components, not more underlying stock features.",
                                "Adaptive inner selection can overfit INNER scores; all rounds are nested separately in each outer prefix.",
                                "No calibrated live API, no hybrid numerical skip, no threshold tuning or seed picking."]}
    joblib.dump({"metadata": metadata, "config": config, "models": models, "catalog": catalog}, output/"research_models.joblib", compress=3)
    checkpoint(output/"manifest.json", {**metadata, "bundle_sha256": sha256(output/"research_models.joblib")})
    verify_artifacts(output, packs, config)
    print("COMPLETE ALL: adaptive search, outer scoring and artifact verification finished", flush=True)
    return metadata


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", default=str(CONFIG_PATH))
    parser.add_argument("--output")
    parser.add_argument("--resume", action="store_true", help="Only identical registered source/config/environment")
    args = parser.parse_args()
    run(args.config, args.output, args.resume)


if __name__ == "__main__":
    main()
