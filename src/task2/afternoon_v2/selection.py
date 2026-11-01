"""Inner-only threshold and bounded policy selection against a fixed baseline."""

import numpy as np
from sklearn.model_selection import TimeSeriesSplit

from src.task2.afternoon.contract import ContractError
from src.task2.afternoon.experiment import metrics

from .policy import replay_policy


def score_predictions(y, probability, threshold):
    y = np.asarray(y, dtype=int)
    predicted = (np.asarray(probability) >= threshold).astype(int)
    score = metrics(y, probability, threshold)
    score["baseline_accuracy"] = float((y == 0).mean())
    score["delta_accuracy"] = float(((y == predicted).astype(int)-(y == 0).astype(int)).mean())
    tn, fp = score["confusion_matrix"][0]
    fn, tp = score["confusion_matrix"][1]
    score["up_precision"] = float(tp/(tp+fp)) if tp+fp else 0.
    score["up_recall"] = float(tp/(tp+fn)) if tp+fn else 0.
    return score


def candidate_rank(candidate):
    score = candidate["inner_metrics"]
    return (score["delta_accuracy"], min(candidate["inner_fold_gains"]),
            -score["predicted_up_share"], -score["brier"])


def choose_threshold(y, probability, grid, lengths, minimum_nonnegative=0):
    boundaries = np.cumsum([0, *lengths])
    choices = []
    for threshold in grid:
        gains = [score_predictions(y[lo:hi], probability[lo:hi], threshold)["delta_accuracy"]
                 for lo, hi in zip(boundaries[:-1], boundaries[1:])]
        choices.append({"threshold": float(threshold), "inner_metrics": score_predictions(y, probability, threshold),
                        "inner_fold_gains": gains})
    # Deterministic final threshold tie-break prefers the higher threshold.
    eligible = [r for r in choices if sum(g >= 0 for g in r["inner_fold_gains"]) >= minimum_nonnegative]
    if not eligible:
        raise ContractError("Threshold grid lacks a policy satisfying the registered consistency gate")
    return max(eligible, key=lambda r: (*candidate_rank(r), r["threshold"]))


def select_inner(data, symbol, policies, groups, settings):
    rows = data.loc[data.symbol == symbol].sort_values("trade_date").reset_index(drop=True)
    e = settings["evaluation"]
    splits = list(TimeSeriesSplit(n_splits=e["inner_splits"], test_size=e["inner_validation_sessions"],
                                 gap=e["gap_sessions"]).split(rows))
    if min(len(tr) for tr, _ in splits) < e["minimum_training_sessions"]:
        raise ContractError("Insufficient data for registered inner validation")
    positions = np.concatenate([va for _, va in splits])
    truth = rows.target_up.to_numpy(dtype=int)[positions]
    lengths = [len(va) for _, va in splits]
    results, probabilities = [], {}
    for number, policy in enumerate(policies, 1):
        predicted, fits = [], []
        for _, va in splits:
            evaluation_rows = rows.iloc[va]
            p, evidence = replay_policy(data, symbol, evaluation_rows, policy, groups, settings,
                                        evaluation_rows.trade_date.min())
            predicted.append(p)
            fits.extend(evidence)
        probability = np.concatenate(predicted)
        selected = choose_threshold(truth, probability, e["threshold_grid"], lengths, e["minimum_inner_nonnegative_folds"])
        selected.update({"id": policy["id"], "family": policy["model"]["family"],
                         "members": [policy["id"]], "fit_evidence": fits})
        results.append(selected)
        probabilities[policy["id"]] = probability
        if number % 4 == 0 or number == len(policies):
            print(f"{symbol}: inner policies {number}/{len(policies)} complete", flush=True)
    families, members = set(), []
    for result in sorted(results, key=candidate_rank, reverse=True):
        if result["family"] not in families:
            members.append(result["id"])
            families.add(result["family"])
        if len(members) == settings["registered_search"]["ensemble_distinct_families"]:
            break
    if len(members) >= 2:
        p = np.mean([probabilities[name] for name in members], axis=0)
        ensemble = choose_threshold(truth, p, e["threshold_grid"], lengths, e["minimum_inner_nonnegative_folds"])
        ensemble.update({"id": "inner_selected_ensemble", "family": "ensemble", "members": members})
        results.append(ensemble)
    eligible = [r for r in results if r["inner_metrics"]["delta_accuracy"] > 0 and
                sum(g >= 0 for g in r["inner_fold_gains"]) >= e["minimum_inner_nonnegative_folds"]]
    baseline = {"id": "always_not_up", "family": "baseline", "members": [], "threshold": 1.01,
                "inner_fold_gains": [0.]*len(splits),
                "inner_metrics": score_predictions(truth, np.zeros(len(truth)), 1.01)}
    selected = max(eligible, key=candidate_rank) if eligible else baseline
    return {"selected": selected, "candidates": results,
            "fallback_reason": None if eligible else "No candidate beat the baseline with nonnegative gain in both inner windows",
            "inner_dates": rows.trade_date.iloc[positions].dt.strftime("%Y-%m-%d").tolist()}
