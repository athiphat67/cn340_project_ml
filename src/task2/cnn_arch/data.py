"""Original row membership with own-stock-only spectrogram construction."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

from next_day_arch.comparison import build_development_folds
from next_day_arch.dataset import assemble_next_session_dataset, load_all_history
from next_day_arch.target import build_outcomes, configured_target, NEXT_SESSION_TARGET, NEXT_SESSION_OPEN_CLOSE_TARGET
from v3_arch.config import load_config
from v3_arch.build_splits_30m import row_signature
from v3_arch.features import FEATURE_BAR_TIMES, build_cutoff_daily, build_cutoff_label
from v3_arch.load_data import validate_schema
from v3_arch.sample_weight import sample_weight_from_dates

from .spectral import spectrogram


def file_hash(path: str | Path) -> str:
    """Hash inputs without exposing their contents or modifying them."""
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def original_history(cfg: dict) -> tuple[pd.DataFrame, dict]:
    """Load the existing files only after verifying their manifest hashes."""
    reference_cfg = load_config(cfg["reference_config_path"])
    manifest = json.loads(Path(reference_cfg["data"]["manifest_path"]).read_text(encoding="utf-8"))
    hashes = {}
    for label, filename in reference_cfg["data"]["split_files"].items():
        path = Path(reference_cfg["data"]["split_dir"]) / filename
        # The established manifest records canonical row hashes, not Parquet
        # byte hashes. Check that contract, then separately pin the exact bytes.
        if row_signature(pd.read_parquet(path)) != manifest["combined"][label]["sha256"]:
            raise ValueError(f"original {label} dataset row hash differs from its manifest")
        hashes[label] = file_hash(path)
    combined = load_all_history(reference_cfg)
    combined["trade_date"] = pd.to_datetime(combined["trade_date"])
    return combined, hashes


@dataclass
class SpectralDataset:
    """Reference identities and supervision; input tensors never contain these."""

    symbol: str
    reference: pd.DataFrame
    identities: pd.DataFrame
    tensors: dict[int, np.ndarray]
    y: np.ndarray
    returns: pd.Series
    prediction_date: pd.Series
    outcome_date: pd.Series
    split: pd.Series
    folds: list
    identity_hash: str

    def weights(self, indices: np.ndarray, lam: float) -> np.ndarray:
        """Re-anchor the shared return/recency weighting to this training end."""
        returns = self.returns.iloc[indices].reset_index(drop=True)
        dates = self.outcome_date.iloc[indices].reset_index(drop=True)
        return sample_weight_from_dates(returns, dates, lam).to_numpy(dtype=np.float32)


def prepare_data(combined: pd.DataFrame, symbol: str, cfg: dict,
                 reference: pd.DataFrame | None = None) -> SpectralDataset:
    """Attach both representations to exact original eligible development rows."""
    if symbol not in {"KBANK", "ADVANC"}:
        raise ValueError(f"unsupported stock {symbol}")
    if reference is None:
        established = assemble_next_session_dataset(combined, symbol, cfg["preprocessing"]["sample_weight_lambda"],
                                                    target_name=configured_target(cfg))
        reference = pd.DataFrame({"prediction_date": established.prediction_date,
                                  "outcome_date": established.outcome_date,
                                  "split": established.split})
    reference = reference.copy().reset_index(drop=True)
    own = combined.loc[combined.symbol.eq(symbol)].sort_values("timestamp", kind="stable").copy()
    violations = validate_schema(own)
    if violations:
        raise ValueError("canonical bars invalid: " + "; ".join(violations[:4]))
    daily = build_cutoff_daily(own)
    target_name = configured_target(cfg)
    outcomes = build_outcomes(daily, build_cutoff_label(own), target_name=target_name)
    actual = pd.DataFrame({"prediction_date": pd.to_datetime(daily.trade_date),
                           "outcome_date": pd.to_datetime(outcomes.outcome_date),
                           "target": outcomes.target,
                           "return": outcomes["next_session_return" if target_name == NEXT_SESSION_TARGET else "target_return"]})
    identity = reference.loc[reference.split.isin(["train", "valid"])].reset_index(drop=True)
    joined = identity.merge(actual, on=["prediction_date", "outcome_date"], how="left", validate="one_to_one")
    if joined[["target", "return"]].isna().any().any():
        raise ValueError("original reference rows cannot be relabeled without dropping dates")
    visible_times = {time.strftime("%H:%M") for time in FEATURE_BAR_TIMES}
    visible = own.loc[own.timestamp.dt.strftime("%H:%M").isin(visible_times)]
    sessions = list(visible.groupby("trade_date", sort=True))
    session_indices = {pd.Timestamp(date): number for number, (date, _) in enumerate(sessions)}
    tensors = {lookback: [] for lookback in cfg["representation"]["lookbacks"]}
    for date in identity.prediction_date:
        endpoint = session_indices[pd.Timestamp(date)]
        for lookback in tensors:
            start = endpoint - lookback + 1
            if start < 1:
                raise ValueError(f"insufficient history for original row {symbol} {date} ({lookback})")
            chunks = [frame.close.to_numpy(dtype=np.float64) for _, frame in sessions[start:endpoint + 1]]
            if any(len(chunk) != 10 for chunk in chunks):
                raise ValueError("history does not have ten cutoff-visible bars per session")
            previous = float(sessions[start - 1][1].close.iloc[-1])
            prices = np.concatenate([np.asarray([previous]), *chunks])
            tensors[lookback].append(spectrogram(prices, cfg["representation"]["window"], cfg["representation"]["hop"]))
    # Keep original full-history indices for the existing fold builder, then map
    # onto the development-only arrays. No test labels or tensors are retained.
    folds = build_development_folds(reference.outcome_date, reference.split,
                                    cfg["comparison"]["n_folds"], cfg["comparison"]["initial_fraction"],
                                    cfg["comparison"]["outer_purge"])
    if not reference.split.isin(["train", "valid"]).to_numpy().nonzero()[0].tolist() == list(range(len(identity))):
        raise ValueError("development rows must precede historical test rows")
    identity_hash = hashlib.sha256(identity.to_csv(index=False).encode()).hexdigest()
    return SpectralDataset(symbol, reference, identity, {key: np.stack(value) for key, value in tensors.items()},
                           joined.target.to_numpy(dtype=int), joined["return"], identity.prediction_date,
                           identity.outcome_date, identity.split, folds, identity_hash)


def inner_partition(data: SpectralDataset, outer_train: np.ndarray, cfg: dict) -> tuple[np.ndarray, np.ndarray]:
    """Preserve latest-15% inner validation and purge only its preceding row."""
    n_valid = max(1, int(round(len(outer_train) * cfg["comparison"]["inner_valid_fraction"])))
    train, valid = outer_train[:-n_valid - 1], outer_train[-n_valid:]
    if not len(train) or data.outcome_date.iloc[train].max() >= data.prediction_date.iloc[valid[0]]:
        raise ValueError("inner training outcomes must resolve before first validation cutoff")
    return train, valid


def audit_target_prices(combined: pd.DataFrame, symbol: str, cfg: dict) -> dict:
    """Independently check next-session date/price alignment and price sensitivity."""
    target_name = configured_target(cfg)
    if target_name != NEXT_SESSION_OPEN_CLOSE_TARGET:
        return {"target": target_name, "next_open_close_checked": False}
    own = combined.loc[combined.symbol.eq(symbol)].sort_values('timestamp', kind='stable')
    daily = build_cutoff_daily(own).sort_values('trade_date').reset_index(drop=True)
    label = build_cutoff_label(own)
    outcomes = build_outcomes(daily, label, target_name=target_name)
    closes = label.set_index('trade_date').label_close.reindex(daily.trade_date).reset_index(drop=True)
    next_open, next_close = daily.open.shift(-1), closes.shift(-1)
    valid = np.isfinite(next_open) & np.isfinite(next_close) & next_open.gt(0) & next_close.gt(0)
    np.testing.assert_array_equal(outcomes.target[valid], (next_close[valid] > next_open[valid]).astype(float))
    np.testing.assert_allclose(outcomes.target_return[valid], next_close[valid] / next_open[valid] - 1)
    assert outcomes.outcome_date[valid].tolist() == daily.trade_date.shift(-1)[valid].tolist()
    eligible = np.flatnonzero(valid.to_numpy())
    if not len(eligible):
        raise ValueError('no next-session prices available to audit')
    row = int(eligible[len(eligible) // 2])
    altered = label.copy()
    altered.loc[altered.trade_date.eq(daily.trade_date.iloc[row]), 'label_close'] *= 1.37
    current_mutation = build_outcomes(daily, altered, target_name=target_name)
    assert current_mutation.target.iloc[row] == outcomes.target.iloc[row]
    assert current_mutation.target_return.iloc[row] == outcomes.target_return.iloc[row]
    changed_daily = daily.copy()
    changed_daily.loc[row + 1, 'open'] = next_close.iloc[row] * (2 if outcomes.target.iloc[row] else .5)
    assert build_outcomes(changed_daily, label, target_name=target_name).target.iloc[row] != outcomes.target.iloc[row]
    altered = label.copy()
    altered.loc[altered.trade_date.eq(daily.trade_date.iloc[row + 1]), 'label_close'] = next_open.iloc[row] * (.5 if outcomes.target.iloc[row] else 2)
    assert build_outcomes(daily, altered, target_name=target_name).target.iloc[row] != outcomes.target.iloc[row]
    return {"target": target_name, "next_open_close_checked": True,
            "current_close_target_invariant": True, "future_open_target_sensitive": True,
            "future_close_target_sensitive": True, "next_trading_session_alignment": True}
