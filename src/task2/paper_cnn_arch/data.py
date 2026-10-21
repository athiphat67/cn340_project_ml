"""Preserve established outcome-date membership and isolate development inputs."""
from __future__ import annotations

from dataclasses import dataclass
import hashlib

import numpy as np
import pandas as pd

from next_day_arch.comparison import build_development_folds
from next_day_arch.dataset import assemble_next_session_dataset
from next_day_arch.target import build_outcomes, configured_target
from v3_arch.features import FEATURE_BAR_TIMES, build_cutoff_daily, build_cutoff_label
from v3_arch.config import load_config
from cnn_arch.data import audit_target_prices

from .features import core_features, indicator_candidates, jia_image


@dataclass
class PaperDataset:
    symbol: str
    identities: pd.DataFrame
    y: np.ndarray
    inputs: dict
    folds: list
    previous_direction: np.ndarray
    feature_names: list[str]
    identity_hash: str


def raw_inputs(own: pd.DataFrame, prediction_dates: pd.Series, cfg: dict) -> tuple[dict, list[str], np.ndarray]:
    """Current post-cutoff bars affect no input; past closes may be used lagged."""
    own = own.sort_values("timestamp", kind="stable")
    daily = build_cutoff_daily(own).sort_values("trade_date").reset_index(drop=True)
    dates = pd.DatetimeIndex(daily.trade_date)
    indices = dates.get_indexer(pd.to_datetime(prediction_dates))
    if (indices < 0).any():
        raise ValueError("a reference date lacks a cutoff session")
    label = build_cutoff_label(own).set_index("trade_date").label_close.reindex(dates)
    # Official close(d) is unknown at cutoff(d); no current close enters these.
    known = pd.Series(label.to_numpy()).shift(1)
    proposed = core_features(known, cfg["representation"]["proposed"]["periods"])
    previous = known.gt(known.shift()).astype(int).to_numpy()[indices]
    if known.iloc[indices].isna().any() or known.shift().iloc[indices].isna().any():
        raise ValueError("available previous-direction baseline has missing closes")
    candidates, names = indicator_candidates(daily, cfg["representation"]["tatane"]["periods"])
    visible = own.loc[own.timestamp.dt.time.isin(FEATURE_BAR_TIMES)]
    sessions = {pd.Timestamp(date): frame.close.to_numpy(dtype=float)
                for date, frame in visible.groupby("trade_date", sort=True)}
    spectral = {}
    for lookback in cfg["representation"]["jia"]["lookbacks"]:
        images = []
        for index in indices:
            start = index - lookback + 1
            if start < 0:
                raise ValueError("insufficient spectral context; no dates may be dropped")
            chunks = [sessions[date] for date in dates[start:index + 1]]
            if any(len(chunk) != len(FEATURE_BAR_TIMES) for chunk in chunks):
                raise ValueError("incomplete cutoff session in spectral context")
            images.append(jia_image(np.concatenate(chunks), cfg["representation"]["jia"]))
        spectral[lookback] = np.stack(images)
    inputs = {"jia": spectral, "tatane": candidates[indices],
              "proposed": proposed[indices, None].astype(np.float32)}
    for name in ("tatane", "proposed"):
        if np.isinf(inputs[name]).any():
            raise ValueError(f"infinite {name} feature")
    return inputs, names, previous


def prepare_data(combined: pd.DataFrame, symbol: str, cfg: dict, reference: pd.DataFrame | None = None) -> PaperDataset:
    if reference is None:
        reference_cfg = load_config(cfg["reference_config_path"])
        established = assemble_next_session_dataset(combined, symbol, reference_cfg["preprocessing"]["sample_weight_lambda"],
                                                    target_name=configured_target(cfg))
        reference = pd.DataFrame({"prediction_date": established.prediction_date,
                                  "outcome_date": established.outcome_date, "split": established.split})
    reference = reference.reset_index(drop=True)
    identities = reference.loc[reference.split.isin(["train", "valid"])].reset_index(drop=True)
    if identities.empty or reference.iloc[:len(identities)].to_dict("list") != identities.to_dict("list"):
        raise ValueError("development must be a contiguous prefix preceding test")
    own = combined.loc[combined.symbol.eq(symbol)].copy()
    daily = build_cutoff_daily(own)
    outcomes = build_outcomes(daily, build_cutoff_label(own), target_name=configured_target(cfg))
    actual = pd.DataFrame({"prediction_date": pd.to_datetime(daily.trade_date),
                           "outcome_date": pd.to_datetime(outcomes.outcome_date), "target": outcomes.target})
    joined = identities.merge(actual, on=["prediction_date", "outcome_date"], validate="one_to_one", how="left")
    if joined.target.isna().any():
        raise ValueError("reference targets cannot be preserved without dropping dates")
    inputs, names, previous = raw_inputs(own, identities.prediction_date, cfg)
    folds = build_development_folds(reference.outcome_date, reference.split, cfg["comparison"]["n_folds"],
                                    cfg["comparison"]["initial_fraction"], cfg["comparison"]["outer_purge"])
    for fold in folds:
        if identities.outcome_date.iloc[fold.train].max() >= identities.prediction_date.iloc[fold.valid[0]]:
            raise ValueError("outer training labels are unresolved at validation cutoff")
    return PaperDataset(symbol, identities, joined.target.to_numpy(dtype=int), inputs, folds, previous, names,
                        hashlib.sha256(identities.to_csv(index=False).encode()).hexdigest())


def inner_partition(data: PaperDataset, train: np.ndarray, cfg: dict) -> tuple[np.ndarray, np.ndarray]:
    n = max(1, round(len(train) * cfg["comparison"]["inner_valid_fraction"]))
    left, right = train[:-n - cfg["comparison"]["inner_purge"]], train[-n:]
    if not len(left) or data.identities.outcome_date.iloc[left].max() >= data.identities.prediction_date.iloc[right[0]]:
        raise ValueError("inner training labels are unresolved at validation cutoff")
    return left, right


def audit_inputs(data: PaperDataset, combined: pd.DataFrame, cfg: dict) -> dict:
    """Mutate label bars and all future rows; current input must be invariant."""
    own = combined.loc[combined.symbol.eq(data.symbol)].copy()
    position = len(data.y) // 2
    date = pd.Timestamp(data.identities.prediction_date.iloc[position])
    later = own.trade_date.gt(date) | (own.trade_date.eq(date) & own.timestamp.dt.hour.ge(16))
    own.loc[later, ["open", "high", "low", "close"]] *= 1.7
    own.loc[later, "volume"] *= 3
    changed, _, previous = raw_inputs(own, pd.Series([date]), cfg)
    for model in ("tatane", "proposed"):
        np.testing.assert_allclose(changed[model][0], data.inputs[model][position], rtol=0, atol=0, equal_nan=True)
    for lookback in changed["jia"]:
        np.testing.assert_array_equal(changed["jia"][lookback][0], data.inputs["jia"][lookback][position])
    np.testing.assert_array_equal(previous, data.previous_direction[[position]])
    return {"symbol": data.symbol, "passed": True, "target_contract": audit_target_prices(combined, data.symbol, cfg),
            "development_rows": len(data.y),
            "identity_hash": data.identity_hash, "mutation_prediction_date": str(date.date()),
            "test_scored": False, "cutoff_future_mutation_invariant": True,
            "input_shapes": {name: ({str(k): list(v.shape[1:]) for k, v in value.items()}
                                    if isinstance(value, dict) else list(value.shape[1:])) for name, value in data.inputs.items()},
            "warmup_nan_counts": {name: int(np.isnan(data.inputs[name]).sum()) for name in ("tatane", "proposed")}}
