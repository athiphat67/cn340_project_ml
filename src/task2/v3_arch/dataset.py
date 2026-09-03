"""Dataset assembly seam (Seam A) for the v3 pipeline.

Turns validated 30m split parquets into per-symbol modeling datasets:

- one row per trading day per symbol,
- features built only from bars up to the 16:00 cutoff (13 grouped v2 features
  recomputed on the cutoff daily OHLCV series, plus ``r_open_to_cutoff`` and
  ``vwap_drift``),
- a leakage-safe same-day target from the 16:30 SET close,
- a non-feature ``sample_weight`` column,
- sliced train/valid by the chronological ``split`` label.

The dataset is assembled on the combined (train+valid) per-symbol series so
boundary rows see prior history, then assigned to splits by label.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

from . import features as feats
from . import load_data, sample_weight as sw, session, target as target_mod


@dataclass
class AssembledDataset:
    """One symbol's daily modeling dataset plus per-split views."""

    symbol: str
    daily: pd.DataFrame
    X: pd.DataFrame
    target: pd.Series
    sample_weight: pd.Series
    splits: dict[str, pd.Index] = field(default_factory=dict)

    def view(self, split: str) -> dict[str, pd.DataFrame]:
        indices = self.splits[split]
        return {
            "X": self.X.loc[indices],
            "y": self.target.loc[indices],
            "weight": self.sample_weight.loc[indices],
        }


def assemble_symbol_dataset(
    combined: pd.DataFrame,
    symbol: str,
    split_dir: str | Path,
    split_files: dict[str, str],
    lam: float,
) -> AssembledDataset:
    """Assemble the dataset for one symbol from the combined 30m frame.

    ``combined`` is the train+valid concatenation (see load_data.combine_splits).
    The row split is recovered from the ``split`` label column carried by the
    combined frame.
    """
    sub = combined[combined["symbol"] == symbol].sort_values(
        ["trade_date", "timestamp"], kind="stable"
    ).reset_index(drop=True)

    daily = feats.build_cutoff_daily(sub)
    label = feats.build_cutoff_label(sub)
    X = feats.build_features(daily)
    y = target_mod.build_target(daily, label)
    set_return = target_mod.daily_set_return(daily, label)
    weight = sw.sample_weight_from_dates(
        set_return, pd.to_datetime(daily["trade_date"]), lam=lam
    )

    valid = feats_enabled_mask(X) & y.notna().to_numpy() & weight.notna().to_numpy()
    daily = daily.loc[valid].reset_index(drop=True)
    X = X.loc[valid].reset_index(drop=True)
    y = y.loc[valid].reset_index(drop=True)
    weight = weight.loc[valid].reset_index(drop=True)

    day_split = sub.drop_duplicates("trade_date")[["trade_date", "split"]].set_index("trade_date")["split"]
    splits: dict[str, pd.Index] = {}
    for name in split_files:
        mask = daily["trade_date"].map(lambda d: day_split.get(d, None) == name)
        mask = mask.fillna(False).astype(bool).to_numpy()
        splits[name] = daily.index[mask]

    return AssembledDataset(
        symbol=symbol,
        daily=daily,
        X=X,
        target=y,
        sample_weight=weight,
        splits=splits,
    )


def feats_enabled_mask(X: pd.DataFrame) -> pd.Series:
    return X.notna().all(axis=1)


def load_combined(split_dir: str | Path, split_files: dict[str, str]) -> pd.DataFrame:
    frames = load_data.load_split_frames(split_dir, split_files)
    return load_data.combine_splits(frames)


# ---------------------------------------------------------------------------
# Leakage gate
# ---------------------------------------------------------------------------
def _minute(ts: pd.Series) -> pd.Series:
    return ts.dt.hour * 60 + ts.dt.minute


def verify_no_future_bars(daily: pd.DataFrame, combined: pd.DataFrame) -> dict:
    """Strict bar-boundary leak check: no feature aggregates any bar at/after 16:00.

    The canonical 16:00 bar (16:00-16:40) carries the closing auction whose close
    equals the SET daily close at 16:30; it must never enter features. For every
    assembled row we verify against the raw 30m bars that:

    - the feature ``close`` equals the 15:30-timestamp bar's close,
    - the feature ``volume`` equals the sum of volume over bars strictly before
      16:00 (i.e. 09:30..15:30),
    - the feature ``vwap`` equals the volume-weighted price over those same bars.

    Returns a dict with ``pass``, ``violations`` and ``max_diff_*`` evidence.
    """
    feature_minutes = {session.bar_time_to_minutes(t) for t in feats.FEATURE_BAR_TIMES}
    c = combined.copy()
    c["trade_date"] = pd.to_datetime(c["trade_date"])
    c["_minute"] = _minute(c["timestamp"])
    before = c[c["_minute"].isin(feature_minutes)].copy()
    before["_price_bias"] = (0.5 * (before["high"] + before["low"])).astype("float64")
    before["_vp"] = before["_price_bias"] * before["volume"]
    ref = before.groupby(["symbol", "trade_date"], sort=True).agg(
        close=("close", "last"),
        volume=("volume", "sum"),
        vp=("_vp", "sum"),
    )
    ref["vwap"] = ref["vp"] / ref["volume"].replace(0.0, np.nan)

    tol = 1e-6
    violations: list[str] = []
    max_close, max_vol, max_vwap = 0.0, 0.0, 0.0
    checked = 0
    for _, row in daily.iterrows():
        key = (row["symbol"], pd.Timestamp(row["trade_date"]))
        if key not in ref.index:
            violations.append(
                f"{key[0]} {row['trade_date']} has no pre-16:00 bars (reference missing)"
            )
            continue
        r = ref.loc[key]
        checked += 1
        d_close = float(row["close"] - r["close"])
        d_vol = float(row["volume"] - r["volume"])
        d_vwap = float(
            (row["vwap"] - r["vwap"]) if pd.notna(row["vwap"]) and pd.notna(r["vwap"]) else 0.0
        )
        max_close = max(max_close, abs(d_close))
        max_vol = max(max_vol, abs(d_vol))
        max_vwap = max(max_vwap, abs(d_vwap))
    if max_close > tol:
        violations.append(f"max |close - 15:30 close| = {max_close:.6f} > 0 (post-cutoff close leaked)")
    if max_vol > tol:
        violations.append(f"max |volume - sum(<=15:30)| = {max_vol:.6f} > 0 (post-cutoff volume leaked)")
    if max_vwap > tol:
        violations.append(f"max |vwap - vwap(<=15:30)| = {max_vwap:.6f} > 0 (post-cutoff price leaked)")
    return {
        "pass": not violations,
        "violations": violations,
        "max_diff_close": max_close,
        "max_diff_volume": max_vol,
        "max_diff_vwap": max_vwap,
        "rows_checked": checked,
    }


def leakage_gate_report(dataset: AssembledDataset, split: str = "train") -> dict:
    """Leakage diagnostics on the assembled dataset.

    Returns a dict with boolean ``pass`` and per-check text. A strict bar-boundary
    time-gap check (``verify_no_future_bars``) is the authoritative no-leakage
    guarantee; feature-label correlation and train/valid drift are reported as
    context but do not by themselves block the bake-off for a same-day target,
    where intraday trend features legitimately correlate with the label.
    """
    view = dataset.view(split)
    X, y = view["X"], view["y"].astype(float)
    y_bin = y.values
    n_pos = int(np.sum(y_bin == 1))
    n_neg = int(np.sum(y_bin == 0))
    corr = {}
    for col in X.columns:
        vals = X[col].to_numpy(dtype="float64")
        std = np.std(vals)
        corr[col] = float(np.corrcoef(vals, y_bin)[0, 1]) if std > 0 and not np.isnan(std) else 0.0

    train_view = dataset.view("train")
    valid_view = dataset.view("valid")
    drift = 0.0
    if len(train_view["X"]) and len(valid_view["X"]):
        means_t = train_view["X"].mean().to_numpy()
        means_v = valid_view["X"].mean().to_numpy()
        scale = train_view["X"].std().to_numpy() + 1e-8
        drift = float(np.max(np.abs(means_v - means_t) / scale))

    checks = {
        "rows": int(len(X)),
        "up_share": (n_pos / (n_pos + n_neg)) if (n_pos + n_neg) else 0.0,
        "n_features": int(X.shape[1]),
        "max_abs_feature_label_corr": float(max((abs(v) for v in corr.values()), default=0.0)),
        "max_standardized_drift": drift,
        "pass": drift < 1.0,
    }
    return checks