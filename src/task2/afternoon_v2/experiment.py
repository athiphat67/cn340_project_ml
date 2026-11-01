"""Registered baseline-gain research; never reopen the old reserved interval."""

import argparse
from datetime import datetime, timezone
from importlib import metadata
import json
from pathlib import Path
import platform

import joblib
import numpy as np
import pandas as pd
from threadpoolctl import threadpool_limits
import yaml

from src.task2.afternoon.audit import sha256
from src.task2.afternoon.contract import ContractError
from src.task2.afternoon.experiment import blocked_bootstrap

from .dataset import prepare, quality_report
from .policy import NotUpPredictor, fit_policy, replay_policy, training_prefix
from .protocol import load_protocol
from .selection import score_predictions, select_inner


def save_json(path, value):
    Path(path).write_text(json.dumps(value, indent=2), encoding="utf-8")


def summarize(rows, settings):
    y = rows.target_up.to_numpy(dtype=int)
    predicted = rows.predicted_up.to_numpy(dtype=int)
    correct, base = (y == predicted).astype(float), (y == 0).astype(float)
    # Thresholds differ across outer folds; class metrics use recorded answers.
    score = score_predictions(y, predicted.astype(float), .5)
    score["brier"] = float(np.square(rows.probability_up.to_numpy()-y).mean())
    p = np.clip(rows.probability_up.to_numpy(), 1e-15, 1-1e-15)
    score["log_loss"] = float(-np.mean(y*np.log(p)+(1-y)*np.log(1-p)))
    interval = blocked_bootstrap(correct, base, settings["evaluation"])
    score.update(interval)
    score["delta_baseline_accuracy_ci95"] = interval["delta_majority_accuracy_ci95"]
    score["majority_accuracy"] = score["baseline_accuracy"]
    score["always_not_up_accuracy"] = score["baseline_accuracy"]
    score["numeric_win_over_baseline"] = bool(score["delta_accuracy"] > 0)
    fold_gains = [float(((g.target_up == g.predicted_up).astype(int)-(g.target_up == 0).astype(int)).mean())
                  for _, g in rows.groupby("fold", sort=True)]
    score["outer_fold_gains"] = fold_gains
    score["positive_outer_folds"] = sum(g > 0 for g in fold_gains)
    score["practical_gain_goal_met"] = bool(score["delta_accuracy"] >= settings["goal"]["practical_gain"])
    score["descriptive_evidence_gate_met"] = bool(score["practical_gain_goal_met"] and
        score["positive_outer_folds"] >= settings["goal"]["positive_outer_folds"] and
        score["delta_baseline_accuracy_ci95"][0] > 0)
    score["independent_confirmation"] = False
    return score


def make_bundle(data, symbol, selection, policies, groups, settings, contract, config):
    definitions = {p["id"]: p for p in policies}
    # Cutoff follows the final observed Development date; registered gap stays.
    cutoff = data.trade_date.max()+pd.Timedelta(days=1)
    components, evidence, columns = [], [], []
    for member in selection["members"]:
        predictor, info = fit_policy(data, symbol, cutoff, definitions[member], groups, settings)
        components.append({"columns": predictor.columns, "models": [predictor],
                           "fit_warnings": predictor.component["fit_warnings"]})
        evidence.append(info)
        columns.extend(predictor.columns)
    constant = not components
    if constant:
        components.append({"columns": [], "models": [NotUpPredictor()], "fit_warnings": []})
    monthly = any(definitions[member]["monthly_refit"] for member in selection["members"])
    return {"symbol": symbol, "selection": selection, "components": components,
            "threshold": selection["threshold"], "feature_columns": list(dict.fromkeys(columns)),
            "constant_prediction": 0 if constant else None,
            "status": "PROVISIONAL_RESEARCH_ONLY", "actual_auction_open_verified": False,
            "fit_max_date": max((r["training_max_date"] for r in evidence), default=str(data.trade_date.max().date())),
            "selection_max_date": str(data.trade_date.max().date()),
            # Selection also learns from labels, including the final gap date.
            "training_max_date": str(data.trade_date.max().date()),
            "timezone": contract.settings["timezone"],
            "prediction_deadline_exclusive": contract.settings["prediction_deadline_exclusive"],
            "morning_end": contract.settings["morning_end"],
            "minimum_morning_bars": contract.settings["minimum_morning_bars"],
            "config_sha256": sha256(Path(config)), "fit_evidence": evidence,
            "test_evaluated": False, "live_ready": False,
            "monthly_refit_required": monthly,
            "next_scheduled_refit": str((cutoff+pd.offsets.MonthBegin(1)).date()) if monthly else None}


def run(config, output=None):
    config = Path(config).resolve()
    contract, settings, policies = load_protocol(config)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    output = Path(output) if output else contract.root/settings["output_root"]/stamp
    output.mkdir(parents=True, exist_ok=False)
    snapshot = output/"source_snapshot"
    source_hashes = {}
    for package in ("afternoon", "afternoon_v2"):
        for source in (contract.root/"src/task2"/package).glob("*.py"):
            target = snapshot/package/source.name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(source.read_bytes())
            source_hashes[str(source.relative_to(contract.root))] = sha256(source)
    registered_configs = [config, Path(settings["base_experiment_path"]), Path(settings["base_contract_path"])]
    registration = {"registered_at_utc": datetime.now(timezone.utc).isoformat(),
                    "approval": settings["approval"], "goal": settings["goal"], "policies": policies,
                    "ensemble_policy": settings["registered_search"]["ensemble_distinct_families"],
                    "evaluation": settings["evaluation"], "source_sha256": source_hashes,
                    "config_sha256": {str(p): sha256(p) for p in registered_configs},
                    "package_versions": {p: metadata.version(p) for p in
                                         ("numpy", "pandas", "scikit-learn", "catboost", "joblib", "pyarrow", "PyYAML")},
                    "python": platform.python_version(), "protected_start": str(contract.date("protected_start").date()),
                    "test_accessed": False, "score_status": settings["evaluation"]["score_status"]}
    save_json(output/"registration.json", registration)
    (output/"config_snapshot.yaml").write_text(yaml.safe_dump(settings, sort_keys=False), encoding="utf-8")
    data, ledger, manifest, groups = prepare(contract, settings)
    save_json(output/"population_manifest.json", manifest)
    save_json(output/"feature_groups.json", groups)
    data.to_parquet(output/"dataset.parquet", index=False)
    ledger.to_csv(output/"eligibility_ledger.csv", index=False)
    previous = contract.root/"outputs/task2/afternoon-provisional/20261027T045109992192Z/development_predictions.csv"
    save_json(output/"quality_and_old_errors.json", quality_report(data, contract, previous))
    predictions, fixed, selections, final_selections = [], [], [], {}
    with threadpool_limits(limits=settings["threads"]):
        for symbol in contract.settings["symbols"]:
            for fold, window in enumerate(settings["evaluation"]["outer_windows"], 1):
                start, end = pd.Timestamp(window["start"]), pd.Timestamp(window["end_exclusive"])
                past = data.loc[data.trade_date < start]
                rows = data.loc[(data.symbol == symbol) & (data.trade_date >= start) & (data.trade_date < end)]
                if rows.empty:
                    raise ContractError("Empty outer evaluation window")
                print(f"{symbol} fold {fold}: select from {len(policies)} policies + ensemble, {len(rows)} outer days", flush=True)
                selection = select_inner(past, symbol, policies, groups, settings)
                selections.append({"symbol": symbol, "fold": fold, "window": window, **selection})
                save_json(output/"inner_selections.json", selections)
                probabilities = {}
                candidates = {c["id"]: c for c in selection["candidates"]}
                for policy in policies:
                    probability, fits = replay_policy(data, symbol, rows, policy, groups, settings, start)
                    probabilities[policy["id"]] = probability
                    candidate = candidates[policy["id"]]
                    for (_, row), p in zip(rows.iterrows(), probability):
                        fixed.append({"symbol": symbol, "trade_date": row.trade_date, "fold": fold,
                                      "candidate": policy["id"], "target_up": int(row.target_up),
                                      "probability_up": float(p), "threshold": candidate["threshold"],
                                      "predicted_up": int(p >= candidate["threshold"])})
                    save_json(output/f"{symbol}_fold{fold}_{policy['id']}_fits.json", fits)
                chosen = selection["selected"]
                probability = (np.mean([probabilities[name] for name in chosen["members"]], axis=0)
                               if chosen["members"] else np.zeros(len(rows)))
                # Baseline controls are fixed before the evaluated period.
                control_policy = policies[0]
                control_training = training_prefix(data, symbol, start, control_policy, settings)
                majority = int(control_training.target_up.mean() > .5)
                logistic_control = probabilities[policies[0]["id"]]
                for (_, row), p, lp in zip(rows.iterrows(), probability, logistic_control):
                    predictions.append({"symbol": symbol, "trade_date": row.trade_date, "fold": fold,
                                        "target_up": int(row.target_up), "probability_up": float(p),
                                        "threshold": chosen["threshold"], "predicted_up": int(p >= chosen["threshold"]),
                                        "majority_prediction": 0, "past_majority_prediction": majority,
                                        "logistic_control_prediction": int(lp >= .5),
                                        "selected": chosen["id"], "status": settings["evaluation"]["score_status"]})
                result = score_predictions(rows.target_up.to_numpy(dtype=int), probability, chosen["threshold"])
                print(f"{symbol} fold {fold}: {chosen['id']}; Accuracy {result['accuracy']:.4f}, gain {result['delta_accuracy']:+.4f}", flush=True)
                pd.DataFrame(predictions).to_csv(output/"development_predictions.csv", index=False)
                pd.DataFrame(fixed).to_csv(output/"fixed_policy_predictions.csv", index=False)
            print(f"{symbol}: final selection using chronological inner validation only", flush=True)
            final = select_inner(data, symbol, policies, groups, settings)
            final_selections[symbol] = final
            save_json(output/f"{symbol}_final_inner_selection.json", final)
            bundle = make_bundle(data, symbol, final["selected"], policies, groups, settings, contract, config)
            joblib.dump(bundle, output/f"{symbol}_v2_provisional.joblib")
    pred = pd.DataFrame(predictions)
    summaries = {symbol: summarize(g.sort_values("trade_date"), settings) for symbol, g in pred.groupby("symbol", sort=True)}
    monthly = pred.assign(month=pd.to_datetime(pred.trade_date).dt.strftime("%Y-%m"),
                          correct=pred.target_up.eq(pred.predicted_up), base_correct=pred.target_up.eq(0))
    monthly.groupby(["symbol", "month"]).agg(n=("correct", "size"), accuracy=("correct", "mean"), baseline=("base_correct", "mean")).to_csv(output/"monthly_accuracy.csv")
    pd.DataFrame([{ "symbol": symbol, "fold": int(fold), **score_predictions(g.target_up.to_numpy(), g.probability_up.to_numpy(), float(g.threshold.iloc[0]))}
                  for (symbol, fold), g in pred.groupby(["symbol", "fold"])]).to_json(output/"fold_metrics.json", orient="records", indent=2)
    diagnostics = []
    for (symbol, candidate), g in pd.DataFrame(fixed).groupby(["symbol", "candidate"], sort=True):
        diagnostics.append({"symbol": symbol, "candidate": candidate, **summarize(g, settings)})
    save_json(output/"fixed_policy_development_diagnostics.json", diagnostics)
    reliability = []
    for symbol, g in pred.groupby("symbol", sort=True):
        for lo, hi in zip([0., .2, .4, .6, .8], [.2, .4, .6, .8, 1.000001]):
            b = g.loc[(g.probability_up >= lo) & (g.probability_up < hi)]
            reliability.append({"symbol": symbol, "lower": lo, "upper": min(1., hi), "n": len(b),
                                "mean_probability": None if b.empty else float(b.probability_up.mean()),
                                "up_share": None if b.empty else float(b.target_up.mean())})
    save_json(output/"selected_reliability.json", reliability)
    for name, digest in source_hashes.items():
        if sha256(contract.root/name) != digest:
            raise ContractError(f"Source changed during experiment: {name}")
    for name, digest in registration["config_sha256"].items():
        if sha256(Path(name)) != digest:
            raise ContractError("Configuration changed during experiment")
    result = {"status": settings["evaluation"]["score_status"], "summary": summaries,
              "test_evaluated": False, "protected_test_accessed": False,
              "actual_auction_open_verified": False, "live_ready": False,
              "goal": settings["goal"], "registration_sha256": sha256(output/"registration.json"),
              "final_selection": {s: v["selected"]["id"] for s, v in final_selections.items()},
              "population_manifest": manifest, "output": str(output.resolve())}
    save_json(output/"results.json", result)
    save_json(output/"checksums.json", {str(p.relative_to(output)): sha256(p) for p in output.rglob("*") if p.is_file()})
    print(json.dumps({"output": str(output.resolve()), "summary": summaries}, indent=2), flush=True)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", required=True)
    parser.add_argument("--output")
    args = parser.parse_args()
    run(args.config, args.output)


if __name__ == "__main__":
    main()
