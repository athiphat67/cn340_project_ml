"""Refit the selected workflows on pinned Development data; never score Test."""
from __future__ import annotations

import argparse
import json
import platform
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import pyarrow.dataset as ds
import sklearn
from threadpoolctl import threadpool_limits

from ..adaptive_history_v34.models import apply_policy, fit as history_fit
from ..adaptive_history_v34.validation import _policy_score, choose_policy
from ..minute_research.data import sha256, write_json
from ..movement_target_v36.models import fit_multiclass
from ..movement_target_v36.validation import attach_movement_labels, component_predictions
from ..pooled_flip_v3.features import profile_columns
from ..pooled_flip_v3.models import fit
from ..pooled_flip_v3.validation import _inner_boundaries, _scenario_train
from ..soft_regime_v310.gate import fit_gate

SELECTION = Path(__file__).with_name("selection.json")


def state_values(frame):
    return np.column_stack([np.log1p(frame.variation_30.to_numpy(dtype=float)),
                            frame.coverage_30.to_numpy(dtype=float)])


def read_inputs(features_path, daily_path, config):
    """Check exact frozen inputs, then predicate-filter before materialization."""
    for path, expected in [(features_path, config["features_sha256"]),
                           (daily_path, config["daily_sha256"])]:
        if sha256(Path(path)) != expected:
            raise ValueError(f"Frozen input checksum mismatch: {path}")
    predicate = ds.field("trade_date") < pd.Timestamp(config["sealed_start"])
    frame, daily = [ds.dataset(path, format="parquet").to_table(filter=predicate).to_pandas()
                    for path in (features_path, daily_path)]
    if frame.empty or frame.duplicated(["symbol", "trade_date"]).any():
        raise ValueError("Empty or duplicate training rows")
    if not (frame.max_used_end <= frame.cutoff).all():
        raise ValueError("Feature cutoff violation")
    if not frame.cutoff.dt.strftime("%H:%M").eq(config["cutoff"]).all():
        raise ValueError("Prediction cutoff changed")
    if not (frame.trade_date < pd.Timestamp(config["sealed_start"])).all():
        raise ValueError("Sealed training rows")
    return attach_movement_labels(frame, daily)


def fit_advanc(frame, config, *, selected=None, fixed_policy=None, end=None):
    """Preserve V3.4.1's final inner-selected V3 recipe and history selector."""
    settings, frozen = config["advanc"], config["training_protocol"]
    selected = settings["selection"] if selected is None else selected
    spec = settings["model"]
    end = frame.trade_date.max() if end is None else pd.Timestamp(end)
    primary = frame.loc[(frame.symbol == "ADVANC") & (frame.trade_date <= end)
                        & (frame.trade_date >= pd.Timestamp(frozen["history_starts"]["short"]))]
    primary = primary.sort_values("trade_date")
    scores = []
    if fixed_policy is None:
        boundaries = _inner_boundaries(primary, frozen)
        for name in settings["policy_order"]:
            score, _ = _policy_score(frame, selected, "ADVANC", boundaries, spec,
                                     frozen, name, settings["policies"][name])
            scores.append(score)
        fixed_policy = choose_policy(scores, settings["policy_order"])["policy"]
    policy = settings["policies"][fixed_policy]
    scenario = dict(selected)
    if policy["kind"] != "control":
        scenario["history"] = "long"
    base = _scenario_train(frame, scenario, "ADVANC", end, frozen)
    training, weights = apply_policy(base, policy)
    features = profile_columns(selected["profile"])
    target = "flip_target" if selected["target_type"] == "flip" else "target"
    model, converged = history_fit(spec, config["seed"], training, features, target, weights)
    if not converged:
        raise ValueError("ADVANC final fit did not converge")
    return {"kind": "history", "model": model, "features": features,
            "target_type": selected["target_type"], "policy": fixed_policy}, {
                "estimator": spec, "scenario": selected["scenario"],
                "policy": fixed_policy, "policy_scores": scores,
                "train_start": str(training.trade_date.min().date()),
                "train_end": str(training.trade_date.max().date()), "rows": len(training)}


def fit_kbank(frame, config, *, end=None):
    """Fit both fixed forests and the gate on chronological inner OOF only."""
    settings, frozen = config["kbank"], config["training_protocol"]
    end = frame.trade_date.max() if end is None else pd.Timestamp(end)
    stock = frame.loc[(frame.symbol == "KBANK") & (frame.trade_date <= end)].sort_values("trade_date")
    primary = stock.loc[stock.trade_date >= pd.Timestamp(frozen["history_starts"]["short"])]
    parts, ledger = [], []
    for fold, (train_end, dates) in enumerate(_inner_boundaries(primary, frozen)):
        training = _scenario_train(frame, settings["scenario"], "KBANK", train_end, frozen)
        valid = stock.loc[stock.trade_date.isin(dates)].copy()
        if training.trade_date.max() >= valid.trade_date.min():
            raise ValueError("Gate chronology violation")
        probabilities, converged = component_predictions(training, valid, settings["scenario"],
            settings["model"], frozen, settings["components"])
        if not all(converged.values()):
            raise ValueError("KBANK inner fit did not converge")
        valid["p_binary"] = probabilities["control"]
        valid["p_movement"] = probabilities["absolute_movement"]
        parts.append(valid)
        ledger.append({"fold": fold, "train_end": str(training.trade_date.max().date()),
                       "valid_start": str(valid.trade_date.min().date()),
                       "valid_end": str(valid.trade_date.max().date())})
    inner = pd.concat(parts).sort_values("trade_date")
    gate = fit_gate(state_values(inner), inner.p_binary, inner.p_movement, inner.target, settings)
    training = _scenario_train(frame, settings["scenario"], "KBANK", end, frozen)
    features = profile_columns(settings["scenario"]["profile"])
    binary, okay = fit(settings["model"], config["seed"], training, features, "flip_target")
    movement, okay_move = fit_multiclass(settings["model"], config["seed"], training,
                                        features, "absolute_movement_target")
    if not (okay and okay_move):
        raise ValueError("KBANK final fit did not converge")
    return {"kind": "soft_gate", "binary": binary, "movement": movement,
            "gate": gate, "features": features}, {
                "estimator": settings["model"], "components": settings["components"],
                "gate_beta": gate["beta"].tolist(), "gate_ledger": ledger,
                "train_start": str(training.trade_date.min().date()),
                "train_end": str(training.trade_date.max().date()), "rows": len(training)}


def train(features_path, daily_path, output):
    config = json.loads(SELECTION.read_text(encoding="utf-8"))
    output = Path(output)
    if output.exists():
        raise FileExistsError(f"Use a new output directory: {output}")
    frame = read_inputs(features_path, daily_path, config)
    models, fits = {}, {}
    with threadpool_limits(limits=1):
        print("Fitting ADVANC: frozen V3.4.1 final history selection", flush=True)
        models["ADVANC"], fits["ADVANC"] = fit_advanc(frame, config)
        print("Fitting KBANK: V3.10 forests and chronological OOF gate", flush=True)
        models["KBANK"], fits["KBANK"] = fit_kbank(frame, config)
    metadata = {"release_id": config["release_id"], "status": config["status"],
                "train_end": str(frame.trade_date.max().date()),
                "cutoff": config["cutoff"], "timezone": config["timezone"],
                "threshold": config["threshold"], "sealed_test_scored": False,
                "python": platform.python_version(), "sklearn": sklearn.__version__,
                "numpy": np.__version__, "selection_sha256": sha256(SELECTION),
                "features_sha256": config["features_sha256"],
                "daily_sha256": config["daily_sha256"], "fits": fits,
                "evidence": config["evidence"],
                "metric_scope": "historical development workflow, not final-refit Test accuracy"}
    output.mkdir(parents=True, exist_ok=False)
    joblib.dump({"metadata": metadata, "models": models}, output / "task1_bundle.joblib", compress=3)
    metadata["bundle_sha256"] = sha256(output / "task1_bundle.joblib")
    write_json(output / "manifest.json", metadata)
    write_json(output / "feature_schema.json", {
        "features": profile_columns("pooled"), "class_mapping": {"0": "Even", "1": "Odd"},
        "required_metadata": ["symbol", "trade_date", "cutoff", "max_used_end"],
        "labels_required_at_prediction": False})
    print(json.dumps({"output": str(output), "ADVANC_policy": models["ADVANC"]["policy"],
                      "train_end": metadata["train_end"]}), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--features", default="data/processed/task1-pooled-flip-v3/features.parquet")
    parser.add_argument("--daily", default="data/processed/task1-pooled-flip-v3/daily_reference.parquet")
    parser.add_argument("--output", default="result/task1/task1-coursework-v1")
    args = parser.parse_args()
    train(args.features, args.daily, args.output)


if __name__ == "__main__":
    main()
