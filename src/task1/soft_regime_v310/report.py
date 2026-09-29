"""Paired inference, mixture limits, and independent gate replay."""
from __future__ import annotations

import json
import numpy as np
import pandas as pd

from ..auxiliary_controlled_v391.model import assert_cohort
from ..minute_research.data import sha256, write_json
from ..v2.statistics import classification_metrics, moving_block_bootstrap_difference, holm_adjust
from .gate import fit_gate, apply_gate
from .run import state_values


def build(config, output):
    complete = json.loads((output / "training_complete.json").read_text())
    for name, digest in complete["artifact_sha256"].items():
        if sha256(output / name) != digest:
            raise ValueError(f"Training artifact changed: {name}")
    oof = pd.read_csv(output / "oof_predictions.csv", parse_dates=["trade_date"])
    metrics, folds, comparisons, complementarity = [], [], [], []
    for (symbol, scenario), part in oof.groupby(["symbol", "scenario"]):
        metrics.append({"symbol": symbol, "scenario": scenario, "rows": len(part),
                        **classification_metrics(part.target, part.probability_odd, threshold=config["threshold"])})
        for fold, sub in part.groupby("fold"):
            folds.append({"symbol": symbol, "scenario": scenario, "fold": fold,
                          **classification_metrics(sub.target, sub.probability_odd, threshold=config["threshold"])})
    metrics, folds = pd.DataFrame(metrics), pd.DataFrame(folds)
    for symbol in config["symbols"]:
        parts = {name: part.sort_values("trade_date") for name, part in oof.loc[oof.symbol == symbol].groupby("scenario")}
        a, b = parts["binary_fixed"], parts["movement_fixed"]
        assert_cohort(a, b)
        ya = a.probability_odd.to_numpy() >= config["threshold"]
        yb = b.probability_odd.to_numpy() >= config["threshold"]
        y = a.target.to_numpy()
        complementarity.append({"symbol": symbol, "rows": len(a),
            "disagreement_fraction": float(np.mean(ya != yb)),
            "both_wrong_fraction": float(np.mean((ya != y) & (yb != y))),
            "hindsight_pair_upper_bound": float(np.mean((ya == y) | (yb == y))),
            "warning": "Unattainable hindsight bound for convex mixtures of THESE TWO predictions only; not a learned model or a ceiling for other models."})
        for baseline in ["control_v3", "equal_blend"]:
            a, b = parts["soft_gate"], parts[baseline]
            assert_cohort(a, b)
            for metric in ["accuracy", "balanced_accuracy"]:
                print(f"paired {symbol} soft_gate vs {baseline}: {metric}", flush=True)
                result = moving_block_bootstrap_difference(
                    a.target.to_numpy(), a.probability_odd.to_numpy(), b.probability_odd.to_numpy(),
                    candidate_threshold=config["threshold"], baseline_threshold=config["threshold"],
                    metric=metric, repeats=config["bootstrap_repeats"], block_rows=config["bootstrap_block_rows"],
                    random_seed=config["seed"])
                fa = folds.loc[(folds.symbol == symbol) & (folds.scenario == "soft_gate")].set_index("fold")[metric]
                fb = folds.loc[(folds.symbol == symbol) & (folds.scenario == baseline)].set_index("fold")[metric]
                comparisons.append({"symbol": symbol, "baseline": baseline, "candidate": "soft_gate",
                                    "metric": metric, "positive_folds": int((fa-fb > 0).sum()), **result})
    comparisons = pd.DataFrame(comparisons)
    comparisons["p_holm"] = holm_adjust(comparisons.p_value_one_sided.to_numpy())
    for name, frame in [("metrics.csv", metrics), ("fold_metrics.csv", folds),
                         ("paired_comparisons.csv", comparisons), ("complementarity.csv", pd.DataFrame(complementarity))]:
        frame.to_csv(output / name, index=False)
    primary = metrics.loc[metrics.scenario == "soft_gate"]
    evidence = comparisons.loc[(comparisons.baseline == "control_v3") & (comparisons.metric == "balanced_accuracy")]
    goal = bool(primary.accuracy.ge(.70).all())
    gate = bool(evidence.difference.ge(config["minimum_paired_ba_gain"]).all()
                and evidence.ci_lower_95.gt(0).all()
                and evidence.positive_folds.ge(config["minimum_positive_folds"]).all()
                and evidence.p_holm.le(config["maximum_holm_p"]).all())
    decision = {"status": "RESEARCH_GATE_PASS" if gate else "NO_GO_V310",
                "accuracy_70_reached_both_symbols": goal, "paired_gate_passed": gate,
                "sealed_test_scored": False, "model_promoted": False}
    write_json(output / "decision.json", decision)
    lines = ["# V3.10: state-dependent mixture of fixed learners", "",
             "Binary parity and absolute movement forests are fixed before training. The gate uses chronological "
             "inner OOF predictions from these fixed learners; no base-learner selection uses the gate labels. "
             "Gate state is log(1+30-minute variation) and minute coverage. Shrinkage pulls weights toward 50/50.", "",
             "| Symbol | Method | Accuracy | Balanced accuracy | AUC |",
             "|---|---|---:|---:|---:|"]
    for row in metrics.itertuples():
        lines.append(f"| {row.symbol} | {row.scenario} | {row.accuracy:.2%} | {row.balanced_accuracy:.2%} | {row.roc_auc:.4f} |")
    for row in complementarity:
        lines += ["", f"{row['symbol']} pair disagreement: {row['disagreement_fraction']:.2%}; "
                  f"hindsight pair upper bound: {row['hindsight_pair_upper_bound']:.2%}. " + row["warning"]]
    lines += ["", f"Decision: {decision['status']}. 70% both symbols: {goal}.",
              "All results remain exploratory development results after repeated research. Sealed Test untouched; no model promoted."]
    (output / "REPORT.md").write_text("\n".join(lines)+"\n", encoding="utf-8")


def verify(config, config_path, root, output):
    checks = []
    def check(condition, name):
        if not condition:
            raise AssertionError(name)
        checks.append(name)
    manifest = json.loads((output / "run_manifest.json").read_text())
    check(sha256(config_path) == manifest["config_sha256"], "config pin")
    for group in ["input_sha256", "source_sha256"]:
        for name, digest in manifest[group].items():
            check(sha256(root / name) == digest, f"{group}: {name}")
    complete = json.loads((output / "training_complete.json").read_text())
    for name, digest in complete["artifact_sha256"].items():
        check(sha256(output / name) == digest, f"artifact pin: {name}")
    features = pd.read_parquet(root / config["features"])
    check(features.trade_date.lt(pd.Timestamp(config["sealed_start"])).all(), "presealed features")
    check((features.max_used_end <= features.cutoff).all(), "feature cutoff")
    oof = pd.read_csv(output / "oof_predictions.csv", parse_dates=["trade_date"])
    ref = pd.read_csv(root / config["reference"] / "oof_predictions.csv", parse_dates=["trade_date"])
    ref = ref.loc[ref.scenario == "nested_joint"].sort_values(["symbol", "fold", "trade_date"])
    for name, part in oof.groupby("scenario"):
        part = part.sort_values(["symbol", "fold", "trade_date"])
        assert_cohort(part, ref)
        check(len(part) == 600, f"{name}: 600 exact paired rows")
        if name == "control_v3":
            check(np.allclose(part.probability_odd, ref.probability_odd, rtol=0, atol=1e-12), "V3 replay")
    check(oof.trade_date.lt(pd.Timestamp(config["sealed_start"])).all(), "presealed OOF")
    check(np.isfinite(oof.probability_odd).all() and oof.probability_odd.between(0, 1).all(), "valid probabilities")
    check(oof.threshold.eq(config["threshold"]).all(), "locked threshold")
    inner = pd.read_csv(output / "inner_predictions.csv", parse_dates=["trade_date"])
    ledger = pd.read_csv(output / "fit_ledger.csv", parse_dates=["train_end", "valid_start"])
    check((ledger.train_end < ledger.valid_start).all(), "base OOF chronology")
    for (symbol, fold), part in inner.groupby(["symbol", "fold"]):
        predictions = oof.loc[(oof.symbol == symbol) & (oof.fold == fold)]
        a = predictions.loc[predictions.scenario == "binary_fixed"].sort_values("trade_date")
        b = predictions.loc[predictions.scenario == "movement_fixed"].sort_values("trade_date")
        states = features.loc[features.symbol == symbol].set_index("trade_date").loc[pd.DatetimeIndex(a.trade_date)]
        check(part.trade_date.max() < a.trade_date.min(), f"{symbol}/{fold}: gate chronology")
        for name, constant in [("constant_gate", True), ("soft_gate", False)]:
            model = fit_gate(state_values(part), part.p_binary, part.p_movement, part.target, config, constant=constant)
            p, w = apply_gate(model, state_values(states), a.probability_odd, b.probability_odd)
            actual = predictions.loc[predictions.scenario == name].sort_values("trade_date")
            check(np.allclose(p, actual.probability_odd, rtol=0, atol=1e-9), f"{symbol}/{fold}/{name}: gate replay")
            check(((w >= config["minimum_component_weight"]) & (w <= 1-config["minimum_component_weight"])).all(), "weight bounds")
            check(((p >= np.minimum(a.probability_odd.to_numpy(), b.probability_odd.to_numpy())-1e-12)
                    & (p <= np.maximum(a.probability_odd.to_numpy(), b.probability_odd.to_numpy())+1e-12)).all(), "convex mixture")
        equal = predictions.loc[predictions.scenario == "equal_blend"].sort_values("trade_date")
        check(np.allclose(equal.probability_odd, .5*(a.probability_odd.to_numpy()+b.probability_odd.to_numpy()), rtol=0, atol=1e-12), "equal blend replay")
    metrics = pd.read_csv(output / "metrics.csv")
    for (symbol, scenario), part in oof.groupby(["symbol", "scenario"]):
        measured = classification_metrics(part.target, part.probability_odd, threshold=config["threshold"])
        reported = metrics.loc[(metrics.symbol == symbol) & (metrics.scenario == scenario)].iloc[0]
        check(all(abs(measured[k]-reported[k])<1e-12 for k in measured), f"{symbol}/{scenario}: metric replay")
    decision = json.loads((output / "decision.json").read_text())
    check(not decision["sealed_test_scored"] and not decision["model_promoted"], "no promotion or sealed score")
    write_json(output / "verification.json", {"passed": True, "check_count": len(checks), "checks": checks, "sealed_test_scored": False})
    print(f"V3.10 verification: {len(checks)} checks passed")
