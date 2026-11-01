"""Register the entire bounded V2 search before model scoring."""

from copy import deepcopy
from pathlib import Path

import pandas as pd
import yaml

from src.task2.afternoon.contract import ContractError
from src.task2.afternoon.provisional import load_experiment


def load_protocol(path):
    path = Path(path).resolve()
    settings = yaml.safe_load(path.read_text(encoding="utf-8"))
    base = path.parent / settings["base_experiment"]
    contract, previous = load_experiment(base)
    approval = settings["approval"]
    if (not approval.get("evidence") or approval.get("provisional_reference_retained") is not True
            or approval.get("protected_test_access") is not False):
        raise ContractError("V2 approval must retain provisional labels and protected access")
    settings["evaluation"] = {**previous["evaluation"], **settings["evaluation"]}
    if settings["goal"]["primary_metric"] != "accuracy_gain_over_always_not_up":
        raise ContractError("V2 must compare against always Not Up on identical dates")
    e = settings["evaluation"]
    if e["sealed_test_access"] is not False or e["final_test_evaluated"] is not False:
        raise ContractError("V2 cannot reopen protected evaluation")
    previous_end = contract.date("development_start")
    for window in e["outer_windows"]:
        start, end = pd.Timestamp(window["start"]), pd.Timestamp(window["end_exclusive"])
        if not previous_end <= start < end <= contract.date("protected_start"):
            raise ContractError("V2 windows overlap or access protected dates")
        previous_end = end
    if not 0 <= e["minimum_inner_nonnegative_folds"] <= e["inner_splits"]:
        raise ContractError("Invalid inner consistency gate")
    if e["threshold_grid"][-1] <= 1 or .5 not in e["threshold_grid"]:
        raise ContractError("Require both 0.5 and an always-Not-Up threshold")
    if e["calibration_sessions"] < 1 or e["calibration_gap_sessions"] < 1:
        raise ContractError("Calibration must have a chronological gap")
    settings["base_experiment_path"] = str(base)
    settings["base_contract_path"] = str((base.parent / previous["base_contract"]).resolve())
    policies = registered_policies(settings)
    if len(policies) + 1 != e["candidate_budget_including_ensemble"]:
        raise ContractError("Policy registry does not match the approved 24-policy budget")
    return contract, settings, policies


def registered_policies(settings):
    search = settings["registered_search"]
    policies = []

    def add(feature_set, model, window=None, calibration=False, pooled=False, monthly=False):
        identifier = f"{feature_set}_{model}_{window or 'expanding'}_{'sigmoid' if calibration else 'raw'}"
        if pooled:
            identifier += "_pooled"
        if monthly:
            identifier += "_monthly"
        policies.append({"id": identifier, "feature_set": feature_set,
                         "model": deepcopy(settings["models"][model]),
                         "history_sessions": window, "calibration": calibration,
                         "pooled": pooled, "monthly_refit": monthly})

    for feature_set in search["initial_feature_sets"]:
        for model in search["initial_models"]:
            add(feature_set, model)
    for feature_set in search["window_feature_sets"]:
        for model in search["window_models"]:
            for window in search["history_sessions"]:
                add(feature_set, model, window)
    for feature_set in search["calibrated_feature_sets"]:
        for model in search["calibrated_models"]:
            add(feature_set, model, search["calibration_history_sessions"], calibration=True)
    add(search["mlp_feature_set"], "mlp")
    add(search["pooled_feature_set"], "catboost", pooled=True)
    add(search["monthly_feature_set"], "catboost", search["calibration_history_sessions"],
        calibration=True, monthly=True)
    if len({p["id"] for p in policies}) != len(policies):
        raise ContractError("Duplicate policy ids")
    return policies
