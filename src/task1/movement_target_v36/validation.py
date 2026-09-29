"""Nested comparison of binary parity and latent movement targets."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
from threadpoolctl import threadpool_limits

from ..minute_research.data import sha256, write_json
from ..pooled_flip_v3.features import profile_columns
from ..pooled_flip_v3.models import final_odd_probability, fit
from ..pooled_flip_v3.validation import _inner_boundaries, _scenario_train
from ..v2.features import global_tick_coordinate
from ..v2.statistics import classification_metrics
from .models import fit_multiclass, movement_to_final_odd_probability


def attach_movement_labels(frame: pd.DataFrame, daily: pd.DataFrame) -> pd.DataFrame:
    reference = daily[["symbol", "trade_date", "close"]].copy()
    if reference.duplicated(["symbol", "trade_date"]).any():
        raise ValueError("Duplicate daily close label")
    merged = frame.merge(reference, on=["symbol", "trade_date"], how="left",
                         validate="one_to_one")
    if merged.close.isna().any():
        raise ValueError("Missing daily close label")
    merged["signed_movement_target"] = [
        global_tick_coordinate(close) - global_tick_coordinate(cutoff)
        for close, cutoff in zip(merged.close, merged.cutoff_price, strict=True)
    ]
    merged["absolute_movement_target"] = merged.signed_movement_target.abs()
    reconstructed = (
        merged.cutoff_parity.astype(int)
        ^ (merged.signed_movement_target.abs().astype(int) % 2))
    if not reconstructed.equals(merged.target.astype(int)):
        raise ValueError("Movement labels do not reconstruct final parity")
    return merged.drop(columns="close")


def choose_candidate(rows: list[dict], order: list[str]) -> dict:
    rank = {name: index for index, name in enumerate(order)}
    valid = [row for row in rows if row["converged"]]
    if not valid:
        raise ValueError("No converged movement candidate")
    return max(valid, key=lambda row: (
        row["inner_balanced_accuracy"], row["inner_accuracy"],
        row["inner_auc"], -row["inner_brier"], -rank[row["candidate"]]))


def component_predictions(train: pd.DataFrame, valid: pd.DataFrame,
                          selected: dict, spec: dict, frozen: dict,
                          component_order: list[str]) -> tuple[dict[str, np.ndarray], dict[str, bool]]:
    features = profile_columns(selected["profile"])
    values, convergence = {}, {}
    for component in component_order:
        if component == "control":
            target_column = (
                "flip_target" if selected["target_type"] == "flip" else "target")
            model, okay = fit(spec, frozen["seed"], train, features, target_column)
            probability = final_odd_probability(
                model, valid, features, selected["target_type"])
        elif component in {"signed_movement", "absolute_movement"}:
            target_column = component + "_target"
            model, okay = fit_multiclass(
                spec, frozen["seed"], train, features, target_column)
            probability = movement_to_final_odd_probability(model, valid, features)
        else:
            raise ValueError(f"Unknown movement component {component}")
        values[component], convergence[component] = probability, okay
    return values, convergence


def candidate_probabilities(components: dict[str, np.ndarray],
                            candidates: dict[str, list[str]]) -> dict[str, np.ndarray]:
    return {name: np.mean(np.vstack([components[item] for item in members]), axis=0)
            for name, members in candidates.items()}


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
    predictions, inner_rows, gate_rows, class_rows = [], [], [], []

    def emit(symbol: str, fold: int, scenario: str, test: pd.DataFrame,
             probability: np.ndarray, chosen: str | None = None) -> None:
        for row, value in zip(test.itertuples(), probability, strict=True):
            predictions.append({
                "symbol": symbol, "fold": fold, "scenario": scenario,
                "trade_date": row.trade_date, "target": int(row.target),
                "cutoff_parity": int(row.cutoff_parity),
                "signed_movement_target": int(row.signed_movement_target),
                "probability_odd": float(value), "threshold": config["threshold"],
                "chosen_candidate": chosen,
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
            spec = specs[selected["model"]]
            accumulator = {name: [] for name in config["candidate_order"]}
            convergence = {name: [] for name in config["candidate_order"]}
            print(f"{symbol} fold={fold}: latent movement", flush=True)
            for inner_fold, (end, dates) in enumerate(boundaries):
                train = _scenario_train(frame, selected, symbol, end, frozen)
                valid = frame.loc[(frame.symbol == symbol)
                                  & frame.trade_date.isin(dates)].sort_values("trade_date")
                if train.trade_date.max() >= valid.trade_date.min() or len(valid) != len(dates):
                    raise ValueError("Inner chronology or cohort violation")
                component, converged = component_predictions(
                    train, valid, selected, spec, frozen, config["component_order"])
                candidate = candidate_probabilities(component, config["candidates"])
                for name, probability in candidate.items():
                    metric = classification_metrics(
                        valid.target, probability, threshold=config["threshold"])
                    accumulator[name].append(metric)
                    convergence[name].append(all(converged[item]
                                                 for item in config["candidates"][name]))
                    inner_rows.append({
                        "symbol": symbol, "fold": fold, "candidate": name,
                        "inner_fold": inner_fold, "inner_train_rows": len(train),
                        "inner_train_symbols": train.symbol.nunique(),
                        "inner_train_end": train.trade_date.max(),
                        "inner_valid_start": valid.trade_date.min(),
                        "inner_valid_end": valid.trade_date.max(),
                        "inner_valid_rows": len(valid),
                        "components": "+".join(config["candidates"][name]),
                        "converged": convergence[name][-1], **metric,
                    })
            scores = []
            for name in config["candidate_order"]:
                score = {
                    "symbol": symbol, "fold": fold, "candidate": name,
                    "frozen_scenario": selected["scenario"],
                    "frozen_model": selected["model"], "profile": selected["profile"],
                    "target_type": selected["target_type"],
                    "inner_balanced_accuracy": float(np.mean(
                        [item["balanced_accuracy"] for item in accumulator[name]])),
                    "inner_accuracy": float(np.mean(
                        [item["accuracy"] for item in accumulator[name]])),
                    "inner_auc": float(np.mean(
                        [item["roc_auc"] for item in accumulator[name]])),
                    "inner_brier": float(np.mean(
                        [item["brier_score"] for item in accumulator[name]])),
                    "converged": all(convergence[name]),
                }
                scores.append(score)
                print(f"  {name}: inner_BA={score['inner_balanced_accuracy']:.4f}",
                      flush=True)
            dates = pd.DatetimeIndex(cohort.loc[
                (cohort.symbol == symbol) & (cohort.fold == fold), "trade_date"])
            test = symbol_rows.set_index("trade_date", drop=False).loc[dates]
            outer_train = _scenario_train(
                frame, selected, symbol, boundary.train_end, frozen)
            components, converged = component_predictions(
                outer_train, test, selected, spec, frozen, config["component_order"])
            outer_probabilities = candidate_probabilities(
                components, config["candidates"])
            if not all(converged.values()):
                raise ValueError(f"Outer movement fit failed: {symbol}/{fold}")
            for name, probability in outer_probabilities.items():
                emit(symbol, fold, name, test, probability)
            for target_column in ["signed_movement_target", "absolute_movement_target"]:
                counts = outer_train[target_column].value_counts().sort_index()
                for value, count in counts.items():
                    class_rows.append({
                        "symbol": symbol, "fold": fold, "target": target_column,
                        "class": int(value), "rows": int(count),
                    })
            winner = choose_candidate(scores, config["candidate_order"])
            gate_rows.append({
                **winner, "selection": "inner_only_movement_gate",
                "outer_train_end": boundary.train_end,
                "outer_test_start": boundary.test_start,
                "outer_test_end": boundary.test_end,
            })
            emit(symbol, fold, "movement_gate", test,
                 outer_probabilities[winner["candidate"]], winner["candidate"])
    pd.DataFrame(predictions).to_csv(output / "oof_predictions.csv", index=False)
    pd.DataFrame(inner_rows).to_csv(output / "inner_movement_ablation.csv", index=False)
    pd.DataFrame(gate_rows).to_csv(output / "movement_gate_selections.csv", index=False)
    pd.DataFrame(class_rows).to_csv(output / "movement_class_counts.csv", index=False)
    write_json(output / "training_complete.json", {
        "sealed_test_scored": False,
        "v3_data_features_scenario_model_folds_frozen": True,
        "final_target_unchanged": True,
        "selection_source": "inner chronological folds only",
        "oof_sha256": sha256(output / "oof_predictions.csv"),
    })
