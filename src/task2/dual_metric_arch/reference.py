"""Verified frozen controls; historical outer scores never enter tuning."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import joblib
import numpy as np

from noon_arch.config import ROOT
from paper_cnn_arch.preprocessing import ImagePreprocessor
from .decision import metric_values
from .models import representation


def frozen_baselines(data, fold, variant, cfg, source_hash):
    """Restore known historical policies, verifying source, dates and metrics."""
    original = representation(variant.removeprefix("blend_"))
    family = original if original in {"tatane", "proposed"} else "proposed"
    folder = Path(cfg["reference_dir"])
    if not folder.is_absolute():
        folder = ROOT / folder
    interval = getattr(data, "interval", cfg["timeframes"][0])
    path = folder / f"{interval}m/{data.symbol}_{family}_{interval}m.json"
    if not path.exists():
        if cfg["mode"] == "smoke":
            return {}, {"status": "unavailable", "reason": "no frozen reference for smoke source"}
        raise ValueError("required historical reference record is missing")
    record = json.loads(path.read_text())
    if record["identity_hash"] != data.identity_hash or record["provenance"]["source_hash"] != source_hash:
        if cfg["mode"] == "smoke":
            return {}, {"status": "not_applicable", "reason": "smoke identities/source differ from historical release"}
        raise ValueError("frozen reference source/sample identities mismatch")
    old = next(r for r in record["folds"] if r["fold"] == fold.fold)
    truth = data.identity.target.iloc[fold.valid].to_numpy(dtype=int)
    dates = data.identity.prediction_date.iloc[fold.valid].dt.strftime("%Y-%m-%d").tolist()
    if old["prediction_dates"] != dates or old["truth"] != truth.tolist():
        raise ValueError("historical truth/date mismatch")
    result = {}
    def add(name, scores, metrics):
        checked = metric_values(truth, scores)
        if any(not np.isclose(checked[k], metrics[k], atol=1e-12, rtol=0) for k in ("accuracy", "balanced_accuracy")):
            raise ValueError("restored frozen baseline disagrees with historical metrics")
        result[name] = {"scores": np.asarray(scores).tolist(), "threshold": .5,
                        "decisions": (np.asarray(scores) >= .5).astype(int).tolist(), "metrics": checked,
                        "reference": str(path)}
    if old["n_train"] != len(fold.train):
        raise ValueError("historical outer training prefix differs")
    majority = float(data.identity.target.iloc[fold.train].mean() > .5)
    add("frozen_majority", np.full(len(truth), majority), old["baselines"]["majority"])
    previous = np.nan_to_num(data.inputs["previous_direction"][fold.valid], nan=majority)
    add("frozen_morning_persistence", previous, old["baselines"]["morning_persistence"])
    if original in {"tatane", "proposed"} and not variant.startswith("blend_"):
        bundle_path = Path(old["bundle"])
        if not bundle_path.exists():
            result["frozen_matching_logreg"] = {"metrics": old["same_input_logreg"], "paired": False,
                                                 "reason": "verified historical metrics only; bundle unavailable"}
        else:
            if hashlib.sha256(bundle_path.read_bytes()).hexdigest() != old["bundle_sha256"]:
                raise ValueError("frozen bundle hash mismatch")
            bundle = joblib.load(bundle_path)
            transformed = ImagePreprocessor.restore(bundle["preprocessing"], bundle["configuration"]["paper"]).transform(data.inputs[family][fold.valid])
            scores = bundle["comparator"].predict_proba(transformed.reshape(len(transformed), -1))[:, 1]
            add("frozen_matching_logreg", scores, old["same_input_logreg"])
    standalone = folder / f"{interval}m/{data.symbol}_logreg_{interval}m.json"
    additional = None
    if standalone.exists():
        r = json.loads(standalone.read_text())
        if r["identity_hash"] != data.identity_hash:
            raise ValueError("standalone historical benchmark identity mismatch")
        additional = {"mean_balanced_accuracy": r["mean_balanced_accuracy"], "mean_accuracy": r["mean_accuracy"],
                      "scope": "additional historical whole-pipeline benchmark; not matching-input baseline"}
    return result, {"status": "verified", "reference": str(path), "standalone_logreg": additional}
