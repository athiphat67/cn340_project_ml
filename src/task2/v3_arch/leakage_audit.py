"""Structural timestamp and alignment gates for v3 raw intraday data."""

from __future__ import annotations

import numpy as np
import pandas as pd

from . import features, session, target
from .build_splits_30m import _assign_canonical_bar, resample_30m


def _minute(series: pd.Series) -> pd.Series:
    return series.dt.hour * 60 + series.dt.minute


def _assemble(raw: pd.DataFrame, symbol: str) -> tuple[pd.DataFrame, pd.DataFrame, pd.Series]:
    bars = resample_30m(raw)
    bars["symbol"] = symbol
    daily = features.build_cutoff_daily(bars)
    label = features.build_cutoff_label(bars)
    X = features.build_features(daily)
    y = target.build_target(daily, label)
    return daily, X, y


def audit_raw_symbol(raw: pd.DataFrame, symbol: str) -> dict:
    """Return behavioral evidence that features precede the closing label."""
    violations: list[str] = []
    required = {"timestamp", "trade_date", "symbol", "open", "high", "low", "close", "volume"}
    missing = required - set(raw.columns)
    if missing:
        return {"pass": False, "violations": [f"missing columns: {sorted(missing)}"]}
    scoped = raw[raw["symbol"] == symbol].copy().sort_values("timestamp", kind="stable")
    if scoped.empty:
        return {"pass": False, "violations": [f"no raw rows for symbol {symbol}"]}
    for column in ("open", "high", "low", "close", "volume"):
        scoped[column] = pd.to_numeric(scoped[column], errors="coerce").astype("float64")

    base_daily, base_X, base_y = _assemble(scoped, symbol)
    source_minute = _minute(scoped["timestamp"])
    mutated = scoped.copy()
    post = source_minute >= 16 * 60
    day_code = pd.factorize(mutated["trade_date"])[0]
    factor = np.where(day_code % 2 == 0, 1.37, 0.73)
    for column in ("open", "high", "low", "close"):
        mutated.loc[post, column] = mutated.loc[post, column].astype(float) * factor[post]
    mutated.loc[post, "volume"] = mutated.loc[post, "volume"].astype(float) * 2.0
    _, changed_X, changed_y = _assemble(mutated, symbol)
    invariant = base_X.shape == changed_X.shape and np.allclose(
        base_X.to_numpy(dtype="float64"),
        changed_X.to_numpy(dtype="float64"),
        equal_nan=True,
        rtol=0.0,
        atol=1e-12,
    )
    if not invariant:
        violations.append("a bar at or after 16:00 changed an assembled feature")

    pre_mutated = scoped.copy()
    latest_pre_cutoff = int(source_minute[source_minute < 16 * 60].max())
    pre = source_minute == latest_pre_cutoff
    pre_mutated.loc[pre, "close"] = pre_mutated.loc[pre, "close"] * 1.11
    _, pre_changed_X, _ = _assemble(pre_mutated, symbol)
    pre_cutoff_sensitive = not np.allclose(
        base_X.to_numpy(dtype="float64"),
        pre_changed_X.to_numpy(dtype="float64"),
        equal_nan=True,
        rtol=0.0,
        atol=1e-12,
    )
    if not pre_cutoff_sensitive:
        violations.append("the latest pre-cutoff source-bar control did not change any feature")

    canonical = scoped["timestamp"].map(_assign_canonical_bar)
    feature_source = source_minute[canonical.map(lambda value: value in features.FEATURE_BAR_TIMES)]
    label_source = source_minute[canonical.map(lambda value: value == session.CUTOFF_TIME)]
    ordering = bool(
        len(feature_source)
        and len(label_source)
        and int(feature_source.max()) < 16 * 60
        and int(label_source.max()) >= 16 * 60 + 30
    )
    if not ordering:
        violations.append("raw feature and target source timestamps are not strictly ordered")

    bars = resample_30m(scoped)
    bars["symbol"] = symbol
    label = features.build_cutoff_label(bars).reset_index(drop=True)
    aligned_label = base_daily[["symbol", "trade_date"]].merge(
        label[["symbol", "trade_date", "label_close"]],
        on=["symbol", "trade_date"], how="left",
    )
    previous = aligned_label["label_close"].shift(1)
    manual = aligned_label["label_close"].gt(previous).astype(float).copy()
    manual.loc[previous.isna()] = np.nan
    aligned = len(manual) == len(base_y) and np.allclose(
        manual.to_numpy(dtype="float64"),
        base_y.to_numpy(dtype="float64"),
        equal_nan=True,
    )
    if not aligned:
        violations.append("target is not aligned to the current day's closing bar")

    target_changed = not np.allclose(
        base_y.to_numpy(dtype="float64"),
        changed_y.to_numpy(dtype="float64"),
        equal_nan=True,
    )
    if not target_changed:
        violations.append("post-cutoff mutation did not affect the target control")

    return {
        "pass": not violations,
        "symbol": symbol,
        "rows": int(len(scoped)),
        "days": int(scoped["trade_date"].nunique()),
        "post_cutoff_feature_invariant": invariant,
        "pre_cutoff_feature_sensitive": pre_cutoff_sensitive,
        "post_cutoff_target_sensitive": target_changed,
        "target_occurs_after_features": ordering,
        "target_alignment": aligned,
        "max_feature_source_minute": int(feature_source.max()) if len(feature_source) else None,
        "max_target_source_minute": int(label_source.max()) if len(label_source) else None,
        "violations": violations,
    }
