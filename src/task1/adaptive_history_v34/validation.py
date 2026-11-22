"""Nested policy selection with V3 scenario, model, features, and dates frozen."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
from threadpoolctl import threadpool_limits

from ..minute_research.data import sha256, write_json
from ..pooled_flip_v3.features import profile_columns
from ..pooled_flip_v3.models import final_odd_probability
from ..pooled_flip_v3.validation import _inner_boundaries, _scenario_train
from ..v2.statistics import classification_metrics
from .models import apply_policy, fit


def choose_policy(rows: list[dict], order: list[str]) -> dict:
    rank = {name: index for index, name in enumerate(order)}
    valid = [row for row in rows if row["converged"]]
    if not valid:
        raise ValueError("No converged history policy")
    return max(valid, key=lambda row: (
        row["inner_balanced_accuracy"], row["inner_accuracy"],
        row["inner_auc"], -row["inner_brier"], -rank[row["policy"]]))


def _full_history_train(frame: pd.DataFrame, selected: dict, symbol: str,
                        end: pd.Timestamp, frozen: dict) -> pd.DataFrame:
    scenario = dict(selected)
    scenario["history"] = "long"
    return _scenario_train(frame, scenario, symbol, end, frozen)


def _policy_score(frame: pd.DataFrame, selected: dict, symbol: str,
                  boundaries: list, spec: dict, frozen: dict,
                  policy_name: str, policy: dict) -> tuple[dict, list[dict]]:
    features = profile_columns(selected["profile"])
    target_column = "flip_target" if selected["target_type"] == "flip" else "target"
    details = []
    for inner_fold, (end, dates) in enumerate(boundaries):
        base = (_scenario_train(frame, selected, symbol, end, frozen)
                if policy["kind"] == "control"
                else _full_history_train(frame, selected, symbol, end, frozen))
        train, weights = apply_policy(base, policy)
        valid = frame.loc[(frame.symbol == symbol)
                          & frame.trade_date.isin(dates)].sort_values("trade_date")
        if train.trade_date.max() >= valid.trade_date.min() or len(valid) != len(dates):
            raise ValueError("Inner chronology or cohort violation")
        model, converged = fit(
            spec, frozen["seed"], train, features, target_column, weights)
        probability = final_odd_probability(
            model, valid, features, selected["target_type"])
        metric = classification_metrics(
            valid.target, probability, threshold=frozen["threshold"])
        details.append({
            "inner_fold": inner_fold, "inner_train_rows": len(train),
            "inner_train_symbols": train.symbol.nunique(),
            "inner_train_start": train.trade_date.min(),
            "inner_train_end": train.trade_date.max(),
            "inner_effective_weight": (len(train) if weights is None else weights.sum()),
            "inner_valid_start": valid.trade_date.min(),
            "inner_valid_end": valid.trade_date.max(), "inner_valid_rows": len(valid),
            "converged": converged, **metric,
        })
    return ({
        "policy": policy_name,
        "inner_balanced_accuracy": float(np.mean(
            [row["balanced_accuracy"] for row in details])),
        "inner_accuracy": float(np.mean([row["accuracy"] for row in details])),
        "inner_auc": float(np.mean([row["roc_auc"] for row in details])),
        "inner_brier": float(np.mean([row["brier_score"] for row in details])),
        "converged": all(row["converged"] for row in details),
    }, details)


def run(frame: pd.DataFrame, config: dict, root: Path, output: Path) -> None:
    reference = root / config["reference_v3_run"]
    selections = pd.read_csv(reference / "selections.csv")
    selected_rows = selections.loc[
        (selections.selection == "nested_joint") & (selections.fold >= 0)]
    cohort = pd.read_csv(reference / "locked_evaluation_dates.csv",
                         parse_dates=["trade_date"])
    outer = pd.read_csv(reference / "locked_outer_folds.csv",
                        parse_dates=["train_end", "test_start", "test_end"])
    frozen = json.loads((reference / "frozen_config.json").read_text(encoding="utf-8"))
    specs = {item["name"]: item for item in frozen["models"]}
    predictions, inner_rows, gate_rows, diagnostics = [], [], [], []

    def emit(symbol: str, fold: int, policy: str, test: pd.DataFrame,
             probability: np.ndarray, chosen: str | None = None) -> None:
        for row, value in zip(test.itertuples(), probability, strict=True):
            predictions.append({
                "symbol": symbol, "fold": fold, "scenario": policy,
                "trade_date": row.trade_date, "target": int(row.target),
                "cutoff_parity": int(row.cutoff_parity),
                "probability_odd": float(value), "threshold": config["threshold"],
                "chosen_policy": chosen,
            })

    with threadpool_limits(limits=1):
        for selected in selected_rows.to_dict("records"):
            symbol, fold = selected["symbol"], int(selected["fold"])
            boundary = outer.loc[
                (outer.symbol == symbol) & (outer.fold == fold)].iloc[0]
            symbol_rows = frame.loc[frame.symbol == symbol].sort_values("trade_date")
            inner_primary = symbol_rows.loc[
                (symbol_rows.trade_date >= pd.Timestamp(frozen["history_starts"]["short"]))
                & (symbol_rows.trade_date <= boundary.train_end)]
            boundaries = _inner_boundaries(inner_primary, frozen)
            dates = pd.DatetimeIndex(cohort.loc[
                (cohort.symbol == symbol) & (cohort.fold == fold), "trade_date"])
            test = symbol_rows.set_index("trade_date", drop=False).loc[dates]
            features = profile_columns(selected["profile"])
            target_column = "flip_target" if selected["target_type"] == "flip" else "target"
            scores, probabilities = [], {}
            print(f"{symbol} fold={fold}: adaptive-history ablation", flush=True)
            for policy_name in config["policy_order"]:
                policy = config["policies"][policy_name]
                score, details = _policy_score(
                    frame, selected, symbol, boundaries, specs[selected["model"]],
                    frozen, policy_name, policy)
                summary = {
                    "symbol": symbol, "fold": fold,
                    "frozen_scenario": selected["scenario"],
                    "frozen_model": selected["model"], "profile": selected["profile"],
                    "scope": selected["scope"], "target_type": selected["target_type"],
                    "original_history": selected["history"], **score,
                }
                scores.append(summary)
                inner_rows.extend([{**summary, **detail} for detail in details])
                base = (_scenario_train(frame, selected, symbol, boundary.train_end, frozen)
                        if policy["kind"] == "control" else
                        _full_history_train(frame, selected, symbol, boundary.train_end, frozen))
                train, weights = apply_policy(base, policy)
                model, converged = fit(
                    specs[selected["model"]], frozen["seed"], train,
                    features, target_column, weights)
                if not converged:
                    raise ValueError(f"Outer fit failed: {symbol}/{fold}/{policy_name}")
                probability = final_odd_probability(
                    model, test, features, selected["target_type"])
                probabilities[policy_name] = probability
                emit(symbol, fold, policy_name, test, probability)
                if policy_name == "control":
                    target_train = train.loc[train.symbol == symbol]
                    auxiliary_train = train.loc[train.symbol != symbol]
                    for group_name, group in [("target", target_train),
                                               ("auxiliary", auxiliary_train)]:
                        if len(group):
                            p = final_odd_probability(
                                model, group, features, selected["target_type"])
                            diagnostics.append({
                                "symbol": symbol, "fold": fold,
                                "group": group_name, "rows": len(group),
                                **classification_metrics(
                                    group.target, p, threshold=config["threshold"]),
                            })
                print(f"  {policy_name}: inner_BA="
                      f"{score['inner_balanced_accuracy']:.4f}", flush=True)
            winner = choose_policy(scores, config["policy_order"])
            gate_rows.append({
                **winner, "selection": "inner_only_history_gate",
                "outer_train_end": boundary.train_end,
                "outer_test_start": boundary.test_start,
                "outer_test_end": boundary.test_end,
            })
            emit(symbol, fold, "history_gate", test,
                 probabilities[winner["policy"]], winner["policy"])
    pd.DataFrame(predictions).to_csv(output / "oof_predictions.csv", index=False)
    pd.DataFrame(inner_rows).to_csv(output / "inner_history_ablation.csv", index=False)
    pd.DataFrame(gate_rows).to_csv(output / "history_gate_selections.csv", index=False)
    pd.DataFrame(diagnostics).to_csv(output / "train_group_diagnostics.csv", index=False)
    write_json(output / "training_complete.json", {
        "sealed_test_scored": False,
        "v3_data_features_scenario_model_folds_frozen": True,
        "history_gate_selection_source": "inner chronological folds only",
        "oof_sha256": sha256(output / "oof_predictions.csv"),
    })
