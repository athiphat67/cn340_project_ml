"""Reuse V1 eligibility without changing the population or protected readers."""

import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

from src.task2.afternoon.audit import BAR_COLUMNS
from src.task2.afternoon.context import add_context
from src.task2.afternoon.contract import ContractError
from src.task2.afternoon.data import KEY, read_development
from src.task2.afternoon.features import model_feature_columns
from src.task2.afternoon.provisional import prepare_dataset

from .features import add_morning_shape, add_pm_history, feature_groups


def prepare(contract, settings):
    dataset, ledger, manifest = prepare_dataset(settings["base_experiment_path"])
    original = dataset[[*KEY, "target_up"]].copy()
    audit = Path(manifest["source_audit"])
    candidates = pd.read_csv(audit / "opening_candidates_NOT_LABELS.csv", parse_dates=["trade_date"])
    daily = read_development(contract.input_path("daily"), contract, [*KEY, "close"])
    minute = read_development(contract.input_path("minute"), contract, BAR_COLUMNS)
    base = model_feature_columns(dataset)
    dataset, history = add_pm_history(dataset, candidates, daily, settings["features"]["pm_history_windows"])
    dataset, shape = add_morning_shape(dataset, minute, contract, settings["features"]["shape_cutoffs"])
    dataset, _, context_evidence = add_context(dataset, contract, settings["features"]["context"])
    groups = feature_groups(base, history, shape)
    for symbol in contract.settings["symbols"]:
        dataset["symbol_"+symbol] = dataset.symbol.eq(symbol).astype(float)
    dataset = dataset.sort_values(["trade_date", "symbol"]).reset_index(drop=True)
    pd.testing.assert_frame_equal(original.reset_index(drop=True), dataset[[*KEY, "target_up"]])
    if dataset.trade_date.max() >= contract.date("protected_start"):
        raise ContractError("Protected rows reached V2")
    model_columns = groups["F3"]
    if np.isinf(dataset[model_columns].to_numpy(dtype=float)).any():
        raise ContractError("Infinite feature value; do not silently impute infinity")
    keys_hash = hashlib.sha256(dataset[KEY].to_csv(index=False).encode()).hexdigest()
    if keys_hash != manifest["eligible_population_sha256"]:
        raise ContractError("V2 population differs from the registered V1 control")
    manifest.update({"v2_feature_groups": groups, "context": context_evidence,
                     "missing_values_imputed_train_only": dataset[model_columns].isna().sum().to_dict(),
                     "v2_status": settings["evaluation"]["score_status"]})
    return dataset, ledger, manifest, groups


def quality_report(dataset, contract, previous_predictions=None):
    """Descriptive Development diagnostics; never select filters from errors."""
    records = []
    for symbol, rows in dataset.groupby("symbol", sort=True):
        close, opening = rows.target_daily_close.astype(float), rows.candidate_open.astype(float)
        records.append({"symbol": symbol, "n": len(rows), "up": int(rows.target_up.sum()),
                        "flat": int(close.eq(opening).sum()), "down": int(close.lt(opening).sum()),
                        "close_sources": rows.target_close_source.value_counts().to_dict(),
                        "missing_prior_pm_history": int(rows.pm_history_date.isna().sum()),
                        "prior_pm_max_calendar_age": int(rows.pm_history_age_days.max()),
                        "known_reference_verified": False})
    result = {"status": "PROVISIONAL_DEVELOPMENT_DIAGNOSTICS", "labels": records,
              "independent_open2_available": False,
              "corporate_actions_independently_verified": False,
              "provenance_notes": "Retain the pinned V1 audit and source-manifest warnings; no independent verification added."}
    if previous_predictions:
        pred = pd.read_csv(previous_predictions, parse_dates=["trade_date"])
        if pred.trade_date.max() >= contract.date("protected_start"):
            raise ContractError("Only old Development predictions may enter error diagnostics")
        joined = pred.merge(dataset[[*KEY, "morning_return", "morning_realized_volatility"]], on=KEY,
                            how="left", validate="one_to_one")
        first_evaluation = pred.trade_date.min()
        earlier = dataset.loc[dataset.trade_date < first_evaluation]
        medians = earlier.groupby("symbol").morning_realized_volatility.median()
        joined["morning_direction"] = np.where(joined.morning_return > 0, "positive", "nonpositive")
        joined["volatility_regime"] = np.where(joined.morning_realized_volatility > joined.symbol.map(medians), "high", "low")
        joined["wrong_up"] = joined.predicted_up.eq(1) & joined.target_up.eq(0)
        joined["correct_up"] = joined.predicted_up.eq(1) & joined.target_up.eq(1)
        result["old_development_errors"] = joined.groupby(["symbol", "morning_direction", "volatility_regime"]).agg(
            n=("target_up", "size"), wrong_up=("wrong_up", "sum"), correct_up=("correct_up", "sum")).reset_index().to_dict("records")
        result["volatility_regime_thresholds_fitted_before"] = str(first_evaluation.date())
        result["volatility_regime_thresholds"] = medians.to_dict()
    return result
