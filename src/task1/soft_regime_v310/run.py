"""Generate chronological base OOF probabilities and fit a fixed soft gate."""
from __future__ import annotations

import argparse
import json
import platform
from pathlib import Path

import numpy as np
import pandas as pd
import sklearn
import yaml
from threadpoolctl import threadpool_limits

from ..auxiliary_controlled_v391.model import assert_cohort
from ..minute_research.data import sha256, write_json
from ..movement_target_v36.validation import attach_movement_labels, component_predictions
from ..pooled_flip_v3.validation import _inner_boundaries, _scenario_train
from .gate import fit_gate, apply_gate


def state_values(frame):
    return np.column_stack([np.log1p(frame.variation_30.to_numpy(dtype=float)),
                            frame.coverage_30.to_numpy(dtype=float)])


def source_pins(root):
    files = list(Path(__file__).parent.glob("*.py"))
    files += [root / path for path in [
        "src/task1/auxiliary_controlled_v391/model.py",
        "src/task1/movement_target_v36/validation.py", "src/task1/movement_target_v36/models.py",
        "src/task1/pooled_flip_v3/models.py", "src/task1/pooled_flip_v3/validation.py",
        "src/task1/pooled_flip_v3/features.py", "src/task1/v2/statistics.py",
        "src/task1/v2/features.py", "src/task1/minute_research/data.py",
    ]]
    return {str(p.relative_to(root)): sha256(p) for p in files}


def train(config, root, output):
    frame = pd.read_parquet(root / config["features"])
    daily = pd.read_parquet(root / config["daily"])
    if (frame.trade_date >= pd.Timestamp(config["sealed_start"])).any() or (daily.trade_date >= pd.Timestamp(config["sealed_start"])).any():
        raise ValueError("Sealed data present")
    if not (frame.max_used_end <= frame.cutoff).all():
        raise ValueError("Feature cutoff violated")
    if not frame.cutoff.dt.strftime("%H:%M").eq(config["cutoff"]).all():
        raise ValueError("Final task cutoff changed")
    frame = attach_movement_labels(frame, daily)
    reference = root / config["reference"]
    frozen = json.loads((reference / "frozen_config.json").read_text())
    outer = pd.read_csv(reference / "locked_outer_folds.csv", parse_dates=["train_end"])
    cohort = pd.read_csv(reference / "locked_evaluation_dates.csv", parse_dates=["trade_date"])
    control = pd.read_csv(reference / "oof_predictions.csv", parse_dates=["trade_date"])
    control = control.loc[control.scenario == "nested_joint"]
    rows, inner_rows, ledger, gates, weights = [], [], [], [], []
    with threadpool_limits(limits=1):
        for boundary in outer.itertuples():
            symbol, fold = boundary.symbol, int(boundary.fold)
            print(f"{symbol} fold {fold}: fixed learners + inner-OOF gate", flush=True)
            stock = frame.loc[frame.symbol == symbol].sort_values("trade_date")
            primary = stock.loc[(stock.trade_date >= pd.Timestamp(frozen["history_starts"]["short"]))
                                & (stock.trade_date <= boundary.train_end)]
            parts = []
            for inner_fold, (end, dates) in enumerate(_inner_boundaries(primary, frozen)):
                training = _scenario_train(frame, config["scenario"], symbol, end, frozen)
                valid = stock.loc[stock.trade_date.isin(dates)].copy()
                if len(valid) != len(dates) or training.trade_date.max() >= valid.trade_date.min():
                    raise ValueError("Inner chronology/cohort violation")
                probabilities, converged = component_predictions(training, valid, config["scenario"],
                    config["model"], frozen, config["components"])
                if not all(converged.values()):
                    raise ValueError("Base learner did not converge")
                valid["p_binary"], valid["p_movement"] = probabilities["control"], probabilities["absolute_movement"]
                valid["inner_fold"] = inner_fold
                parts.append(valid)
                ledger.append({"symbol": symbol, "fold": fold, "inner_fold": inner_fold,
                               "train_end": training.trade_date.max(), "valid_start": valid.trade_date.min(),
                               "valid_end": valid.trade_date.max(), "train_rows": len(training)})
            inner = pd.concat(parts).sort_values("trade_date")
            test_dates = cohort.loc[(cohort.symbol == symbol) & (cohort.fold == fold), "trade_date"]
            test = stock.set_index("trade_date", drop=False).loc[pd.DatetimeIndex(test_dates)].copy()
            test["fold"] = fold
            baseline = control.loc[(control.symbol == symbol) & (control.fold == fold)].sort_values("trade_date")
            assert_cohort(test, baseline)
            if inner.trade_date.max() >= test.trade_date.min():
                raise ValueError("Gate fit reaches outer dates")
            # Fixed learners were declared before training: no model selection used any inner label.
            fitted_gates = {name: fit_gate(state_values(inner), inner.p_binary, inner.p_movement,
                                           inner.target, config, constant=constant)
                            for name, constant in [("constant_gate", True), ("soft_gate", False)]}
            training = _scenario_train(frame, config["scenario"], symbol, boundary.train_end, frozen)
            if training.trade_date.max() >= test.trade_date.min():
                raise ValueError("Outer chronology violation")
            probability, converged = component_predictions(training, test, config["scenario"],
                config["model"], frozen, config["components"])
            if not all(converged.values()):
                raise ValueError("Outer fit failed")
            a, b = probability["control"], probability["absolute_movement"]
            outputs = {"binary_fixed": a, "movement_fixed": b, "equal_blend": .5*(a+b),
                       "control_v3": baseline.probability_odd.to_numpy()}
            for name, model in fitted_gates.items():
                outputs[name], w = apply_gate(model, state_values(test), a, b)
                gates.append({"symbol": symbol, "fold": fold, "gate": name,
                              "beta": model["beta"].tolist(), "gate_train_start": str(inner.trade_date.min()),
                              "gate_train_end": str(inner.trade_date.max()), "outer_test_start": str(test.trade_date.min()),
                              "objective": model["objective"], "rows": len(inner)})
                for row, weight in zip(test.itertuples(), w, strict=True):
                    weights.append({"symbol": symbol, "fold": fold, "trade_date": row.trade_date,
                                    "gate": name, "binary_weight": float(weight)})
            for row in inner.itertuples():
                inner_rows.append({"symbol": symbol, "fold": fold, "inner_fold": row.inner_fold,
                    "trade_date": row.trade_date, "target": int(row.target),
                    "p_binary": row.p_binary, "p_movement": row.p_movement,
                    "variation_30": row.variation_30, "coverage_30": row.coverage_30})
            for name, values in outputs.items():
                for row, p in zip(test.itertuples(), values, strict=True):
                    rows.append({"symbol": symbol, "fold": fold, "trade_date": row.trade_date,
                        "target": int(row.target), "cutoff_parity": int(row.cutoff_parity),
                        "scenario": name, "probability_odd": float(p), "threshold": config["threshold"]})
    outputs = {"oof_predictions.csv": rows, "inner_predictions.csv": inner_rows,
               "fit_ledger.csv": ledger, "outer_weights.csv": weights}
    for name, records in outputs.items():
        pd.DataFrame(records).to_csv(output / name, index=False)
    write_json(output / "gates.json", gates)
    write_json(output / "training_complete.json", {"sealed_test_scored": False,
        "artifact_sha256": {name: sha256(output / name) for name in [*outputs, "gates.json"]}})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", default="configs/task1_soft_regime_v310.yaml")
    parser.add_argument("--stage", choices=["train", "report", "verify"], required=True)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[3]
    path = root / args.config
    config = yaml.safe_load(path.read_text(encoding="utf-8"))
    if (config["sealed_start"], config["cutoff"], config["threshold"]) != ("2026-06-12", "15:45", .5):
        raise ValueError("Frozen task boundary changed")
    if config["gate_state"] != ["log1p_variation_30", "coverage_30"]:
        raise ValueError("Unsupported gate states")
    for name, digest in config["input_pins"].items():
        if sha256(root / name) != digest:
            raise ValueError(f"Input changed: {name}")
    output = root / config["output"]
    if args.stage == "train":
        output.mkdir(parents=True, exist_ok=False)
        write_json(output / "frozen_config.json", config)
        write_json(output / "run_manifest.json", {"config_sha256": sha256(path),
            "source_sha256": source_pins(root), "input_sha256": config["input_pins"],
            "python": platform.python_version(), "sklearn": sklearn.__version__, "sealed_test_scored": False})
        train(config, root, output)
    else:
        from .report import build, verify
        if args.stage == "report":
            build(config, output)
        else:
            verify(config, path, root, output)


if __name__ == "__main__":
    main()
