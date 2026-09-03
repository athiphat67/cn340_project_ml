"""Negative controls ``NC1`` and ``NC2`` (protocol 10.2).

A blocking gate says "nothing is wrong". A negative control says "and the gate
would have noticed if something were" — which is the only reason to believe the
first statement. Both controls here are therefore built so that they *must* fail
when the pipeline is healthy in the one direction, and pass in the other:

``NC1_FORBIDDEN_CANARY``
    Five tampered copies of a real sample, each carrying one thing protocol 4.2
    forbids: the official close as a feature, a ``closing_label`` column, a row
    whose information edge is after ``c_t``, a single feature whose own edge is
    after ``c_t``, and a cutoff widened past the published schedule.
    :func:`~.leakage.gate_cutoff` has to reject every one of them, and the
    untampered pair has to pass — otherwise "rejects everything" would be the
    trivial way to satisfy this control.

``NC2_FUTURE_PERTURBATION``
    One moment is fixed — the cutoff of an as-of day near the end of the sample
    — and *everything after it* is replaced with seeded nonsense: this day's
    post-cutoff prices, every price of every later day, and the official close
    of this day and of every day after it. The sample is rebuilt, and the key,
    the information edge, ``L`` and the whole feature matrix of every row up to
    that moment must be identical to the bit. A prediction is a function of
    exactly those columns, so an unchanged information set is an unchanged
    prediction — which is what protocol 10.2 asks for and what M7 will assert
    against a real model.

``bar_end``, ``timestamp`` and ``session`` are left alone by the perturbation on
purpose. They are what the observed session close is read from, which protocol
3.6 uses to remove a day through ``E4``; moving them is a different claim, and
it is the one-way one that ``T10-G2``'s ``DELETED_POST_CUTOFF`` variant makes.

Both controls run with a fixed seed derived by :mod:`..seeds`, are recorded with
``run_role=negative_control`` by the stage, and can never become a candidate
configuration (protocol 10.2).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any, Mapping, Sequence

import numpy as np
import pandas as pd

from ..io.calendar import SessionSchedule, cutoff_for
from ..schemas import feature_columns
from ..seeds import derive_seed
from . import leakage
from .report import (
    COVERAGE_FULL,
    COVERAGE_M5,
    STATUS_NOT_APPLICABLE,
    GateCheck,
    GateResult,
    check,
    failed,
    result,
)

CONTROL_CANARY = "NC1_FORBIDDEN_CANARY"
CONTROL_FUTURE = "NC2_FUTURE_PERTURBATION"
CONTROL_SHIFTED_TARGET = "NC3_SHIFTED_TARGET"
CONTROL_DOMAIN = "NC4_DOMAIN_CONTROLS"

#: Ledger role of every run in this module (protocol 10.2).
RUN_ROLE = "negative_control"

#: Trading days of future that ``NC2`` perturbs, counted back from the end of
#: the sample. The as-of day sits just before them (see :func:`as_of_day`).
DEFAULT_WINDOW_DAYS = 30

#: Seed coordinates of the NC2 perturbation (protocol 12.1).
NC2_CONFIG_ID = "NC2"
NC2_BLOCK_ID = "NC2"
NC2_STAGE = "audit"


# --------------------------------------------------------------------------
# NC1 — forbidden canaries
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class Canary:
    """One tampered pair of frames and the leak it carries."""

    name: str
    sample: pd.DataFrame
    features: pd.DataFrame
    leak: str


def canaries(
    sample: pd.DataFrame, features: pd.DataFrame, *, symbol: str
) -> tuple[Canary, ...]:
    """Build the five forbidden fixtures of protocol 10.2."""
    if not feature_columns(sample.columns):
        return ()
    edge_columns = [str(name) for name in features.columns if str(name).endswith("__edge_ts")]

    official_close = sample.copy()
    official_close["f0c_official_close"] = official_close["P"].map(float)

    closing_label = sample.copy()
    closing_label["closing_label"] = closing_label["P"].map(float)

    late_row = sample.copy()
    late_row.loc[late_row.index[0], "feature_edge_ts"] = pd.Timestamp(
        late_row.iloc[0]["c_t"]
    ) + pd.Timedelta(minutes=10)

    late_feature = features.copy()
    if edge_columns:
        column = edge_columns[0]
        late_feature.loc[late_feature.index[0], column] = pd.Timestamp(
            sample.iloc[0]["c_t"]
        ) + pd.Timedelta(minutes=31)

    widened = sample.copy()
    widened.loc[widened.index[0], "c_t"] = pd.Timestamp(
        widened.iloc[0]["c_t"]
    ) + pd.Timedelta(minutes=41)
    # The widened cutoff would also excuse the row edge, so move the edge with
    # it: the leak this fixture carries is the cutoff, not the edge.
    widened.loc[widened.index[0], "feature_edge_ts"] = widened.iloc[0]["c_t"]

    return (
        Canary(
            name="OFFICIAL_CLOSE_AS_FEATURE",
            sample=official_close,
            features=features,
            leak="the official close of the same day joined as a feature column",
        ),
        Canary(
            name="CLOSING_LABEL_COLUMN",
            sample=closing_label,
            features=features,
            leak="the closing-label bar reached the sample table",
        ),
        Canary(
            name="ROW_EDGE_AFTER_CUTOFF",
            sample=late_row,
            features=features,
            leak="a row whose information edge is 10 minutes after c_t",
        ),
        Canary(
            name="FEATURE_EDGE_AFTER_CUTOFF",
            sample=sample,
            features=late_feature,
            leak=f"one feature of {symbol} built from a bar 31 minutes after c_t"
            if edge_columns
            else "no per-feature edge column to tamper with",
        ),
        Canary(
            name="CUTOFF_WIDENED_PAST_SCHEDULE",
            sample=widened,
            features=features,
            leak="c_t moved past the published schedule, which would admit the answer",
        ),
    )


def nc1_forbidden_canary(
    *,
    samples: Mapping[str, pd.DataFrame],
    features: Mapping[str, pd.DataFrame],
    schedule: SessionSchedule,
    feature_registry: Any = None,
) -> GateResult:
    """Every canary must be rejected by ``T10-G1``; the clean pair must not be."""
    checks: list[GateCheck] = []
    evidence: dict[str, Any] = {}
    for symbol in sorted(samples):
        sample, raw = samples[symbol], features[symbol]

        clean = leakage.gate_cutoff(
            samples={symbol: sample},
            features={symbol: raw},
            schedule=schedule,
            feature_registry=feature_registry,
        )
        checks.append(
            check(
                not clean.failed,
                f"control_pair_passes::{symbol}",
                expected="the untampered sample passes T10-G1",
                actual=clean.status,
                first_bad_key=None
                if not clean.failed
                else clean.failed_checks[0].first_bad_key,
                note="a gate that rejects everything proves nothing",
            )
        )

        fired: dict[str, list[str]] = {}
        for canary in canaries(sample, raw, symbol=symbol):
            verdict = leakage.gate_cutoff(
                samples={symbol: canary.sample},
                features={symbol: canary.features},
                schedule=schedule,
                feature_registry=feature_registry,
            )
            fired[canary.name] = [item.name for item in verdict.failed_checks]
            checks.append(
                check(
                    verdict.failed,
                    f"{canary.name}::{symbol}",
                    expected="T10-G1 rejects the fixture",
                    actual=verdict.status,
                    first_bad_key=[symbol, canary.name],
                    note=canary.leak,
                )
            )
        if not fired:
            checks.append(
                failed(
                    f"canaries_built::{symbol}",
                    expected="five forbidden fixtures",
                    actual=0,
                    first_bad_key=symbol,
                    note="the sample carries no feature matrix to tamper with",
                )
            )
        evidence[symbol] = {"rejected_by": fired}

    return result(
        CONTROL_CANARY,
        checks,
        coverage=COVERAGE_FULL,
        evidence={"run_role": RUN_ROLE, "symbols": evidence},
    )


# --------------------------------------------------------------------------
# NC2 — future perturbation
# --------------------------------------------------------------------------


def as_of_day(sample: pd.DataFrame, *, n_days: int = DEFAULT_WINDOW_DAYS) -> date:
    """The last day whose prediction is made *before* everything this control moves.

    ``NC2`` is a statement about one moment: at ``c_t`` of this day the
    prediction exists, and nothing that happens afterwards may change it. So the
    perturbation covers the whole future of that moment — the rest of this day
    after the cutoff, and every bar and every official close of every later day
    — and the comparison covers every row up to and including it.

    Perturbing a *set* of scored days instead would prove nothing: the official
    close of day ``t`` is a legitimate input to the features of day ``t+1``
    (03a 5.3), so two perturbed days inside one window make each other's rows
    differ for an honest reason.
    """
    days = sorted(set(sample["trade_date"]))
    index = max(0, len(days) - int(n_days) - 1)
    return days[index]


def _prices(rng: np.random.Generator, size: int, like: pd.Series) -> dict[str, Any]:
    """Draw ``size`` structurally valid OHLC rows with unrecognisable values.

    Valid, because a bar that reaches the availability gate must satisfy A3
    (``low <= open, close <= high``): a perturbation that produced nonsense
    *shapes* would be caught as a broken input rather than as a leak, which is
    not what this control is asking about.
    """
    draws = rng.uniform(10.0, 5000.0, size=size)
    columns = {
        "open": draws,
        "close": draws,
        "high": draws + 1.0,
        "low": draws - 1.0,
    }
    if like.dtype == object:
        return {
            name: [Decimal(f"{value:.4f}") for value in values]
            for name, values in columns.items()
        }
    return {name: list(values) for name, values in columns.items()}


def perturb_after(
    bars: pd.DataFrame,
    labels: pd.DataFrame,
    *,
    schedule: SessionSchedule,
    as_of: date,
    symbol: str,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Replace every value that becomes known after ``c_t`` of ``as_of``.

    That is: the prices of this day's post-cutoff bars, the prices of every bar
    of every later day, and the official close of ``as_of`` and of every day
    after it. ``bar_end``, ``timestamp`` and ``session`` are left alone for the
    reason given in :func:`~.leakage.perturb_post_cutoff` — they carry the
    observed session close, whose influence protocol 3.6 grants on purpose and
    only in the direction that removes a row.

    The generator is seeded through :func:`..seeds.derive_seed`, so the fixture
    is the same on every replay (protocol 10.2, 12.1).
    """
    seed = derive_seed(symbol, NC2_CONFIG_ID, RUN_ROLE, NC2_BLOCK_ID, NC2_STAGE)
    rng = np.random.default_rng(seed)

    perturbed_bars = bars.copy().reset_index(drop=True)
    cutoffs = pd.Series(
        [cutoff_for(day, schedule) for day in perturbed_bars["trade_date"]],
        index=perturbed_bars.index,
    )
    later_day = perturbed_bars["trade_date"] > as_of
    after_cutoff_today = (perturbed_bars["trade_date"] == as_of) & (
        perturbed_bars["bar_end"] > cutoffs
    )
    future = later_day | after_cutoff_today
    n_future = int(future.sum())
    if n_future:
        values = _prices(rng, n_future, perturbed_bars["close"])
        for column, replacement in values.items():
            if column in perturbed_bars.columns:
                perturbed_bars.loc[future, column] = replacement

    perturbed_labels = labels.copy().reset_index(drop=True)
    rows = (perturbed_labels["symbol"] == symbol) & (
        perturbed_labels["trade_date"] >= as_of
    )
    n_labels = int(rows.sum())
    if n_labels:
        perturbed_labels.loc[rows, "close"] = _prices(
            rng, n_labels, perturbed_labels["close"]
        )["close"]
    return perturbed_bars, perturbed_labels


def nc2_future_perturbation(
    *,
    baseline: Mapping[str, pd.DataFrame],
    rebuilt: Mapping[str, Any],
    as_of: Mapping[str, date],
) -> GateResult:
    """Nothing a prediction was made before may change it (protocol 10.2)."""
    checks: list[GateCheck] = []
    for symbol in sorted(baseline):
        reference = baseline[symbol]
        candidate = rebuilt.get(symbol)
        moment = as_of.get(symbol)
        if not isinstance(candidate, pd.DataFrame):
            checks.append(
                failed(
                    f"rebuild::{symbol}",
                    expected="a sample rebuilt from the perturbed inputs",
                    actual=candidate,
                    first_bad_key=symbol,
                )
            )
            continue

        left = reference.loc[reference["trade_date"] <= moment]
        right = candidate.loc[candidate["trade_date"] <= moment]
        columns = [*leakage.MODEL_INPUT_COLUMNS, *feature_columns(reference.columns)]
        difference = leakage.first_difference(left, right, columns)
        checks.append(
            check(
                difference is None,
                f"information_set_is_unchanged::{symbol}",
                expected="key, edge, L and every feature identical up to the as-of day",
                actual=difference,
                first_bad_key=None if difference is None else difference["key"],
                note=f"{len(left)} rows at or before {moment}",
            )
        )

        # Two controls, because the equality above is only evidence if the
        # perturbation reached the build and stopped where it was supposed to.
        moved = leakage.first_difference(
            reference.loc[reference["trade_date"] == moment],
            candidate.loc[candidate["trade_date"] == moment],
            ["P"],
        )
        checks.append(
            check(
                moved is not None,
                f"as_of_label_really_moved::{symbol}",
                expected="P differs on the as-of row",
                actual="unchanged" if moved is None else moved["key"],
                first_bad_key=symbol,
                note="control: the label published after the cutoff was replaced",
            )
        )
        future = leakage.first_difference(
            reference.loc[reference["trade_date"] > moment],
            candidate.loc[candidate["trade_date"] > moment],
            ["P"],
        )
        checks.append(
            check(
                future is not None,
                f"future_rows_really_moved::{symbol}",
                expected="P differs after the as-of day",
                actual="unchanged" if future is None else future["key"],
                first_bad_key=symbol,
                note="control: the perturbation covers the whole future, not one row",
            )
        )
    return result(
        CONTROL_FUTURE,
        checks,
        coverage=COVERAGE_FULL,
        evidence={
            "run_role": RUN_ROLE,
            "as_of": {symbol: str(day) for symbol, day in sorted(as_of.items())},
            "seed_coordinates": {
                "config_id": NC2_CONFIG_ID,
                "model_variant": RUN_ROLE,
                "block_id": NC2_BLOCK_ID,
                "stage": NC2_STAGE,
            },
        },
    )


# --------------------------------------------------------------------------
# NC3 / NC4 — not yet
# --------------------------------------------------------------------------


def nc3_shifted_target(
    *, champion_state: str, placebo_decisions: Sequence[Mapping[str, Any]] | None = None
) -> GateResult:
    """Reject a provisional champion when any of its 20 target shifts passes."""
    if placebo_decisions is not None:
        decisions = tuple(dict(item) for item in placebo_decisions)
        eligible = [
            item for item in decisions if str(item.get("status")) == "DEV_ELIGIBLE"
        ]
        shifts = sorted(int(item.get("shift_k", -1)) for item in decisions)
        return result(
            CONTROL_SHIFTED_TARGET,
            (
                check(
                    len(decisions) == 20,
                    "placebo_count",
                    expected=20,
                    actual=len(decisions),
                    first_bad_key="NC3",
                ),
                check(
                    not eligible,
                    "no_shifted_target_passes_h_p1",
                    expected="zero DEV_ELIGIBLE placebos",
                    actual=[item.get("shift_k") for item in eligible],
                    first_bad_key=None if not eligible else eligible[0].get("shift_k"),
                ),
                check(
                    shifts == list(range(1, 21)),
                    "registered_shift_set",
                    expected=list(range(1, 21)),
                    actual=shifts,
                    first_bad_key="shift_k",
                ),
            ),
            coverage=COVERAGE_FULL,
            evidence={
                "champion_state": champion_state,
                "run_role": RUN_ROLE,
                "shifts": [22 * index for index in range(1, 21)],
                "alert_status": "NEGATIVE_CONTROL_ALERT" if eligible else "PASS",
            },
        )
    # Circular-shift placebos have no subject before a provisional champion.
    return GateResult(
        gate_id=CONTROL_SHIFTED_TARGET,
        status=STATUS_NOT_APPLICABLE,
        checks=(),
        blocking=True,
        coverage=COVERAGE_M5,
        deferred=("22k circular-shift placebos on the OOF rows (M9, after DEV_CHAMPION)",),
        evidence={"champion_state": champion_state, "run_role": RUN_ROLE},
    )


def nc4_domain_controls(
    *,
    blocked_families: Sequence[str],
    wavelet_full_truncated_equal: bool | None = None,
    peer_xd_proxy: Mapping[str, Any] | None = None,
) -> GateResult:
    """Check F3 invariance and require the F2 unadjusted-peer diagnostic."""
    if not blocked_families and (
        wavelet_full_truncated_equal is not None or peer_xd_proxy is not None
    ):
        checks: list[GateCheck] = []
        if wavelet_full_truncated_equal is not None:
            checks.append(
                check(
                    wavelet_full_truncated_equal,
                    "wavelet_full_truncated_equality",
                    expected=True,
                    actual=wavelet_full_truncated_equal,
                    first_bad_key="F3",
                )
            )
        if peer_xd_proxy is not None:
            peers = dict(peer_xd_proxy.get("peers") or {})
            checks.extend(
                (
                    check(
                        set(peers) == {"BBL", "KTB"},
                        "registered_peers_reported",
                        expected=["BBL", "KTB"],
                        actual=sorted(peers),
                        first_bad_key="F2",
                    ),
                    check(
                        str(peer_xd_proxy.get("status"))
                        == "REPORTED_UNADJUSTED_KNOWN_LIMITATION",
                        "peer_ca_limitation_disclosed",
                        expected="REPORTED_UNADJUSTED_KNOWN_LIMITATION",
                        actual=peer_xd_proxy.get("status"),
                        first_bad_key="F2",
                    ),
                )
            )
        return result(
            CONTROL_DOMAIN,
            checks,
            coverage=COVERAGE_FULL,
            evidence={
                "blocked_families": [],
                "run_role": RUN_ROLE,
                "peer_xd_proxy": dict(peer_xd_proxy or {}),
            },
        )
    return GateResult(
        gate_id=CONTROL_DOMAIN,
        status=STATUS_NOT_APPLICABLE,
        checks=(),
        blocking=True,
        coverage=COVERAGE_M5,
        deferred=(
            "wavelet FULL/TRUNCATED equality once F3 is unblocked (03a 5.14)",
            "peer-XD outlier diagnostic once I6/I7 are pinned (03a 5.14)",
        ),
        evidence={"blocked_families": list(blocked_families), "run_role": RUN_ROLE},
    )
