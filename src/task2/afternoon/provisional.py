"""User-approved proxy-reference experiment, distinct from verified targets."""

from __future__ import annotations

from decimal import Decimal
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

from .audit import sha256
from .contract import ContractError, load_contract
from .data import KEY, read_development
from .features import model_feature_columns


def load_experiment(path: str | Path):
    """Require the exact scoped proxy approval; do not flip verified flags."""
    path = Path(path).resolve()
    settings = yaml.safe_load(path.read_text(encoding="utf-8"))
    if settings.get("base_experiment"):
        parent = yaml.safe_load((path.parent / settings["base_experiment"]).read_text(encoding="utf-8"))
        evaluation = {**parent["evaluation"], **settings.get("evaluation", {})}
        settings = {**parent, **settings, "evaluation": evaluation}
    contract_path = path.parent / settings["base_contract"]
    contract = load_contract(contract_path)
    approval = settings.get("approval", {})
    if (approval.get("reference") != "first_observed_m1_open_within_random_opening_window" or
            approval.get("timezone_and_bar_start_assumed") is not True or
            approval.get("exclude_late_first_bars_before_evaluation") is not True or
            approval.get("status") != "PROVISIONAL_RESEARCH_ONLY" or not approval.get("evidence")):
        raise ContractError("Explicit provisional reference/time/exclusion approval is required")
    windows = settings["evaluation"]["outer_windows"]
    previous_end = contract.date("development_start")
    for window in windows:
        start, end = pd.Timestamp(window["start"]), pd.Timestamp(window["end_exclusive"])
        if not previous_end <= start < end <= contract.date("protected_start"):
            raise ContractError("Outer windows overlap, are unordered or enter protected dates")
        previous_end = end
    if settings["evaluation"]["sealed_test_access"] is not False:
        raise ContractError("Protected Test access is not authorized")
    if len({c["id"] for c in settings["candidates"]}) != len(settings["candidates"]):
        raise ContractError("Candidate ids must be unique")
    for candidate in settings["candidates"]:
        if candidate.get("model_path"):
            candidate["model_path"] = str((contract.root / candidate["model_path"]).resolve())
    return contract, settings


def prepare_dataset(config: str | Path) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    """Freeze eligible days before scoring any model; retain exclusion reasons."""
    contract, settings = load_experiment(config)
    audit_dir = contract.root / settings["audit_run"]
    audit = json.loads((audit_dir / "audit.json").read_text(encoding="utf-8"))
    expected_config = Path(config).resolve().parent / settings["base_contract"]
    if sha256(expected_config) != audit["config_sha256"]:
        raise ContractError("Base contract differs from the pinned audit")
    checksums = json.loads((audit_dir / "checksums.json").read_text(encoding="utf-8"))
    for name in ("provisional_unlabeled_features.parquet", "opening_candidates_NOT_LABELS.csv"):
        if sha256(audit_dir / name) != checksums[name]:
            raise ContractError(f"Changed audit artifact: {name}")
    for name in ("daily", "minute"):
        if sha256(contract.input_path(name)) != audit["inputs"][name]["sha256"]:
            raise ContractError(f"Changed source since the audit: {name}")
    features = pd.read_parquet(audit_dir / "provisional_unlabeled_features.parquet")
    candidates = pd.read_csv(audit_dir / "opening_candidates_NOT_LABELS.csv", parse_dates=["trade_date"])
    # CSV boolean columns must remain actual booleans, never truthy strings.
    if candidates.candidate_starts_within_random_window.dtype != bool:
        raise ContractError("Invalid opening-candidate boolean encoding")
    daily = read_development(contract.input_path("daily"), contract, [*KEY, "close", "source"])
    daily = daily.rename(columns={"close": "target_daily_close", "source": "target_close_source"})
    dataset, ledger = assemble_eligible(features, candidates, daily, contract,
                                        contract.date("development_start"), contract.date("protected_start"))
    features_used = model_feature_columns(dataset)
    keys = dataset[KEY].to_csv(index=False).encode()
    manifest = {
        "status": "PROVISIONAL_RESEARCH_ONLY", "actual_auction_open_verified": False,
        "approval": settings["approval"], "source_audit": str(audit_dir),
        "protected_start": str(contract.date("protected_start").date()),
        "test_evaluated": False, "features": features_used,
        "eligible_population_sha256": hashlib.sha256(keys).hexdigest(),
        "rows_per_symbol": {str(k): int(v) for k, v in dataset.groupby("symbol").size().items()},
        "exclusions": [{"symbol": k[0], "reason": k[1], "count": int(v)} for k, v in
                       ledger.groupby(["symbol", "eligibility_reason"]).size().items()],
        "source_inputs": audit["inputs"],
    }
    return dataset, ledger, manifest


def assemble_eligible(features, candidates, daily, contract, start, end):
    """Use identical pre-registered population and label rules in both periods.

    Labels are joined after features are constructed. No target value decides
    eligibility, except the presence of a positive daily closing observation.
    """
    frame = features.merge(candidates, on=KEY, how="left", validate="one_to_one").merge(daily, on=KEY, how="left", validate="one_to_one")
    reasons = []
    for row in frame.itertuples(index=False):
        if row.trade_date < start:
            reason = "before_development_start" if start == contract.date("development_start") else "before_evaluation_start"
        elif row.trade_date >= end:
            raise ContractError("Rows outside the registered period reached population assembly")
        elif not row.minimum_morning_bars_met or not row.all_features_finite:
            reason = "incomplete_provisional_features"
        elif pd.isna(row.candidate_open):
            reason = "no_opening_candidate"
        elif row.candidate_starts_within_random_window != True:
            reason = "first_observed_bar_after_random_opening_window"
        elif pd.isna(row.target_daily_close) or row.target_daily_close <= 0:
            reason = "missing_daily_close"
        else:
            reason = "eligible"
        reasons.append(reason)
    frame["eligibility_reason"] = reasons
    ledger = frame[[*KEY, "eligibility_reason", "candidate_timestamp", "candidate_open", "target_close_source"]].copy()
    dataset = frame.loc[frame.eligibility_reason.eq("eligible")].sort_values(["trade_date", "symbol"]).reset_index(drop=True)
    if dataset.empty:
        raise ContractError("No eligible provisional examples")
    dataset["target_up"] = [int(Decimal(str(close)) > Decimal(str(opening))) for close, opening in
                            zip(dataset.target_daily_close, dataset.candidate_open)]
    dataset["label_status"] = "PROVISIONAL_FIRST_OBSERVED_M1_REFERENCE"
    features_used = model_feature_columns(dataset)
    if not np.isfinite(dataset[features_used].to_numpy(dtype=float)).all():
        raise ContractError("Non-finite model features")
    if dataset.official_open_pm_verified.any():
        raise ContractError("A provisional reference must not be marked independently verified")
    return dataset, ledger
