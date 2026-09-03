"""Forecast-origin construction for the point-in-time spine (protocol 4.4).

The input to this module is already the destructive output of cutoff steps 4-5.
This module therefore never reaches back to the raw day frame.  It asserts that
the boundary still holds, selects the latest surviving bar dynamically and
records how many 10-minute slots that bar trails the expected origin.

An empty frame is a valid operational outcome.  It produces no origin and lets
``completeness.py`` choose the previous-close fallback without inventing an
intraday value (the 2021-04-01 feed outage in protocol 4.5).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import pandas as pd

from ..errors import ContractError
from ..io.calendar import LABEL_SESSION

#: Spacing of the pinned intraday grid (protocol 4.3/4.4).
BAR_INTERVAL = pd.Timedelta(minutes=10)


@dataclass(frozen=True)
class ForecastOrigin:
    """The latest available intraday price and its staleness diagnostics."""

    tau_star: pd.Timestamp
    L: Any | None
    L_bar_end: pd.Timestamp
    L_lag_bars: int | None
    n_bars_before_cutoff: int

    @property
    def has_origin(self) -> bool:
        """Whether an intraday origin exists before the cutoff."""
        return self.L_lag_bars is not None and not pd.isna(self.L)


def expected_origin_end(c_t: Any) -> pd.Timestamp:
    """Return the latest 10-minute grid endpoint at or before ``c_t``."""
    if c_t is None or pd.isna(c_t):
        raise ContractError(
            "cannot locate the forecast origin without a cutoff",
            first_bad_key="c_t",
            expected="a timestamp",
            actual="NaT",
        )
    return pd.Timestamp(c_t).floor("10min")


def _assert_origin_boundary(bars: pd.DataFrame, c_t: pd.Timestamp) -> None:
    required = ("timestamp", "bar_end", "session", "close")
    missing = [name for name in required if name not in bars.columns]
    if missing:
        raise ContractError(
            "forecast-origin input is missing a required column",
            first_bad_key=missing[0],
            expected=list(required),
            actual=sorted(str(name) for name in bars.columns),
        )

    after_cutoff = bars["bar_end"] > c_t
    if bool(after_cutoff.any()):
        first = bars.loc[after_cutoff].iloc[0]
        raise ContractError(
            "a post-cutoff bar reached forecast-origin construction",
            gate_id="T10-G1_CUTOFF",
            first_bad_key=str(first["bar_end"]),
            expected=f"bar_end <= {c_t}",
            actual=str(first["bar_end"]),
        )

    labels = bars["session"] == LABEL_SESSION
    if bool(labels.any()):
        first = bars.loc[labels].iloc[0]
        raise ContractError(
            "a closing-label bar reached forecast-origin construction",
            gate_id="T10-G1_CUTOFF",
            first_bad_key=str(first["bar_end"]),
            expected="session != closing_label",
            actual=LABEL_SESSION,
        )


def forecast_origin(available_bars: pd.DataFrame, c_t: Any) -> ForecastOrigin:
    """Construct ``tau*``, ``L`` and lag diagnostics from steps 4-5 output.

    ``L_lag_bars`` records the observed lag even when it exceeds the policy cap.
    The cap belongs to the completeness policy, so this pure origin calculation
    does not hard-code it or silently discard the latest observed price.
    """
    expected_end = expected_origin_end(c_t)
    cutoff = pd.Timestamp(c_t)
    _assert_origin_boundary(available_bars, cutoff)
    n_bars = int(len(available_bars))
    if n_bars == 0:
        return ForecastOrigin(
            tau_star=pd.NaT,
            L=None,
            L_bar_end=pd.NaT,
            L_lag_bars=None,
            n_bars_before_cutoff=0,
        )

    ordered = available_bars.sort_values("bar_end")
    last = ordered.iloc[-1]
    bar_end = pd.Timestamp(last["bar_end"])
    delta = expected_end - bar_end
    if delta < pd.Timedelta(0) or delta % BAR_INTERVAL != pd.Timedelta(0):
        raise ContractError(
            "forecast-origin bar is not aligned with the expected 10m endpoint",
            first_bad_key=str(bar_end),
            expected=f"a 10m-grid endpoint <= {expected_end}",
            actual=str(bar_end),
        )

    return ForecastOrigin(
        tau_star=pd.Timestamp(last["timestamp"]),
        L=last["close"],
        L_bar_end=bar_end,
        L_lag_bars=int(delta // BAR_INTERVAL),
        n_bars_before_cutoff=n_bars,
    )
