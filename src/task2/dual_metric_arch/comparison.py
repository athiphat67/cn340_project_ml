"""One complete candidate path: fit, restore, paired references and report."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import joblib
import numpy as np

from noon_arch.reporting import write_json
from .config import STAGE_VARIANTS
from .decision import margins
from .models import representation
from .predict import predict_bundle
from .reference import frozen_baselines
from .reporting import aggregate, extended_metrics
from .training import fit_fold, fit_blend


def candidate_path(output: Path, stage: str, interval: int, symbol: str, model: str) -> Path:
    return output / stage / f"{interval}m" / f"{symbol}_{model}_{interval}m.json"


def compare(data, model: str, stage: str, cfg: dict, output: Path, provenance: dict) -> dict:
    """Fit and restore every outer fold, then publish paired baseline evidence."""
    interval = data.interval
    folder = candidate_path(output, stage, interval, data.symbol, model).parent
    folder.mkdir(parents=True, exist_ok=True)
    folds = data.folds if cfg["fold_limit"] is None else data.folds[:cfg["fold_limit"]]
    rows = []
    for fold in folds:
        print(f"{stage} {interval}m {data.symbol} {model}: fold {fold.fold}/{len(folds)}", flush=True)
        base_name = model.removeprefix("blend_")
        if model.startswith("blend_"):
            base_stage = next(s for s, variants in STAGE_VARIANTS.items() if base_name in variants)
            base_record = json.loads(candidate_path(output, base_stage, interval, data.symbol, base_name).read_text())
            saved = next(f for f in base_record["folds"] if f["fold"] == fold.fold)
            cache = Path(saved["training_cache"])
            if hashlib.sha256(cache.read_bytes()).hexdigest() != saved["training_cache_sha256"]:
                raise ValueError("base training cache hash mismatch")
            base = joblib.load(cache)
            if base["bundle"]["identity_hash"] != data.identity_hash or base["bundle"]["provenance"] != provenance:
                raise ValueError("base predictor source/configuration/identity mismatch")
            fitted = fit_blend(data, fold, base, cfg)
        else:
            fitted = fit_fold(data, fold, model, cfg)
        bundle = fitted["bundle"]
        bundle.update(symbol=data.symbol, identity_hash=data.identity_hash, provenance=provenance,
                      scope="development fold; no production refit or live-order approval")
        artifacts = folder / "artifacts"
        artifacts.mkdir(exist_ok=True)
        path = artifacts / f"{data.symbol}_{model}_{interval}m_fold{fold.fold}.joblib"
        joblib.dump(bundle, path)
        raw = data.inputs[representation(base_name)][fold.valid]
        if model.startswith("blend_"):
            raw = {"cnn": raw, "tabular": data.inputs["tabular"][fold.valid]}
        restored, decisions = predict_bundle(path, raw)
        np.testing.assert_allclose(restored, fitted["scores"], rtol=1e-6, atol=1e-7)
        np.testing.assert_array_equal(decisions, fitted["scores"] >= bundle["threshold"])
        truth = data.identity.target.iloc[fold.valid].to_numpy(dtype=int)
        frozen, reference = frozen_baselines(data, fold, model, cfg, provenance["source_hash"])
        baselines = {**fitted["baselines"], **frozen}
        metrics = extended_metrics(truth, fitted["scores"], bundle["threshold"])
        row = {"fold": fold.fold, "prediction_dates": data.identity.prediction_date.iloc[fold.valid].dt.strftime("%Y-%m-%d").tolist(),
               "outcome_dates": data.identity.outcome_date.iloc[fold.valid].dt.strftime("%Y-%m-%d").tolist(),
               "truth": truth.tolist(), "scores": fitted["scores"].tolist(), "threshold": bundle["threshold"],
               "metrics": metrics, "default_threshold_metrics": extended_metrics(truth, fitted["scores"], .5),
               "baselines": baselines, **margins(metrics, {k: b["metrics"] for k, b in baselines.items()}),
               "partitions": bundle["partitions"], "epochs": bundle["epochs"], "seeds": bundle["seeds"],
               "parameters": bundle["parameters"], "parameter_count": bundle["parameter_count"],
               "decision": fitted["decision"], "comparator_decision": fitted["comparator_decision"],
               "linear_selection": fitted["linear_selection"], "trials": fitted["trials"],
               "reference": reference, "bundle": str(path), "bundle_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
               "restoration_max_error": float(np.max(np.abs(restored - fitted["scores"])))}
        if model.startswith("blend_"):
            row.update(weight=bundle["weight"], fixed_weight_controls=fitted["fixed_weight_controls"],
                       component_controls=fitted["component_controls"], tabular_selection=fitted["tabular_selection"])
        else:
            cache = path.with_suffix(".training.joblib")
            joblib.dump(fitted, cache)
            row.update(training_cache=str(cache), training_cache_sha256=hashlib.sha256(cache.read_bytes()).hexdigest())
        rows.append(row)
    record = aggregate({"stage": stage, "symbol": data.symbol, "interval": interval, "model": model,
                        "identity_hash": data.identity_hash, "provenance": provenance, "folds": rows}, cfg)
    write_json(candidate_path(output, stage, interval, data.symbol, model), record)
    return record
