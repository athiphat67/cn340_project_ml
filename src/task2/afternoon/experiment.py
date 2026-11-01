"""Nested chronological proxy-reference research; no protected Test access."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from importlib import metadata
from pathlib import Path
import platform

import joblib
import numpy as np
import pandas as pd
from sklearn.metrics import accuracy_score, balanced_accuracy_score, brier_score_loss, confusion_matrix, f1_score, log_loss
from sklearn.model_selection import TimeSeriesSplit
from threadpoolctl import threadpool_limits
import yaml

from .audit import sha256
from .contract import ContractError
from .models import component_probability, fit_component
from .provisional import load_experiment, prepare_dataset


def metrics(y, probability, threshold: float) -> dict:
    y = np.asarray(y, dtype=int)
    p = np.asarray(probability, dtype=float)
    predicted = (p >= threshold).astype(int)
    return {"n": len(y), "accuracy": float(accuracy_score(y, predicted)),
            "balanced_accuracy": float(balanced_accuracy_score(y, predicted)),
            "f1_up": float(f1_score(y, predicted, zero_division=0)),
            "predicted_up_share": float(predicted.mean()), "actual_up_share": float(y.mean()),
            "brier": float(brier_score_loss(y, p)),
            "log_loss": float(log_loss(y, np.clip(p, 1e-15, 1-1e-15), labels=[0, 1])),
            "confusion_matrix": confusion_matrix(y, predicted, labels=[0, 1]).tolist()}


def choose_threshold(y, probability, grid: list[float]) -> tuple[float, dict]:
    scored = [(float(t), metrics(y, probability, float(t))) for t in grid]
    return max(scored, key=lambda item: (item[1]["accuracy"], item[1]["balanced_accuracy"], -abs(item[0] - .5), -item[0]))


def select_inner(X: pd.DataFrame, y: np.ndarray, columns: list[str], settings: dict) -> dict:
    """Select only from past training data; outer inputs are not arguments."""
    e = settings["evaluation"]
    splits = list(TimeSeriesSplit(n_splits=e["inner_splits"], test_size=e["inner_validation_sessions"],
                                 gap=e["gap_sessions"]).split(X))
    if min(len(tr) for tr, _ in splits) < e["minimum_training_sessions"]:
        raise ContractError("Too few inner-training sessions for the registered experiment")
    valid_indices = np.concatenate([va for _, va in splits])
    truth = np.asarray(y)[valid_indices]
    probabilities, results = {}, []
    for candidate in settings["candidates"]:
        values, fit_warnings = [], []
        for tr, va in splits:
            component = fit_component(candidate, X.iloc[tr], np.asarray(y)[tr], columns, settings)
            values.append(component_probability(component, X.iloc[va]))
            fit_warnings.extend(component["fit_warnings"])
        probability = np.concatenate(values)
        threshold, score = choose_threshold(truth, probability, e["threshold_grid"])
        probabilities[candidate["id"]] = probability
        results.append({"id": candidate["id"], "family": candidate["family"], "members": [candidate["id"]],
                        "threshold": threshold, "inner_metrics": score,
                        "fit_warning_count": len(fit_warnings), "fit_warning_examples": list(dict.fromkeys(fit_warnings))[:3]})
    rank = lambda r: (r["inner_metrics"]["accuracy"], r["inner_metrics"]["balanced_accuracy"],
                      -r["inner_metrics"]["brier"])
    ensemble = settings["ensemble"]
    if ensemble["enabled"]:
        families, members = set(), []
        for result in sorted(results, key=rank, reverse=True):
            if result["family"] == "majority" and not ensemble["include_majority"]:
                continue
            if result["family"] not in families:
                families.add(result["family"])
                members.append(result["id"])
            if len(members) == ensemble["maximum_distinct_families"]:
                break
        if len(members) >= 2:
            probability = np.mean([probabilities[name] for name in members], axis=0)
            threshold, score = choose_threshold(truth, probability, e["threshold_grid"])
            results.append({"id": "inner_selected_ensemble", "family": "ensemble", "members": members,
                            "threshold": threshold, "inner_metrics": score, "fit_warning_count": 0,
                            "fit_warning_examples": []})
    chosen = max(results, key=rank)
    return {"selected": chosen, "candidates": results, "inner_validation_positions": valid_indices.tolist()}


def fit_selection(selection: dict, X, y, columns: list[str], settings: dict) -> dict:
    definitions = {c["id"]: c for c in settings["candidates"]}
    components = [fit_component(definitions[name], X, y, columns, settings) for name in selection["members"]]
    return {"selection": selection, "components": components, "threshold": selection["threshold"]}


def selection_probability(fitted: dict, X) -> np.ndarray:
    return np.mean([component_probability(c, X) for c in fitted["components"]], axis=0)


def blocked_bootstrap(correct: np.ndarray, baseline_correct: np.ndarray, settings: dict) -> dict:
    """Describe time-dependent uncertainty; it is not a post-search p-value."""
    rng = np.random.default_rng(settings["bootstrap_seed"])
    n, block = len(correct), settings["bootstrap_block_sessions"]
    if n == 0:
        raise ContractError("No evaluation predictions")
    accuracy, difference = [], []
    for _ in range(settings["bootstrap_repeats"]):
        starts = rng.integers(0, n, size=int(np.ceil(n / block)))
        indices = ((starts[:, None] + np.arange(block)) % n).ravel()[:n]
        accuracy.append(np.mean(correct[indices]))
        difference.append(np.mean(correct[indices] - baseline_correct[indices]))
    return {"accuracy_ci95": np.quantile(accuracy, [.025, .975]).tolist(),
            "delta_majority_accuracy_ci95": np.quantile(difference, [.025, .975]).tolist(),
            "block_sessions": block, "repeats": settings["bootstrap_repeats"]}


def run(config: str | Path, output: str | Path | None = None) -> dict:
    contract, settings = load_experiment(config)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    output = Path(output) if output else contract.root / settings["output_root"] / stamp
    if output.exists():
        raise FileExistsError(f"Refusing to overwrite experiment: {output}")
    dataset, ledger, manifest = prepare_dataset(config)
    if settings.get("sequence", {}).get("enabled", False):
        from .sequence import add_sequences
        dataset, sequence_columns = add_sequences(dataset, contract, settings["sequence"]["bin_minutes"])
        manifest["base_features"] = list(manifest["features"])
        manifest["features"] = [*manifest["features"], *sequence_columns]
        manifest["sequence"] = settings["sequence"]
    if settings.get("context", {}).get("enabled", False):
        from .context import add_context
        dataset, context_columns, context_evidence = add_context(dataset, contract, settings["context"])
        manifest["features"] = [*manifest["features"], *context_columns]
        manifest["context"] = context_evidence
    output.mkdir(parents=True, exist_ok=False)
    snapshot = output / "source_snapshot"
    snapshot.mkdir()
    source_hashes = {}
    for file in Path(__file__).parent.glob("*.py"):
        (snapshot / file.name).write_bytes(file.read_bytes())
        source_hashes[file.name] = sha256(file)
    (output / "config_snapshot.yaml").write_text(yaml.safe_dump(settings, sort_keys=False), encoding="utf-8")
    (output / "population_manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    ledger.to_csv(output / "eligibility_ledger.csv", index=False)
    dataset.to_parquet(output / "provisional_dataset.parquet", index=False)
    columns = manifest["features"]
    predictions, fold_metrics, selections, individual_scores = [], [], [], []
    summaries = {}
    with threadpool_limits(limits=settings["threads"]):
        for symbol in contract.settings["symbols"]:
            rows = dataset.loc[dataset.symbol == symbol].sort_values("trade_date").reset_index(drop=True)
            X, y = rows[columns], rows.target_up.to_numpy(dtype=int)
            for fold, window in enumerate(settings["evaluation"]["outer_windows"], 1):
                start, end = pd.Timestamp(window["start"]), pd.Timestamp(window["end_exclusive"])
                tr = np.flatnonzero((rows.trade_date < start).to_numpy())
                gap = settings["evaluation"]["gap_sessions"]
                tr = tr[:-gap] if gap else tr
                va = np.flatnonzero(((rows.trade_date >= start) & (rows.trade_date < end)).to_numpy())
                if not len(va) or not len(tr):
                    raise ContractError("An outer window is empty")
                print(f"{symbol} fold {fold}: train={len(tr)} evaluate={len(va)}; inner selection", flush=True)
                selected = select_inner(X.iloc[tr].reset_index(drop=True), y[tr], columns, settings)
                selections.append({"symbol": symbol, "fold": fold, "train_end": str(rows.trade_date.iloc[tr[-1]].date()),
                                   "evaluation_window": window, **selected})
                fitted = fit_selection(selected["selected"], X.iloc[tr], y[tr], columns, settings)
                probability = selection_probability(fitted, X.iloc[va])
                threshold = fitted["threshold"]
                baseline_class = int(y[tr].mean() > .5)
                score = metrics(y[va], probability, threshold)
                fold_metrics.append({"symbol": symbol, "fold": fold, "selected": selected["selected"]["id"], **score})
                for index, p in zip(va, probability):
                    predictions.append({"symbol": symbol, "trade_date": rows.trade_date.iloc[index], "fold": fold,
                                        "target_up": int(y[index]), "probability_up": float(p), "threshold": threshold,
                                        "predicted_up": int(p >= threshold), "majority_prediction": baseline_class,
                                        "selected": selected["selected"]["id"], "status": "PROVISIONAL_RESEARCH_ONLY"})
                # Diagnostic fixed-candidate scores are Development results;
                # they do not determine the nested selection or final bundle.
                for candidate in selected["candidates"]:
                    if candidate["id"] == selected["selected"]["id"]:
                        diagnostic_probability = probability
                    else:
                        diagnostic = fit_selection(candidate, X.iloc[tr], y[tr], columns, settings)
                        diagnostic_probability = selection_probability(diagnostic, X.iloc[va])
                    individual_scores.append({"symbol": symbol, "fold": fold, "candidate": candidate["id"],
                                              **metrics(y[va], diagnostic_probability, candidate["threshold"])})
                print(f"{symbol} fold {fold}: selected={selected['selected']['id']}, accuracy={score['accuracy']:.4f}", flush=True)
                pd.DataFrame(predictions).to_csv(output / "development_predictions.csv", index=False)
                (output / "inner_selections.json").write_text(json.dumps(selections, indent=2), encoding="utf-8")

            evaluated = pd.DataFrame(predictions).query("symbol == @symbol").sort_values("trade_date")
            actual = evaluated.target_up.to_numpy()
            correct = (actual == evaluated.predicted_up.to_numpy()).astype(float)
            base_correct = (actual == evaluated.majority_prediction.to_numpy()).astype(float)
            summaries[symbol] = {"n": len(evaluated), "accuracy": float(correct.mean()),
                                 "majority_accuracy": float(base_correct.mean()),
                                 "always_not_up_accuracy": float((actual == 0).mean()),
                                 "balanced_accuracy": float(balanced_accuracy_score(actual, evaluated.predicted_up)),
                                 "f1_up": float(f1_score(actual, evaluated.predicted_up, zero_division=0)),
                                 "predicted_up_share": float(evaluated.predicted_up.mean()),
                                 "confusion_matrix": confusion_matrix(actual, evaluated.predicted_up, labels=[0, 1]).tolist(),
                                 **blocked_bootstrap(correct, base_correct, settings["evaluation"])}
            summaries[symbol]["accuracy_goal_met_on_proxy_development"] = summaries[symbol]["accuracy"] > contract.settings["evaluation"]["accuracy_goal_exclusive"]
            print(f"{symbol}: final provisional research bundle selection from past data", flush=True)
            final_selection = select_inner(X, y, columns, settings)
            final = fit_selection(final_selection["selected"], X, y, columns, settings)
            final.update({"symbol": symbol, "feature_columns": columns, "status": "PROVISIONAL_RESEARCH_ONLY",
                          "actual_auction_open_verified": False, "training_max_date": str(rows.trade_date.max().date()),
                          "prediction_deadline_exclusive": contract.settings["prediction_deadline_exclusive"],
                          "morning_end": contract.settings["morning_end"],
                          "minimum_morning_bars": contract.settings["minimum_morning_bars"],
                          "timezone": contract.settings["timezone"], "config_sha256": sha256(Path(config)),
                          "population_sha256": manifest["eligible_population_sha256"], "test_evaluated": False})
            joblib.dump(final, output / f"{symbol}_provisional.joblib")
            (output / f"{symbol}_final_inner_selection.json").write_text(json.dumps(final_selection, indent=2), encoding="utf-8")

    pd.DataFrame(fold_metrics).to_csv(output / "fold_metrics.csv", index=False)
    pd.DataFrame(individual_scores).to_json(output / "fixed_candidate_development_metrics.json", orient="records", indent=2)
    pred = pd.DataFrame(predictions)
    pred["month"] = pd.to_datetime(pred.trade_date).dt.strftime("%Y-%m")
    pred["correct"] = pred.target_up.eq(pred.predicted_up)
    pred.groupby(["symbol", "month"]).agg(n=("correct", "size"), accuracy=("correct", "mean")).to_csv(output / "monthly_accuracy.csv")
    versions = {}
    for package in ("numpy", "pandas", "scikit-learn", "catboost", "torch", "tabpfn"):
        try:
            versions[package] = metadata.version(package)
        except metadata.PackageNotFoundError:
            versions[package] = None
    weights = {c["id"]: {"path": c["model_path"], "sha256": sha256(Path(c["model_path"]))}
               for c in settings["candidates"] if c.get("model_path")}
    result = {"status": "PROVISIONAL_RESEARCH_ONLY", "score_status": settings["evaluation"]["score_status"],
              "test_evaluated": False, "actual_auction_open_verified": False,
              "summary": summaries, "population_manifest": manifest, "output": str(output.resolve()),
              "python": platform.python_version(), "config_sha256": sha256(Path(config)),
              "module_sha256": source_hashes, "package_versions": versions, "pretrained_weights": weights}
    (output / "results.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    (output / "checksums.json").write_text(json.dumps({p.name: sha256(p) for p in output.iterdir() if p.is_file()}, indent=2), encoding="utf-8")
    print(json.dumps({"output": result["output"], "summary": summaries}, indent=2), flush=True)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", required=True)
    parser.add_argument("--output")
    args = parser.parse_args()
    run(args.config, args.output)


if __name__ == "__main__":
    main()
