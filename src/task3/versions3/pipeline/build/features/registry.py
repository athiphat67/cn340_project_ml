"""Feature contracts, registry validation and feature-set composition.

Scientific definitions remain in protocol 03a sections 5.6-5.10.  This module
only enforces their machine-readable index and the two causal input boundaries:

* ``bars`` is :math:`B_t`, already destructively cut to ``bar_end <= c_t``;
* ``daily`` is :math:`D_t`, physically containing only rows ``d <= t-1``.

Every feature returns its own maximum information timestamp.  The aggregate
builder checks all of them before handing a feature dictionary to M4.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import date
from typing import Any

import numpy as np
import pandas as pd

from ...errors import ContractError
from ...io.registries import FeatureRegistry
from ...schemas import assert_no_banned_features

FeatureFunction = Callable[["FeatureContext"], "FeatureValue"]

BAR_COLUMNS: tuple[str, ...] = (
    "symbol",
    "trade_date",
    "timestamp",
    "bar_end",
    "session",
    "open",
    "high",
    "low",
    "close",
)
DAILY_COLUMNS: tuple[str, ...] = (
    "trade_date",
    "P",
    "L",
    "H",
    "Lo",
    "dividend",
    "xd_unknown",
    "feature_edge_ts",
)
PEER_DAILY_COLUMNS: tuple[str, ...] = (
    "trade_date",
    "L",
    "feature_edge_ts",
)


@dataclass(frozen=True)
class FeatureValue:
    """One scalar feature and the newest timestamp of input it actually used."""

    value: float
    edge_ts: pd.Timestamp

    def __post_init__(self) -> None:
        object.__setattr__(self, "value", float(self.value))
        object.__setattr__(self, "edge_ts", pd.Timestamp(self.edge_ts))


@dataclass(frozen=True)
class FeatureContext:
    """Pure point-in-time input shared by every registered feature function."""

    symbol: str
    trade_date: date
    c_t: pd.Timestamp
    bars: pd.DataFrame
    daily: pd.DataFrame
    L_lag_bars: int | None
    current_dividend: float
    current_is_xd: bool
    current_xd_unknown: bool
    current_ca_edge_ts: pd.Timestamp
    peer_bars: Mapping[str, pd.DataFrame] = field(default_factory=dict)
    peer_daily: Mapping[str, pd.DataFrame] = field(default_factory=dict)

    def __post_init__(self) -> None:
        cutoff = pd.Timestamp(self.c_t)
        ca_edge = pd.Timestamp(self.current_ca_edge_ts)
        if pd.isna(cutoff):
            raise ContractError(
                "feature context has no cutoff",
                gate_id="T10-G1_CUTOFF",
                first_bad_key="c_t",
                expected="timestamp",
                actual="NaT",
            )
        if ca_edge > cutoff:
            raise ContractError(
                "corporate-action metadata arrived after the cutoff",
                gate_id="T10-G1_CUTOFF",
                first_bad_key="current_ca_edge_ts",
                expected=f"<= {cutoff}",
                actual=str(ca_edge),
            )

        bars = _validated_bars(self.bars, self.symbol, self.trade_date, cutoff)
        daily = _validated_daily(self.daily, self.trade_date, cutoff)
        peer_bars = {
            str(symbol): _validated_bars(frame, str(symbol), self.trade_date, cutoff)
            for symbol, frame in sorted(self.peer_bars.items())
        }
        peer_daily = {
            str(symbol): _validated_peer_daily(frame, self.trade_date, cutoff)
            for symbol, frame in sorted(self.peer_daily.items())
        }
        if set(peer_bars) != set(peer_daily):
            raise ContractError(
                "current and historical peer inputs name different symbols",
                first_bad_key="peer_bars",
                expected=sorted(peer_daily),
                actual=sorted(peer_bars),
            )
        object.__setattr__(self, "c_t", cutoff)
        object.__setattr__(self, "current_ca_edge_ts", ca_edge)
        object.__setattr__(self, "bars", bars)
        object.__setattr__(self, "daily", daily)
        object.__setattr__(self, "peer_bars", peer_bars)
        object.__setattr__(self, "peer_daily", peer_daily)
        object.__setattr__(self, "current_dividend", float(self.current_dividend))
        object.__setattr__(self, "current_is_xd", bool(self.current_is_xd))
        object.__setattr__(self, "current_xd_unknown", bool(self.current_xd_unknown))

    @property
    def day_edge_ts(self) -> pd.Timestamp:
        """Midnight timestamp carrying calendar information for ``trade_date``."""
        timezone = self.c_t.tz
        return pd.Timestamp(self.trade_date).tz_localize(timezone)

    @property
    def intraday_edge_ts(self) -> pd.Timestamp:
        """Newest visible bar endpoint, or the calendar edge on an empty row."""
        if self.bars.empty:
            return self.day_edge_ts
        return pd.Timestamp(self.bars.iloc[-1]["bar_end"])

    @property
    def daily_edge_ts(self) -> pd.Timestamp:
        """Newest information edge in :math:`D_t`, or the calendar edge if empty."""
        if self.daily.empty:
            return self.day_edge_ts
        return pd.Timestamp(self.daily.iloc[-1]["feature_edge_ts"])

    def arguments(self) -> dict[str, Any]:
        """Return constructor arguments for deterministic test perturbations."""
        return {
            "symbol": self.symbol,
            "trade_date": self.trade_date,
            "c_t": self.c_t,
            "bars": self.bars,
            "daily": self.daily,
            "L_lag_bars": self.L_lag_bars,
            "current_dividend": self.current_dividend,
            "current_is_xd": self.current_is_xd,
            "current_xd_unknown": self.current_xd_unknown,
            "current_ca_edge_ts": self.current_ca_edge_ts,
            "peer_bars": self.peer_bars,
            "peer_daily": self.peer_daily,
        }


def _validated_bars(
    frame: pd.DataFrame, symbol: str, trade_date: date, cutoff: pd.Timestamp
) -> pd.DataFrame:
    missing = [column for column in BAR_COLUMNS if column not in frame.columns]
    if missing:
        raise ContractError(
            "feature bars are missing required columns",
            first_bad_key=missing[0],
            expected=list(BAR_COLUMNS),
            actual=sorted(str(column) for column in frame.columns),
        )
    extra = [str(column) for column in frame.columns if column not in BAR_COLUMNS]
    if extra:
        raise ContractError(
            "feature bars carry undeclared columns",
            first_bad_key=extra[0],
            expected=list(BAR_COLUMNS),
            actual=extra,
        )
    bars = frame.loc[:, BAR_COLUMNS].copy().sort_values("bar_end").reset_index(drop=True)
    if not bars.empty:
        wrong_key = (bars["symbol"].astype(str) != symbol) | (
            bars["trade_date"] != trade_date
        )
        if bool(wrong_key.any()):
            first = bars.loc[wrong_key].iloc[0]
            raise ContractError(
                "feature bars cross the requested symbol/day boundary",
                first_bad_key=(str(first["symbol"]), str(first["trade_date"])),
                expected=(symbol, str(trade_date)),
                actual=(str(first["symbol"]), str(first["trade_date"])),
            )
        after_cutoff = bars["bar_end"] > cutoff
        labels = bars["session"].astype(str) == "closing_label"
        if bool((after_cutoff | labels).any()):
            first = bars.loc[after_cutoff | labels].iloc[0]
            raise ContractError(
                "unavailable bar reached feature construction",
                gate_id="T10-G1_CUTOFF",
                first_bad_key=str(first["bar_end"]),
                expected=f"bar_end <= {cutoff} and session != closing_label",
                actual={
                    "bar_end": str(first["bar_end"]),
                    "session": str(first["session"]),
                },
            )
    return bars


def _validated_daily(
    frame: pd.DataFrame, trade_date: date, cutoff: pd.Timestamp
) -> pd.DataFrame:
    missing = [column for column in DAILY_COLUMNS if column not in frame.columns]
    if missing:
        raise ContractError(
            "daily feature frame is missing required columns",
            first_bad_key=missing[0],
            expected=list(DAILY_COLUMNS),
            actual=sorted(str(column) for column in frame.columns),
        )
    extra = [str(column) for column in frame.columns if column not in DAILY_COLUMNS]
    if extra:
        raise ContractError(
            "daily feature frame carries undeclared columns",
            first_bad_key=extra[0],
            expected=list(DAILY_COLUMNS),
            actual=extra,
        )
    daily = frame.loc[:, DAILY_COLUMNS].copy().sort_values("trade_date").reset_index(drop=True)
    if daily["trade_date"].duplicated().any():
        first = daily.loc[daily["trade_date"].duplicated(), "trade_date"].iloc[0]
        raise ContractError(
            "daily feature frame has duplicate dates",
            first_bad_key=str(first),
            expected="one row per trading day",
            actual="duplicate",
        )
    same_or_future = daily["trade_date"] >= trade_date
    if bool(same_or_future.any()):
        first = daily.loc[same_or_future, "trade_date"].iloc[0]
        raise ContractError(
            "daily frame was not destructively cut at t-1",
            gate_id="T10-G1_CUTOFF",
            first_bad_key=str(first),
            expected=f"trade_date < {trade_date}",
            actual=str(first),
        )
    edges = pd.to_datetime(daily["feature_edge_ts"])
    after_cutoff = edges > cutoff
    if bool(after_cutoff.any()):
        first = daily.loc[after_cutoff].iloc[0]
        raise ContractError(
            "daily input edge is after the cutoff",
            gate_id="T10-G1_CUTOFF",
            first_bad_key=str(first["trade_date"]),
            expected=f"feature_edge_ts <= {cutoff}",
            actual=str(first["feature_edge_ts"]),
        )
    daily["feature_edge_ts"] = edges
    daily["xd_unknown"] = daily["xd_unknown"].astype("bool")
    return daily


def _validated_peer_daily(
    frame: pd.DataFrame, trade_date: date, cutoff: pd.Timestamp
) -> pd.DataFrame:
    """Validate a peer series already aligned to the target symbol calendar."""
    missing = [column for column in PEER_DAILY_COLUMNS if column not in frame.columns]
    if missing:
        raise ContractError(
            "peer daily frame is missing required columns",
            first_bad_key=missing[0],
            expected=list(PEER_DAILY_COLUMNS),
            actual=sorted(str(column) for column in frame.columns),
        )
    extra = [str(column) for column in frame.columns if column not in PEER_DAILY_COLUMNS]
    if extra:
        raise ContractError(
            "peer daily frame carries undeclared columns",
            first_bad_key=extra[0],
            expected=list(PEER_DAILY_COLUMNS),
            actual=extra,
        )
    daily = (
        frame.loc[:, PEER_DAILY_COLUMNS]
        .copy()
        .sort_values("trade_date")
        .reset_index(drop=True)
    )
    if daily["trade_date"].duplicated().any():
        first = daily.loc[daily["trade_date"].duplicated(), "trade_date"].iloc[0]
        raise ContractError(
            "peer daily frame has duplicate dates",
            first_bad_key=str(first),
            expected="one row per target trading day",
            actual="duplicate",
        )
    same_or_future = daily["trade_date"] >= trade_date
    if bool(same_or_future.any()):
        first = daily.loc[same_or_future, "trade_date"].iloc[0]
        raise ContractError(
            "peer daily frame was not destructively cut at t-1",
            gate_id="T10-G1_CUTOFF",
            first_bad_key=str(first),
            expected=f"trade_date < {trade_date}",
            actual=str(first),
        )
    edges = pd.to_datetime(daily["feature_edge_ts"])
    after_cutoff = edges > cutoff
    if bool(after_cutoff.any()):
        first = daily.loc[after_cutoff].iloc[0]
        raise ContractError(
            "peer daily input edge is after the cutoff",
            gate_id="T10-G1_CUTOFF",
            first_bad_key=str(first["trade_date"]),
            expected=f"feature_edge_ts <= {cutoff}",
            actual=str(first["feature_edge_ts"]),
        )
    daily["feature_edge_ts"] = edges
    daily["L"] = daily["L"].astype("float64")
    return daily


def feature_value(value: float, *edges: Any) -> FeatureValue:
    """Construct a scalar with the maximum non-null edge in ``edges``."""
    timestamps = [pd.Timestamp(edge) for edge in edges if edge is not None and not pd.isna(edge)]
    if not timestamps:
        raise ContractError(
            "feature has no information edge",
            gate_id="T10-G1_CUTOFF",
            expected="at least one timestamp",
            actual="none",
        )
    return FeatureValue(value=float(value), edge_ts=max(timestamps))


def nan_value(*edges: Any) -> FeatureValue:
    """Return an unavailable raw feature; M4 applies the registered constant."""
    return feature_value(np.nan, *edges)


def assert_feature_edges(
    values: Mapping[str, FeatureValue], c_t: Any
) -> None:
    """Hard gate: every per-feature edge must be finite and at/before cutoff."""
    cutoff = pd.Timestamp(c_t)
    for feature_id, result in values.items():
        if pd.isna(result.edge_ts) or result.edge_ts > cutoff:
            raise ContractError(
                "feature information edge exceeds the cutoff",
                gate_id="T10-G1_CUTOFF",
                first_bad_key=feature_id,
                expected=f"feature_edge_ts <= {cutoff}",
                actual=str(result.edge_ts),
            )


def registered_functions() -> dict[str, FeatureFunction]:
    """Return every registered callable in normative registry order."""
    from . import f0, f0c, f1, f2, f3

    functions = (
        f0.f0_ret_prev_open,
        f0.f0_ret_open_L,
        f0.f0_ret_30m,
        f0.f0_range_intraday,
        f0.f0_rv_intraday,
        f0c.f0c_dow_sin,
        f0c.f0c_dow_cos,
        f0c.f0c_n_bars,
        f0c.f0c_L_lag_bars,
        f0c.f0c_is_xd,
        f0c.f0c_ca_window_open,
        f1.f1_ret_1b,
        f1.f1_ret_6b,
        f1.f1_ret_12b,
        f1.f1_slope_12b,
        f1.f1_trend_r2_12b,
        f1.f1_loc_day,
        f1.f1_z_12b,
        f1.f1_rv_6b,
        f1.f1_rv_ratio,
        f1.f1_dret_5d,
        f1.f1_dret_22d,
        f1.f1_dret_60d,
        f1.f1_dvol_5d,
        f1.f1_dvol_22d,
        f1.f1_dvol_ratio,
        f1.f1_dloc_22d,
        f1.f1_parkinson_5d,
        f1.f1_dhl_1d,
        f1.f1_gap_lag1,
        f1.f1_gap_ma5,
        f1.f1_gap_sd22,
        f2.f2_peer_ret_intraday,
        f2.f2_peer_dret_5d,
        f2.f2_peer_dret_22d,
        f2.f2_rel_ret_intraday,
        f2.f2_peer_disp,
        f2.f2_beta_60d,
        f2.f2_corr_60d,
        f2.f2_resid_intraday,
        f3.f3_wav_a2_last,
        f3.f3_wav_a2_slope,
        f3.f3_wav_re_d1,
        f3.f3_wav_re_d2,
        f3.f3_wav_d1_std,
    )
    return {function.__name__: function for function in functions}


def validate_feature_registry(
    registry: FeatureRegistry, functions: Mapping[str, FeatureFunction] | None = None
) -> None:
    """Validate IDs, order, family caps and their implementation mapping."""
    ids = registry.ids()
    if len(ids) != len(set(ids)):
        raise ContractError(
            "feature registry has duplicate IDs",
            first_bad_key="features",
            expected="unique IDs",
            actual=list(ids),
        )
    declared_total = int(registry.document.get("total_features", len(ids)))
    if declared_total != len(ids):
        raise ContractError(
            "feature registry total does not match its rows",
            first_bad_key="total_features",
            expected=len(ids),
            actual=declared_total,
        )
    assert_no_banned_features(ids)
    for family in registry.families:
        family_ids = registry.ids(family)
        if len(family_ids) != registry.cap(family):
            raise ContractError(
                "feature family count does not match its registered cap",
                first_bad_key=family,
                expected=registry.cap(family),
                actual=len(family_ids),
            )
        prefix = "f0c_" if family == "F0C" else f"{family.lower()}_"
        wrong = [feature_id for feature_id in family_ids if not feature_id.startswith(prefix)]
        if wrong:
            raise ContractError(
                "feature ID does not match its family",
                first_bad_key=wrong[0],
                expected=f"prefix {prefix}",
                actual=wrong[0],
            )
    mapping = registered_functions() if functions is None else dict(functions)
    if tuple(mapping) != ids:
        raise ContractError(
            "feature implementation mapping differs from the registry",
            first_bad_key="features",
            expected=list(ids),
            actual=list(mapping),
        )
    for feature_id, function in mapping.items():
        if function.__name__ != feature_id:
            raise ContractError(
                "feature callable name differs from its registry ID",
                first_bad_key=feature_id,
                expected=feature_id,
                actual=function.__name__,
            )


def compose_feature_set(
    registry: FeatureRegistry, symbol: str, feature_set: str
) -> tuple[str, ...]:
    """Compose the registered FS0-FS3 sets in normative feature order."""
    validate_feature_registry(registry)
    if symbol not in {"ADVANC", "KBANK"}:
        raise ContractError(
            "symbol is outside the Task 3 v3 registry",
            first_bad_key=symbol,
            expected=["ADVANC", "KBANK"],
            actual=symbol,
        )
    fs0 = registry.ids("F0") + registry.ids("F0C")
    if feature_set == "FS0":
        return fs0
    fs1 = fs0 + registry.ids("F1")
    if feature_set == "FS1":
        return fs1
    if feature_set == "FS2" and symbol != registry.symbol_scope("F2"):
        raise ContractError(
            "feature family is outside the symbol scope",
            first_bad_key="F2",
            expected=registry.symbol_scope("F2"),
            actual=symbol,
        )
    if feature_set == "FS2":
        return fs1 + registry.ids("F2")
    if feature_set == "FS3":
        peer = registry.ids("F2") if symbol == registry.symbol_scope("F2") else ()
        return fs1 + peer + registry.ids("F3")
    raise ContractError(
        "unknown feature set",
        first_bad_key=feature_set,
        expected=["FS0", "FS1", "FS2", "FS3"],
        actual=feature_set,
    )


def build_feature_values(
    context: FeatureContext, registry: FeatureRegistry, feature_set: str
) -> dict[str, FeatureValue]:
    """Evaluate one available registered feature set and assert every edge."""
    ids = compose_feature_set(registry, context.symbol, feature_set)
    functions = registered_functions()
    values = {feature_id: functions[feature_id](context) for feature_id in ids}
    assert_feature_edges(values, context.c_t)
    return values


def blocked_feature(feature_id: str, reason: str) -> FeatureValue:
    """Shared fail-closed body used by the explicitly named F2/F3 stubs."""
    raise ContractError(
        "registered feature is blocked by an unresolved dependency",
        first_bad_key=feature_id,
        expected="dependency approved and pinned",
        actual="BLOCKED",
        context={"reason": reason},
    )
