"""Completeness policy, fallback verdicts and the M2 spine frame (protocol 4.5).

Scientific values are deliberately supplied by ``CompletenessPolicy`` rather
than embedded in source.  A later stage can read and record that policy from an
approved registry/run manifest while these L2 functions remain pure.

Normal days use the registered modal expected count for their schedule regime.
A day whose early close was **published in advance** instead counts the
registered grid endpoints at or before its scheduled cutoff, and stays a model
row carrying the ``SHORT_SESSION`` flag.

A day that simply *turned out* to end early is a different case and is handled
here rather than in the cutoff.  Its ``c_t`` no longer moves with the bars, so
the last surviving bar of such a day is the last bar of the session — the
closing price under another name.  ``completeness_verdict`` therefore refuses the
model and the random-walk origin on those days and drops straight to the
previous-close fallback (``SHORT_SESSION_UNSCHEDULED``, protocol 3.6 E4, 4.5).
Under the current registry no early close was ever published, so both of the
observed early closes (``2021-03-31``, ``2025-03-28``) take this branch.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import time
from decimal import Decimal, InvalidOperation, ROUND_CEILING
from types import MappingProxyType
from typing import Any, Mapping, Sequence

import pandas as pd

from ..errors import ContractError
from ..io.calendar import SessionSchedule
from ..schemas import BAR_FRAME, ORIGIN_INFO
from .cutoff import DayCutoff, available_bars, day_cutoff
from .origin import ForecastOrigin, forecast_origin

FALLBACK_RW = "FALLBACK_RW"
FALLBACK_PREVCLOSE = "FALLBACK_PREVCLOSE"


@dataclass(frozen=True)
class CompletenessPolicy:
    """Injected completeness values that must be recorded outside source code."""

    modal_expected_bars: Mapping[str, int]
    expected_bar_ends: Mapping[str, Sequence[time]]
    completeness_ratio: Decimal | str | float
    max_lag_bars: int

    def __post_init__(self) -> None:
        modal = {str(regime): int(value) for regime, value in self.modal_expected_bars.items()}
        grid = {
            str(regime): tuple(sorted(set(values)))
            for regime, values in self.expected_bar_ends.items()
        }
        if not modal or any(value <= 0 for value in modal.values()):
            raise ContractError(
                "modal expected-bar counts must be positive",
                first_bad_key="modal_expected_bars",
                expected="a non-empty mapping of positive integers",
                actual=modal,
            )
        if set(grid) != set(modal) or any(not values for values in grid.values()):
            raise ContractError(
                "each schedule regime needs a non-empty expected-bar grid",
                first_bad_key="expected_bar_ends",
                expected=sorted(modal),
                actual={key: len(value) for key, value in grid.items()},
            )
        if any(not isinstance(value, time) for values in grid.values() for value in values):
            raise ContractError(
                "expected-bar grid values must be datetime.time objects",
                first_bad_key="expected_bar_ends",
                expected="datetime.time values",
                actual="non-time value",
            )
        try:
            ratio = Decimal(str(self.completeness_ratio))
        except InvalidOperation as error:
            raise ContractError(
                "completeness ratio is not numeric",
                first_bad_key="completeness_ratio",
                expected="0 < ratio <= 1",
                actual=self.completeness_ratio,
            ) from error
        if not Decimal("0") < ratio <= Decimal("1"):
            raise ContractError(
                "completeness ratio is outside its valid range",
                first_bad_key="completeness_ratio",
                expected="0 < ratio <= 1",
                actual=str(ratio),
            )
        if isinstance(self.max_lag_bars, bool) or int(self.max_lag_bars) < 0:
            raise ContractError(
                "forecast-origin lag cap must not be negative",
                first_bad_key="max_lag_bars",
                expected=">= 0",
                actual=self.max_lag_bars,
            )

        object.__setattr__(self, "modal_expected_bars", MappingProxyType(modal))
        object.__setattr__(self, "expected_bar_ends", MappingProxyType(grid))
        object.__setattr__(self, "completeness_ratio", ratio)
        object.__setattr__(self, "max_lag_bars", int(self.max_lag_bars))


@dataclass(frozen=True)
class CompletenessVerdict:
    """Circuit-breaker result and common fallback action for one row."""

    expected_bars: int
    minimum_bars: int
    DATA_INCOMPLETE: bool
    fallback_layer: int
    fallback_flag: str
    fallback_prediction: Any | None

    @property
    def uses_model(self) -> bool:
        return self.fallback_layer == 1


def expected_bars(cutoff: DayCutoff, policy: CompletenessPolicy) -> int:
    """Return ``expected(t)`` for a normal or dynamically shortened session."""
    regime = cutoff.session_schedule_v
    if regime not in policy.modal_expected_bars:
        raise ContractError(
            "session regime is absent from the completeness policy",
            first_bad_key=regime,
            expected=sorted(policy.modal_expected_bars),
            actual=regime,
        )
    if not cutoff.short_session:
        return policy.modal_expected_bars[regime]

    cutoff_time = pd.Timestamp(cutoff.c_t).time()
    count = sum(value <= cutoff_time for value in policy.expected_bar_ends[regime])
    if count == 0:
        raise ContractError(
            "short-session cutoff precedes every registered bar endpoint",
            first_bad_key=str(cutoff.c_t),
            expected="at least one expected endpoint <= c_t",
            actual=0,
        )
    return count


def minimum_required_bars(expected: int, policy: CompletenessPolicy) -> int:
    """Apply the injected completeness ratio with an exact ceiling."""
    if isinstance(expected, bool) or int(expected) <= 0:
        raise ContractError(
            "expected-bar count must be positive",
            first_bad_key="expected_bars",
            expected="> 0",
            actual=expected,
        )
    threshold = Decimal(int(expected)) * policy.completeness_ratio
    return int(threshold.to_integral_value(rounding=ROUND_CEILING))


def completeness_verdict(
    origin: ForecastOrigin,
    expected: int,
    policy: CompletenessPolicy,
    *,
    previous_close: Any | None = None,
    unscheduled_early_close: bool = False,
) -> CompletenessVerdict:
    """Choose model, random-walk fallback or previous-close fallback.

    ``unscheduled_early_close`` fails closed: with ``c_t`` fixed by the published
    schedule, the surviving origin of such a day is its closing bar, so neither
    the model (layer 1) nor the random walk on ``L`` (layer 2) may use it.
    """
    minimum = minimum_required_bars(expected, policy)
    count_incomplete = origin.n_bars_before_cutoff < minimum
    origin_within_cap = (
        not unscheduled_early_close
        and origin.has_origin
        and origin.L_lag_bars is not None
        and origin.L_lag_bars <= policy.max_lag_bars
    )

    if origin_within_cap and not count_incomplete:
        return CompletenessVerdict(expected, minimum, False, 1, "", None)
    if origin_within_cap:
        return CompletenessVerdict(expected, minimum, True, 2, FALLBACK_RW, origin.L)
    if previous_close is None or pd.isna(previous_close):
        raise ContractError(
            "no usable intraday origin or previous close is available",
            first_bad_key="previous_close",
            expected="P[s,t-1] for fallback layer 3",
            actual="missing",
        )
    return CompletenessVerdict(
        expected,
        minimum,
        True,
        3,
        FALLBACK_PREVCLOSE,
        previous_close,
    )


def _spine_records(
    bars: pd.DataFrame, policy: CompletenessPolicy, schedule: SessionSchedule
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    grouped = bars.sort_values(["symbol", "trade_date", "bar_end"]).groupby(
        ["symbol", "trade_date"], sort=True
    )
    for (_, _), day_bars in grouped:
        cutoff = day_cutoff(day_bars, schedule)
        visible = available_bars(day_bars, cutoff.c_t)
        origin = forecast_origin(visible, cutoff.c_t)
        rows.append(
            {
                "symbol": cutoff.symbol,
                "trade_date": cutoff.trade_date,
                "c_t": cutoff.c_t,
                "tau_star": origin.tau_star,
                "L": origin.L,
                "L_bar_end": origin.L_bar_end,
                "L_lag_bars": origin.L_lag_bars,
                "n_bars_before_cutoff": origin.n_bars_before_cutoff,
                "expected_bars": expected_bars(cutoff, policy),
                "session_flag": cutoff.flag,
            }
        )
    return rows


def build_spine_frame(
    bars: pd.DataFrame, policy: CompletenessPolicy, schedule: SessionSchedule
) -> pd.DataFrame:
    """Build the M2 frame: one origin row per ``(symbol, trade_date)``.

    The output contains no feature and no label.  It is the ``OriginInfo``
    contract consumed by M3/M4 after completeness is evaluated.
    """
    if bars.empty:
        raise ContractError(
            "cannot build a spine from an empty bar frame",
            first_bad_key="bars",
            expected="at least one (symbol, trade_date)",
            actual=0,
        )
    BAR_FRAME.validate(bars)
    frame = pd.DataFrame.from_records(_spine_records(bars, policy, schedule))
    for column in ("c_t", "tau_star", "L_bar_end"):
        if frame[column].notna().any():
            frame[column] = pd.to_datetime(frame[column])
        else:
            # pandas infers second resolution for an all-NaT list on some
            # versions; make the declared OriginInfo resolution explicit.
            frame[column] = pd.Series(pd.NaT, index=frame.index, dtype="datetime64[ns]")
    frame["L_lag_bars"] = pd.array(frame["L_lag_bars"], dtype="Int64")
    frame["n_bars_before_cutoff"] = frame["n_bars_before_cutoff"].astype("int64")
    frame["expected_bars"] = frame["expected_bars"].astype("int64")
    frame["session_flag"] = frame["session_flag"].astype("string")
    frame = frame.sort_values(["symbol", "trade_date"]).reset_index(drop=True)
    ORIGIN_INFO.validate(frame)
    return frame
