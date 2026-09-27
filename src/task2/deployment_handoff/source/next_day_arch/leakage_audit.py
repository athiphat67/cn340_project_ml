"""Structural leakage checks for the next-session target and peer features."""

from __future__ import annotations

from collections.abc import Mapping

import numpy as np
import pandas as pd

from v3_arch import features as v3_features, session
from v3_arch.build_splits_30m import _assign_canonical_bar, resample_30m

from . import features as next_features
from .target import build_outcomes


def _minute(series: pd.Series) -> pd.Series:
    return series.dt.hour * 60 + series.dt.minute


def _canonical_universe(raw_by_symbol: Mapping[str, pd.DataFrame]) -> pd.DataFrame:
    frames = []
    for symbol, raw in raw_by_symbol.items():
        scoped = raw[raw["symbol"].eq(symbol)].copy()
        if scoped.empty:
            raise ValueError(f"no raw rows for symbol {symbol}")
        for column in ("open", "high", "low", "close", "volume"):
            scoped[column] = pd.to_numeric(scoped[column], errors="coerce").astype(
                "float64"
            )
        bars = resample_30m(scoped)
        bars["symbol"] = symbol
        frames.append(bars)
    return pd.concat(frames, ignore_index=True).sort_values(
        ["symbol", "trade_date", "timestamp"], kind="stable"
    )


def _assemble(raw_by_symbol: Mapping[str, pd.DataFrame]):
    bars = _canonical_universe(raw_by_symbol)
    daily = v3_features.build_cutoff_daily(bars)
    labels = v3_features.build_cutoff_label(bars)
    matrix = next_features.build_features(daily, labels)
    outcomes = build_outcomes(daily, labels)
    return daily, matrix, outcomes


def _row_index(daily: pd.DataFrame, symbol: str, trade_date: pd.Timestamp) -> int:
    rows = daily.index[
        daily["symbol"].eq(symbol)
        & pd.to_datetime(daily["trade_date"]).eq(pd.Timestamp(trade_date))
    ]
    if len(rows) != 1:
        raise ValueError(f"expected one {symbol} row for {trade_date}, found {len(rows)}")
    return int(rows[0])


def audit_raw_symbols(
    raw_by_symbol: Mapping[str, pd.DataFrame],
    target_symbol: str,
) -> dict:
    """Audit current-cutoff invariance and one-session lagging for every source."""
    if target_symbol not in raw_by_symbol:
        return {
            "pass": False,
            "violations": [f"target symbol {target_symbol} is not in the raw universe"],
        }
    if len(raw_by_symbol) < 2:
        return {
            "pass": False,
            "violations": ["peer-feature audit requires at least two symbols"],
        }
    required = {
        "timestamp",
        "trade_date",
        "symbol",
        "open",
        "high",
        "low",
        "close",
        "volume",
    }
    for symbol, raw in raw_by_symbol.items():
        if missing := required - set(raw.columns):
            return {
                "pass": False,
                "violations": [f"{symbol} missing columns: {sorted(missing)}"],
            }

    base_daily, base_X, base_outcomes = _assemble(raw_by_symbol)
    date_sets = [
        set(pd.to_datetime(frame["trade_date"]).dt.normalize())
        for frame in raw_by_symbol.values()
    ]
    common_dates = sorted(set.intersection(*date_sets))
    if len(common_dates) < 130:
        return {
            "pass": False,
            "violations": ["at least 130 common sessions are required for the audit"],
        }
    probe_position = max(65, len(common_dates) // 2)
    probe_date = pd.Timestamp(common_dates[probe_position])
    next_date = pd.Timestamp(common_dates[probe_position + 1])
    current_index = _row_index(base_daily, target_symbol, probe_date)
    next_index = _row_index(base_daily, target_symbol, next_date)

    current_invariant_by_source = {}
    next_session_lag_visible_by_source = {}
    target_return_sensitive = False
    for source_symbol, source_raw in raw_by_symbol.items():
        mutated = {name: frame.copy() for name, frame in raw_by_symbol.items()}
        frame = mutated[source_symbol]
        source_date = pd.to_datetime(frame["trade_date"]).dt.normalize()
        post_cutoff = _minute(frame["timestamp"]) >= 16 * 60
        changed_rows = source_date.eq(probe_date.normalize()) & post_cutoff
        if not changed_rows.any():
            raise ValueError(f"no post-cutoff rows found for {source_symbol} on {probe_date}")
        for column in ("open", "high", "low", "close"):
            frame.loc[changed_rows, column] = (
                frame.loc[changed_rows, column].astype("float64") * 1.37
            )
        frame.loc[changed_rows, "volume"] = (
            frame.loc[changed_rows, "volume"].astype("float64") * 2.0
        )
        changed_daily, changed_X, changed_outcomes = _assemble(mutated)
        changed_current = _row_index(changed_daily, target_symbol, probe_date)
        changed_next = _row_index(changed_daily, target_symbol, next_date)
        current_invariant_by_source[source_symbol] = bool(
            np.allclose(
                base_X.loc[current_index].to_numpy(dtype="float64"),
                changed_X.loc[changed_current].to_numpy(dtype="float64"),
                equal_nan=True,
                rtol=0.0,
                atol=1e-12,
            )
        )
        lag_columns = (
            next_features.OWN_OFFICIAL_CLOSE_FEATURES
            if source_symbol == target_symbol
            else next_features.PEER_OFFICIAL_CLOSE_FEATURES
        )
        next_session_lag_visible_by_source[source_symbol] = not np.allclose(
            base_X.loc[next_index, lag_columns].to_numpy(dtype="float64"),
            changed_X.loc[changed_next, lag_columns].to_numpy(dtype="float64"),
            equal_nan=True,
            rtol=0.0,
            atol=1e-12,
        )
        if source_symbol == target_symbol:
            before = float(base_outcomes.loc[current_index, "next_session_return"])
            after = float(changed_outcomes.loc[changed_current, "next_session_return"])
            target_return_sensitive = bool(not np.isclose(before, after))

    target_raw = raw_by_symbol[target_symbol].copy().sort_values(
        "timestamp", kind="stable"
    )
    source_minute = _minute(target_raw["timestamp"])
    canonical = target_raw["timestamp"].map(_assign_canonical_bar)
    feature_source = source_minute[
        canonical.map(lambda value: value in v3_features.FEATURE_BAR_TIMES)
    ]
    label_source = source_minute[
        canonical.map(lambda value: value == session.CUTOFF_TIME)
    ]
    timestamp_ordered = bool(
        len(feature_source)
        and len(label_source)
        and int(feature_source.max()) < 16 * 60
        and int(label_source.max()) >= 16 * 60 + 30
    )
    target_rows = base_daily["symbol"].eq(target_symbol)
    target_outcomes = base_outcomes.loc[target_rows]
    target_daily = base_daily.loc[target_rows]
    valid = target_outcomes["outcome_date"].notna()
    next_session_aligned = bool(
        valid.any()
        and (
            pd.to_datetime(target_outcomes.loc[valid, "outcome_date"]).to_numpy()
            > pd.to_datetime(target_daily.loc[valid, "trade_date"]).to_numpy()
        ).all()
    )

    violations = []
    for source_symbol, passed in current_invariant_by_source.items():
        if not passed:
            violations.append(
                f"{source_symbol} post-cutoff mutation changed the current target feature row"
            )
    for source_symbol, passed in next_session_lag_visible_by_source.items():
        if not passed:
            violations.append(
                f"{source_symbol} official-close mutation was not visible one session later"
            )
    if not target_return_sensitive:
        violations.append("target close mutation did not change the target return")
    if not next_session_aligned:
        violations.append("an outcome date does not follow its prediction date")
    if not timestamp_ordered:
        violations.append("raw feature and close-label timestamps are not strictly ordered")
    return {
        "pass": not violations,
        "symbol": target_symbol,
        "universe": sorted(raw_by_symbol),
        "probe_date": str(probe_date.date()),
        "next_session_date": str(next_date.date()),
        "post_cutoff_feature_invariant_by_source": current_invariant_by_source,
        "official_close_visible_next_session_by_source": (
            next_session_lag_visible_by_source
        ),
        "post_cutoff_feature_invariant": all(
            current_invariant_by_source.values()
        ),
        "post_cutoff_target_sensitive": target_return_sensitive,
        "next_session_alignment": next_session_aligned,
        "target_close_after_feature_cutoff": timestamp_ordered,
        "max_feature_source_minute": (
            int(feature_source.max()) if len(feature_source) else None
        ),
        "max_label_source_minute": (
            int(label_source.max()) if len(label_source) else None
        ),
        "violations": violations,
    }
