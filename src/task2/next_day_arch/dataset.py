"""Target-configured dataset assembly with legacy next-session API defaults."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from v3_arch import features as v3_features, load_data
from v3_arch.sample_weight import sample_weight_from_dates

from . import features
from .target import NEXT_SESSION_TARGET, SAME_DAY_TARGET, build_outcomes, configured_target


@dataclass
class NextSessionDataset:
    """Labeled history plus the newest cutoff-visible inference row."""

    symbol: str
    daily: pd.DataFrame
    X: pd.DataFrame
    target: pd.Series
    sample_weight: pd.Series
    prediction_date: pd.Series
    outcome_date: pd.Series
    split: pd.Series
    next_session_return: pd.Series
    latest_X: pd.DataFrame
    latest_prediction_date: pd.Timestamp
    target_name: str = NEXT_SESSION_TARGET

    @property
    def target_return(self) -> pd.Series:
        """Target-aligned return; the stored field retains its legacy API name."""
        return self.next_session_return.rename("target_return")


def assemble_next_session_dataset(
    combined: pd.DataFrame,
    symbol: str,
    sample_weight_lambda: float,
    *,
    target_name: str = NEXT_SESSION_TARGET,
) -> NextSessionDataset:
    """Build configured outcome rows; legacy callers keep next-session behavior."""
    ordered = combined.sort_values(
        ["trade_date", "timestamp"], kind="stable"
    ).reset_index(drop=True)
    sub = ordered[ordered["symbol"] == symbol].reset_index(drop=True)
    if sub.empty:
        raise ValueError(f"no rows found for symbol {symbol}")
    if "split" not in sub.columns:
        raise ValueError("combined history must carry train/valid/test split labels")

    daily_universe = v3_features.build_cutoff_daily(ordered)
    label_universe = v3_features.build_cutoff_label(ordered)
    X_universe = features.build_features(daily_universe, label_universe)
    target_rows = daily_universe["symbol"].eq(symbol)
    daily_all = daily_universe.loc[target_rows].reset_index(drop=True)
    X_all = X_universe.loc[target_rows].reset_index(drop=True)
    label = label_universe[label_universe["symbol"].eq(symbol)].reset_index(drop=True)
    outcomes = build_outcomes(daily_all, label, target_name=target_name)
    return_column = "next_session_return" if target_name == NEXT_SESSION_TARGET else "target_return"
    finite_features = X_all.notna().all(axis=1)
    if not finite_features.any():
        raise ValueError(f"no complete feature rows found for symbol {symbol}")

    latest_index = daily_all.loc[finite_features, "trade_date"].idxmax()
    latest_X = X_all.loc[[latest_index]].reset_index(drop=True)
    latest_prediction_date = pd.Timestamp(daily_all.loc[latest_index, "trade_date"])

    labeled = (
        finite_features
        & outcomes["target"].notna()
        & outcomes[return_column].notna()
        & outcomes["outcome_date"].notna()
    )
    daily = daily_all.loc[labeled].reset_index(drop=True)
    X = X_all.loc[labeled].reset_index(drop=True)
    selected = outcomes.loc[labeled].reset_index(drop=True)
    outcome_date = pd.to_datetime(selected["outcome_date"]).rename("outcome_date")
    prediction_date = pd.to_datetime(daily["trade_date"]).rename("prediction_date")
    target = selected["target"].astype(int).rename("target")
    next_return = selected[return_column].astype("float64").rename(
        "next_session_return"
    )
    weight = sample_weight_from_dates(
        next_return, outcome_date, lam=sample_weight_lambda
    )
    split_rows = sub.drop_duplicates("trade_date", keep="last")[["trade_date", "split"]]
    split_lookup = pd.Series(
        split_rows["split"].to_numpy(),
        index=pd.to_datetime(split_rows["trade_date"]),
    )
    split = outcome_date.map(split_lookup).rename("split")
    if split.isna().any():
        raise ValueError("an outcome date has no configured split assignment")
    allowed_splits = {"train", "valid", "test"}
    if set(split.unique()) != allowed_splits:
        raise ValueError(
            f"outcome-date splits must contain exactly {sorted(allowed_splits)}"
        )

    if not outcome_date.is_monotonic_increasing:
        raise ValueError("outcome dates must be chronological")
    aligned = prediction_date.eq(outcome_date) if target_name == SAME_DAY_TARGET else prediction_date.lt(outcome_date)
    if not aligned.all():
        raise ValueError(f"outcome dates do not match target {target_name}")

    return NextSessionDataset(
        symbol=symbol,
        daily=daily,
        X=X,
        target=target,
        sample_weight=weight.reset_index(drop=True),
        prediction_date=prediction_date.reset_index(drop=True),
        outcome_date=outcome_date.reset_index(drop=True),
        split=split.reset_index(drop=True),
        next_session_return=next_return.reset_index(drop=True),
        latest_X=latest_X,
        latest_prediction_date=latest_prediction_date,
        target_name=target_name,
    )


def load_all_history(cfg: dict) -> pd.DataFrame:
    """Load and concatenate the configured train, validation, and test files."""
    data_cfg = cfg["data"]
    frames = load_data.load_split_frames(
        Path(data_cfg["split_dir"]), data_cfg["split_files"]
    )
    return load_data.combine_splits(frames)


def load_symbol_dataset(cfg: dict, symbol: str) -> NextSessionDataset:
    return assemble_next_session_dataset(
        load_all_history(cfg),
        symbol,
        float(cfg["preprocessing"].get("sample_weight_lambda", 0.01)),
        target_name=configured_target(cfg),
    )
