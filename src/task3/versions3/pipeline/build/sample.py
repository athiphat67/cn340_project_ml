"""The one sample builder of the project (protocol 4.1, 4.2).

Protocol 4.1 allows **one** code path from raw 10m bars to the sample table.
Every model, every baseline of protocol 7, the leakage gates of protocol 10 and
the live run during blind deployment call this module with the same arguments,
because the FULL-versus-TRUNCATED invariance gate only says something about the
path it was run on.

The eight steps of protocol 4.2 run here in their normative order, and the order
is the point rather than the result:

1. load the bars of ``(s, t)``      -- the caller hands them in, one symbol
2. read ``scheduled_close(t)``      -- from the session-schedule registry
3. ``c_t = min(15:59, close - 10m)``   (3b: an unpublished early close removes
   the day through E4; it never moves the cutoff)
4. **drop** every bar with ``bar_end > c_t``
5. availability gate A1-A4
6. forecast origin ``tau*``, ``L``, ``L_lag_bars``
7. features -- they see only what survived steps 4-5
8. join the label ``P`` -- last, and only in ``target.join_label``

Steps 2-6 are ``build/cutoff.py``, ``build/origin.py`` and
``build/completeness.py``; step 7 is ``build/features/``; step 8 is
``build/target.py``. This module owns the order, the daily series and the row.

Two things here are easy to get wrong and are therefore explicit:

* the daily series :math:`D_t` is **materialised without day t** before any
  lookback touches it (03a 5.3). No ``shift``, no ``mask``: the frame handed to
  a feature physically contains rows ``d <= t-1`` only, and the registry
  re-checks that before it evaluates anything;
* eligibility is **read from the split registry**, not recomputed. E1-E4 were
  decided when the registry was built and pinned; deciding them again here
  would let the two disagree without anything failing (protocol 3.10).

Layer L2: pure functions of the frames they are given. Reading the inputs and
writing the artifacts is ``stages/build.py``.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from typing import Any, Iterable, Mapping, Sequence

import numpy as np
import pandas as pd

from ..errors import ContractError
from ..io.calendar import SessionSchedule, calendar_authority
from ..io.registries import SplitRegistry
from ..runtime import TIMEZONE
from ..schemas import SAMPLE_FRAME, assert_no_banned_features, feature_columns
from . import target as target_module
from . import transforms
from .completeness import CompletenessPolicy, completeness_verdict, expected_bars
from .cutoff import DayCutoff, available_bars, day_cutoff
from .features.registry import (
    BAR_COLUMNS,
    DAILY_COLUMNS,
    PEER_DAILY_COLUMNS,
    FeatureContext,
    build_feature_values,
    compose_feature_set,
)
from .origin import ForecastOrigin, forecast_origin

#: Feature sets a build may produce. ``FS1`` is the widest set whose families
#: are unblocked (03a 5.14); ``FS2``/``FS3`` stop in ``compose_feature_set``.
DEFAULT_FEATURE_SET = "FS1"
PEER_SYMBOLS: tuple[str, ...] = ("BBL", "KTB")

#: Corporate-action event types of I4 (protocol 3.3).
XD_EVENT = "XD"
DIVIDEND_EVENT = "dividends"
OFFICIAL_XD_STATUS = "OFFICIAL_SET_BENEFIT_SIGN"

TIER_MIXED = "MIXED"


@dataclass(frozen=True)
class DayState:
    """Steps 2-6 for one trading day, before any feature is computed."""

    trade_date: date
    cutoff: DayCutoff
    visible: pd.DataFrame
    origin: ForecastOrigin
    high: float
    low: float


@dataclass(frozen=True)
class CorporateActions:
    """Point-in-time XD state of one symbol (protocol 3.3).

    ``official_dates`` holds the ex-dates after the benefit-sign clusters have
    been collapsed; ``echo_dates`` holds the second sign day of each collapsed
    pair, kept for the build report so the correction is visible rather than
    silent.
    """

    official_from: date | None
    official_dates: frozenset[date]
    dividends: Mapping[date, Decimal]
    echo_dates: frozenset[date] = frozenset()

    def state(self, trade_date: date) -> dict[str, Any]:
        """Return the XD flags and dividend amount of one day.

        Protocol 3.3: the SETSMART benefit sign is the authority from the seam
        onward; before it a Yahoo dividend event is the proxy and the row is
        flagged ``XD_UNVERIFIED``. An XD day whose amount cannot be matched
        exactly on the same date fails closed as ``XD_UNKNOWN`` and its
        overnight features become ``NaN``.
        """
        official_era = self.official_from is not None and trade_date >= self.official_from
        amount = self.dividends.get(trade_date)
        if official_era:
            is_xd = trade_date in self.official_dates
            official, unverified = is_xd, False
        else:
            is_xd = amount is not None
            official, unverified = False, is_xd
        unknown = bool(is_xd and amount is None)
        return {
            "is_xd": bool(is_xd),
            "XD_OFFICIAL": bool(official),
            "XD_UNVERIFIED": bool(unverified),
            "XD_UNKNOWN": unknown,
            "dividend": 0.0 if (amount is None or not is_xd) else float(amount),
        }


@dataclass(frozen=True)
class SampleBuild:
    """Output of one symbol's build."""

    symbol: str
    sample: pd.DataFrame
    features: pd.DataFrame
    report: dict[str, Any]


def previous_business_day(day: date) -> date:
    """The previous Mon-Fri day. Holidays are not consulted on purpose.

    A cluster separated by a public holiday therefore does not collapse and
    falls back to the fail-closed branch of :func:`collapse_sign_clusters`,
    which is the safe direction.
    """
    candidate = day - timedelta(days=1)
    while candidate.weekday() >= 5:
        candidate -= timedelta(days=1)
    return candidate


def collapse_sign_clusters(
    signs: Iterable[date], dividends: Mapping[date, Decimal]
) -> tuple[frozenset[date], frozenset[date]]:
    """Collapse a two-day benefit sign into the one ex-date it describes (3.3).

    SETSMART posts the XD benefit sign on **two consecutive business days** for
    a single dividend, while the amount source records one event, on the first
    of the two. Matching amounts date-by-date therefore produced a second,
    amount-less "XD day" for every dividend, which fail-closed rule 4 of
    protocol 3.3 turned into ``XD_UNKNOWN`` — and 03a 5.4 then voided every
    daily feature whose window covered it. Half of ``S1`` was imputed because of
    a sign that was posted twice.

    The evidence for the collapse is in the pinned ledger and needs nothing from
    outside it: read before the seal boundary, both symbols have 20 sign days
    forming 10 clusters, every cluster is exactly two business days long, and
    the amount sits on the first day of all 10. The official closes agree on
    which day is the ex-date: the price falls on the first day of the cluster,
    not on the second.

    **Fail closed on anything else.** A cluster that is not exactly two days, or
    whose first day carries no amount, keeps every one of its days as an XD date
    — the behaviour before this rule existed — so an unfamiliar shape becomes
    ``XD_UNKNOWN`` again instead of being silently reinterpreted.
    """
    days = sorted(set(signs))
    clusters: list[list[date]] = []
    for day in days:
        if clusters and previous_business_day(day) == clusters[-1][-1]:
            clusters[-1].append(day)
        else:
            clusters.append([day])

    ex_dates: set[date] = set()
    echoes: set[date] = set()
    for cluster in clusters:
        if len(cluster) == 2 and cluster[0] in dividends:
            ex_dates.add(cluster[0])
            echoes.add(cluster[1])
        else:
            ex_dates.update(cluster)
    return frozenset(ex_dates), frozenset(echoes)


def corporate_actions(symbol: str, events: Iterable[Mapping[str, Any]]) -> CorporateActions:
    """Index I4 for one symbol (protocol 3.3).

    The seam is *derived* from the ledger — the first official benefit sign —
    rather than written in, so the artifact and the rule cannot drift apart.
    Consecutive sign days are collapsed by :func:`collapse_sign_clusters` before
    anything is flagged.
    """
    official: set[date] = set()
    dividends: dict[date, Decimal] = {}
    seam: date | None = None
    for event in events:
        event_date = date.fromisoformat(str(event["event_date"]))
        kind = str(event.get("event_type"))
        official_sign = (
            kind == XD_EVENT
            and str(event.get("verification_status")) == OFFICIAL_XD_STATUS
        )
        # The seam is a property of the *source*, not of the symbol: SETSMART
        # benefit signs become authoritative for the whole ledger on the day the
        # first one appears (protocol 3.3). Taking each symbol's own first sign
        # instead would leave the other symbol on the Yahoo proxy for months.
        if official_sign and (seam is None or event_date < seam):
            seam = event_date
        if str(event.get("symbol")) != symbol:
            continue
        if official_sign:
            official.add(event_date)
        elif kind == DIVIDEND_EVENT and event.get("amount") is not None:
            amount = Decimal(str(event["amount"]))
            previous = dividends.get(event_date)
            if previous is not None and previous != amount:
                raise ContractError(
                    "corporate-action ledger has two dividend amounts for one day",
                    first_bad_key=event_date.isoformat(),
                    expected=str(previous),
                    actual=str(amount),
                    context={"symbol": symbol},
                )
            dividends[event_date] = amount
    ex_dates, echoes = collapse_sign_clusters(official, dividends)
    return CorporateActions(
        official_from=seam,
        official_dates=ex_dates,
        dividends=dividends,
        echo_dates=echoes,
    )


def day_states(
    bars: pd.DataFrame, schedule: SessionSchedule
) -> dict[date, DayState]:
    """Run steps 2-6 for every trading day the bar frame contains.

    The keys of the result are the trading-day calendar of the symbol, derived
    from the presence of bars (protocol 3.2) — including days whose only bars
    end *after* the cutoff. Two consequences matter for the invariance gate of
    M5: a bar after ``c_t`` still proves the day traded and therefore still
    occupies a place in the daily series, and the ``E4`` verdict of step 3b is
    computed from the observed close. A TRUNCATED input for ``T10-G2`` must
    therefore keep the day index intact — deleting a day's post-cutoff rows
    entirely removes the day from the calendar, which is a different universe,
    not the same universe seen earlier.
    """
    states: dict[date, DayState] = {}
    for trade_date, day_bars in bars.groupby("trade_date", sort=True):
        cutoff = day_cutoff(day_bars, schedule)          # steps 2, 3, 3b
        visible = available_bars(day_bars, cutoff.c_t)   # steps 4, 5
        origin = forecast_origin(visible, cutoff.c_t)    # step 6
        if visible.empty:
            high = low = float("nan")
        else:
            high = float(visible["high"].astype("float64").max())
            low = float(visible["low"].astype("float64").min())
        states[trade_date] = DayState(
            trade_date=trade_date,
            cutoff=cutoff,
            visible=visible,
            origin=origin,
            high=high,
            low=low,
        )
    return states


def _label_prices(labels: pd.DataFrame, symbol: str) -> dict[date, Decimal]:
    wanted = labels.loc[labels["symbol"] == symbol, ["trade_date", "close"]]
    return {
        row.trade_date: target_module.as_decimal(row.close, field="P")
        for row in wanted.itertuples(index=False)
    }


def daily_series(
    states: Mapping[date, DayState],
    prices: Mapping[date, Decimal],
    actions: CorporateActions,
    schedule: SessionSchedule,
) -> pd.DataFrame:
    """The daily causal series: one row per trading day (03a 5.3).

    ``L``, ``H`` and ``Lo`` are cutoff-consistent — they come from the bars that
    survived steps 4-5 of that day, so a completed day donates exactly what it
    would have donated while it was day ``t``. ``feature_edge_ts`` is the
    published close of the day, the moment its official close exists.
    """
    records: list[dict[str, Any]] = []
    for trade_date in sorted(states):
        state = states[trade_date]
        price = prices.get(trade_date)
        action = actions.state(trade_date)
        origin_price = state.origin.L
        records.append(
            {
                "trade_date": trade_date,
                "P": float("nan") if price is None else float(price),
                "L": float("nan") if origin_price is None else float(origin_price),
                "H": state.high,
                "Lo": state.low,
                "dividend": action["dividend"],
                "xd_unknown": action["XD_UNKNOWN"],
                "feature_edge_ts": schedule.scheduled_close(trade_date),
            }
        )
    frame = pd.DataFrame.from_records(records, columns=list(DAILY_COLUMNS))
    frame["feature_edge_ts"] = pd.to_datetime(frame["feature_edge_ts"])
    frame["xd_unknown"] = frame["xd_unknown"].astype("bool")
    return frame


def peer_series(
    peer_bars: Mapping[str, pd.DataFrame],
    target_states: Mapping[date, DayState],
) -> tuple[dict[str, pd.DataFrame], dict[str, dict[date, pd.DataFrame]]]:
    """Align peer closes to target days using only the target row's cutoff.

    A peer's own observed session close never participates.  Each peer day is
    destructively cut at the target symbol's ``c_t`` and missing peer days stay
    explicit as ``NaN`` rows so that lookback positions follow the target
    calendar exactly.
    """
    series: dict[str, pd.DataFrame] = {}
    visible_by_day: dict[str, dict[date, pd.DataFrame]] = {}
    empty = pd.DataFrame(columns=list(BAR_COLUMNS))
    for peer in sorted(peer_bars):
        frame = peer_bars[peer]
        grouped = {
            day: group.copy()
            for day, group in frame.groupby("trade_date", sort=True)
        }
        records: list[dict[str, Any]] = []
        visible_by_day[peer] = {}
        for trade_date in sorted(target_states):
            state = target_states[trade_date]
            raw = grouped.get(trade_date)
            if raw is None:
                visible = empty.copy()
            else:
                visible = available_bars(raw, state.cutoff.c_t).loc[:, list(BAR_COLUMNS)]
            visible_by_day[peer][trade_date] = visible
            if visible.empty:
                level = float("nan")
                edge = pd.Timestamp(trade_date).tz_localize(TIMEZONE)
            else:
                level = float(visible.iloc[-1]["close"])
                edge = pd.Timestamp(visible.iloc[-1]["bar_end"])
            records.append(
                {"trade_date": trade_date, "L": level, "feature_edge_ts": edge}
            )
        daily = pd.DataFrame.from_records(records, columns=list(PEER_DAILY_COLUMNS))
        daily["L"] = daily["L"].astype("float64")
        daily["feature_edge_ts"] = pd.to_datetime(daily["feature_edge_ts"])
        series[peer] = daily
    return series, visible_by_day


def eligible_days(
    symbol: str,
    trading_days: Sequence[date],
    registry: SplitRegistry,
    *,
    max_trade_date: date,
) -> tuple[list[tuple[date, str]], dict[str, int]]:
    """Read the eligible ``(trade_date, split_id)`` pairs from the registry.

    E1-E4 are not re-derived: protocol 3.10 makes the registry the authority on
    which days are rows, and a second derivation would be a second answer.
    """
    entry = registry.symbol_entry(symbol)
    universe_start = date.fromisoformat(str(entry["universe_start"]))
    universe_end = date.fromisoformat(str(entry["universe_end"]))
    excluded: dict[date, str] = {
        date.fromisoformat(str(item["trade_date"])): str(item["exclusion_id"])
        for item in registry.document["excluded_dates"]
        if str(item["symbol"]) == symbol
    }

    days: list[tuple[date, str]] = []
    dropped: dict[str, int] = {}
    for trade_date in trading_days:
        if trade_date < universe_start or trade_date > min(universe_end, max_trade_date):
            dropped["OUT_OF_WINDOW"] = dropped.get("OUT_OF_WINDOW", 0) + 1
            continue
        exclusion = excluded.get(trade_date)
        if exclusion is not None:
            dropped[exclusion] = dropped.get(exclusion, 0) + 1
            continue
        split_id = registry.split_for(trade_date)
        if split_id is None:
            dropped["NO_SPLIT"] = dropped.get("NO_SPLIT", 0) + 1
            continue
        days.append((trade_date, split_id))
    return days, dropped


def _label_tier(registry: SplitRegistry, split_id: str) -> str:
    for split in registry.splits:
        if str(split["split_id"]) == split_id:
            return str(split["label_tier"])
    raise ContractError(
        "unknown split id",
        first_bad_key=split_id,
        expected=[str(split["split_id"]) for split in registry.splits],
        actual=split_id,
    )


def _history_tier(
    registry: SplitRegistry, split_id: str, history_start: date | None
) -> str:
    """``MIXED`` when the lookback window reaches a different label tier (6.9).

    Protocol 03b 6.9 keeps the label tier of the *scored* row separate from the
    tier of the price history behind it: an early ``S1`` row may use Silver-era
    history, it must simply say so.
    """
    row_tier = _label_tier(registry, split_id)
    if history_start is None:
        return row_tier
    history_split = registry.split_for(history_start)
    if history_split is None:
        return TIER_MIXED
    return row_tier if _label_tier(registry, history_split) == row_tier else TIER_MIXED


def build_sample(
    *,
    symbol: str,
    bars: pd.DataFrame,
    labels: pd.DataFrame,
    ca_events: Iterable[Mapping[str, Any]],
    schedule: SessionSchedule,
    policy: CompletenessPolicy,
    split_registry: SplitRegistry,
    feature_registry: Any,
    max_trade_date: date,
    feature_set: str = DEFAULT_FEATURE_SET,
    peer_bars: Mapping[str, pd.DataFrame] | None = None,
) -> SampleBuild:
    """Build the sample table of one symbol (protocol 4.1, construction 4.2)."""
    feature_ids = compose_feature_set(feature_registry, symbol, feature_set)
    transforms.assert_constants_cover(feature_ids)
    assert_no_banned_features(feature_ids)

    actions = corporate_actions(symbol, ca_events)
    states = day_states(bars, schedule)                       # steps 1-6
    needs_peers = any(feature_id.startswith("f2_") for feature_id in feature_ids)
    supplied_peers = dict(peer_bars or {})
    if needs_peers and set(supplied_peers) != set(PEER_SYMBOLS):
        raise ContractError(
            "F2 needs both registered peer inputs",
            first_bad_key="peer_bars",
            expected=list(PEER_SYMBOLS),
            actual=sorted(supplied_peers),
        )
    peer_daily, peer_visible = peer_series(supplied_peers, states)
    prices = _label_prices(labels, symbol)
    daily = daily_series(states, prices, actions, schedule)
    daily_position = {row.trade_date: index for index, row in enumerate(daily.itertuples())}

    window = int(split_registry.warmup_days)
    days, dropped = eligible_days(
        symbol, sorted(states), split_registry, max_trade_date=max_trade_date
    )
    if not days:
        raise ContractError(
            "symbol has no eligible trading day in the requested window",
            first_bad_key=symbol,
            expected="at least one eligible day",
            actual=0,
        )

    rows: list[dict[str, Any]] = []
    raw_rows: list[dict[str, Any]] = []
    for trade_date, split_id in days:
        state = states[trade_date]
        cutoff, origin = state.cutoff, state.origin
        position = daily_position[trade_date]
        history = daily.iloc[max(0, position - window) : position]
        peer_history = {
            peer: frame.iloc[max(0, position - window) : position]
            for peer, frame in peer_daily.items()
        }
        current_peer_bars = {
            peer: by_day[trade_date] for peer, by_day in peer_visible.items()
        }
        action = actions.state(trade_date)
        day_edge = pd.Timestamp(trade_date).tz_localize(TIMEZONE)

        context = FeatureContext(                              # step 7
            symbol=symbol,
            trade_date=trade_date,
            c_t=cutoff.c_t,
            bars=state.visible.loc[:, list(BAR_COLUMNS)],
            daily=history,
            L_lag_bars=origin.L_lag_bars,
            current_dividend=action["dividend"],
            current_is_xd=action["is_xd"],
            current_xd_unknown=action["XD_UNKNOWN"],
            current_ca_edge_ts=day_edge,
            peer_bars=current_peer_bars,
            peer_daily=peer_history,
        )
        values = build_feature_values(context, feature_registry, feature_set)

        previous_close = None
        if position > 0:
            previous_close = prices.get(daily.iloc[position - 1]["trade_date"])
        verdict = completeness_verdict(
            origin,
            expected_bars(cutoff, policy),
            policy,
            previous_close=previous_close,
            unscheduled_early_close=cutoff.unscheduled_early_close,
        )
        if origin.L is None:
            raise ContractError(
                "eligible row has no forecast origin",
                first_bad_key=str(trade_date),
                expected="L from a bar before the cutoff (protocol 4.4)",
                actual="missing",
                context={"symbol": symbol},
            )

        edge_ts = max(result.edge_ts for result in values.values())
        if edge_ts > cutoff.c_t:
            raise ContractError(
                "row information edge is after the cutoff",
                gate_id="T10-G1_CUTOFF",
                first_bad_key=str(trade_date),
                expected=f"feature_edge_ts <= {cutoff.c_t}",
                actual=str(edge_ts),
            )

        row: dict[str, Any] = {
            "symbol": symbol,
            "trade_date": trade_date,
            "feature_edge_ts": edge_ts,
            "L": origin.L,
            "split_id": split_id,
            "session_schedule_v": cutoff.session_schedule_v,
            "calendar_authority": calendar_authority(trade_date),
            "feature_history_tier": _history_tier(
                split_registry,
                split_id,
                None if history.empty else history.iloc[0]["trade_date"],
            ),
            "fallback_layer": verdict.fallback_layer,
            "tick_band": target_module.tick_band(origin.L),
            "SHORT_SESSION": bool(cutoff.short_session),
            "DATA_INCOMPLETE": bool(verdict.DATA_INCOMPLETE),
            "XD_OFFICIAL": action["XD_OFFICIAL"],
            "XD_UNVERIFIED": action["XD_UNVERIFIED"],
            "XD_UNKNOWN": action["XD_UNKNOWN"],
            "L_lag_bars": origin.L_lag_bars,
            "n_bars_before_cutoff": origin.n_bars_before_cutoff,
            "expected_bars": verdict.expected_bars,
            "c_t": cutoff.c_t,
        }
        row.update({feature_id: values[feature_id].value for feature_id in feature_ids})
        rows.append(row)

        raw_row: dict[str, Any] = {"symbol": symbol, "trade_date": trade_date}
        for feature_id in feature_ids:
            result = values[feature_id]
            raw_row[feature_id] = result.value
            raw_row[f"{feature_id}__edge_ts"] = result.edge_ts
        raw_rows.append(raw_row)

    frame = pd.DataFrame.from_records(rows)
    raw = pd.DataFrame.from_records(raw_rows)

    filled, mask = transforms.impute_constants(frame, feature_ids)
    for feature_id in feature_ids:
        frame[feature_id] = filled[feature_id]
        raw[f"{feature_id}__imputed"] = mask[feature_id].to_numpy()

    frame = _typed_sample(frame, feature_ids)
    frame = target_module.join_label(frame, labels, symbol=symbol)   # step 8
    frame = frame.loc[:, _column_order(feature_ids)]
    SAMPLE_FRAME.validate(frame)
    assert_no_banned_features(feature_columns(frame.columns))

    raw = raw.sort_values("trade_date").reset_index(drop=True)
    raw["symbol"] = raw["symbol"].astype("string")

    report = _build_report(
        symbol=symbol,
        frame=frame,
        mask=mask,
        feature_ids=feature_ids,
        feature_set=feature_set,
        dropped=dropped,
        registry=split_registry,
        actions=actions,
        window=window,
        peer_daily=peer_daily if needs_peers else {},
    )
    return SampleBuild(symbol=symbol, sample=frame, features=raw, report=report)


def _column_order(feature_ids: Sequence[str]) -> list[str]:
    """Declared columns first, feature columns last, in registry order."""
    leading = [
        "symbol",
        "trade_date",
        "feature_edge_ts",
        "L",
        "y",
        "P",
        "split_id",
        "session_schedule_v",
        "calendar_authority",
        "label_source",
        "feature_history_tier",
        "fallback_layer",
        "tick_band",
        "SHORT_SESSION",
        "DATA_INCOMPLETE",
        "XD_OFFICIAL",
        "XD_UNVERIFIED",
        "XD_UNKNOWN",
        "L_lag_bars",
        "n_bars_before_cutoff",
        "expected_bars",
        "c_t",
    ]
    return leading + list(feature_ids)


def _typed_sample(frame: pd.DataFrame, feature_ids: Sequence[str]) -> pd.DataFrame:
    """Fix the dtypes of ``SampleFrame`` (core_structure section 5)."""
    frame = frame.sort_values("trade_date").reset_index(drop=True)
    for column in (
        "symbol",
        "split_id",
        "session_schedule_v",
        "calendar_authority",
        "feature_history_tier",
        "tick_band",
    ):
        frame[column] = frame[column].astype("string")
    for column in ("SHORT_SESSION", "DATA_INCOMPLETE", "XD_OFFICIAL", "XD_UNVERIFIED", "XD_UNKNOWN"):
        frame[column] = frame[column].astype("bool")
    frame["fallback_layer"] = frame["fallback_layer"].astype("int64")
    frame["L_lag_bars"] = pd.array(frame["L_lag_bars"], dtype="Int64")
    frame["n_bars_before_cutoff"] = frame["n_bars_before_cutoff"].astype("int64")
    frame["expected_bars"] = frame["expected_bars"].astype("int64")
    frame["feature_edge_ts"] = pd.to_datetime(frame["feature_edge_ts"])
    frame["c_t"] = pd.to_datetime(frame["c_t"])
    for feature_id in feature_ids:
        frame[feature_id] = frame[feature_id].astype("float64")
    return frame


def _counts(values: Iterable[Any]) -> dict[str, int]:
    counter: dict[str, int] = {}
    for value in values:
        key = str(value)
        counter[key] = counter.get(key, 0) + 1
    return dict(sorted(counter.items()))


def _peer_xd_proxy(peer_daily: Mapping[str, pd.DataFrame]) -> dict[str, Any]:
    """Count unadjusted peer returns above 3% as the registered XD proxy."""
    peers: dict[str, Any] = {}
    for peer, frame in sorted(peer_daily.items()):
        levels = frame["L"].to_numpy(dtype="float64")
        valid = (
            np.isfinite(levels[1:])
            & np.isfinite(levels[:-1])
            & (levels[1:] > 0.0)
            & (levels[:-1] > 0.0)
        )
        returns = np.full(max(0, len(levels) - 1), np.nan, dtype="float64")
        returns[valid] = np.log(levels[1:][valid] / levels[:-1][valid])
        outlier = np.isfinite(returns) & (np.abs(returns) > 0.03)
        dates = frame["trade_date"].iloc[1:].reset_index(drop=True)
        peers[peer] = {
            "n_return_observations": int(valid.sum()),
            "n_abs_return_gt_3pct": int(outlier.sum()),
            "dates": [str(day) for day in dates.loc[outlier]],
        }
    return {
        "status": "REPORTED_UNADJUSTED_KNOWN_LIMITATION",
        "threshold_abs_log_return": 0.03,
        "peers": peers,
    }


def _build_report(
    *,
    symbol: str,
    frame: pd.DataFrame,
    mask: pd.DataFrame,
    feature_ids: Sequence[str],
    feature_set: str,
    dropped: Mapping[str, int],
    registry: SplitRegistry,
    actions: CorporateActions,
    window: int,
    peer_daily: Mapping[str, pd.DataFrame],
) -> dict[str, Any]:
    """Row counts, fallback and imputation rates for ``build_report.json``.

    The per-split row count is checked against the split registry here: protocol
    3.10 fixes the population before the build runs, so a build that produces a
    different number of rows has changed the population without a change record.
    """
    per_split: dict[str, Any] = {}
    for split_id, group in frame.groupby(frame["split_id"].astype(str), sort=True):
        expected = registry.counts.get(symbol, {}).get(split_id, {}).get("n")
        rates = transforms.imputation_rates(mask.loc[group.index, list(feature_ids)])
        per_split[str(split_id)] = {
            "n": int(len(group)),
            "n_expected": None if expected is None else int(expected),
            "matches_registry": expected is None or int(len(group)) == int(expected),
            "fallback_layer": _counts(group["fallback_layer"]),
            "n_data_incomplete": int(group["DATA_INCOMPLETE"].sum()),
            "feature_history_tier": _counts(group["feature_history_tier"]),
            "tick_band": _counts(group["tick_band"]),
            "label_source": _counts(group["label_source"]),
            "xd": {
                "XD_OFFICIAL": int(group["XD_OFFICIAL"].sum()),
                "XD_UNVERIFIED": int(group["XD_UNVERIFIED"].sum()),
                "XD_UNKNOWN": int(group["XD_UNKNOWN"].sum()),
            },
            "L_lag_bars": _counts(group["L_lag_bars"]),
            "imputation_rate": rates,
            "imputation_over_20pct": sorted(
                name for name, rate in rates.items() if rate > 0.20
            ),
            # A registered feature that never varies carries no information for
            # this split. It stays in the matrix — the family caps of 03a 5.5
            # are normative and a build may not edit the registry — but it is
            # reported so that M6/M7 do not read a constant as a signal.
            "zero_variance_features": sorted(
                str(name)
                for name in feature_ids
                if group[name].nunique(dropna=False) <= 1
            ),
        }

    mismatched = sorted(
        split_id for split_id, entry in per_split.items() if not entry["matches_registry"]
    )
    if mismatched:
        raise ContractError(
            "built row count differs from the pinned split registry",
            first_bad_key=mismatched[0],
            expected=per_split[mismatched[0]]["n_expected"],
            actual=per_split[mismatched[0]]["n"],
            context={"symbol": symbol},
        )

    return {
        "symbol": symbol,
        "feature_set": feature_set,
        "n_features": len(feature_ids),
        "features": list(feature_ids),
        "n_rows": int(len(frame)),
        "trade_date_range": [
            str(frame["trade_date"].iloc[0]),
            str(frame["trade_date"].iloc[-1]),
        ],
        "daily_window_trading_days": int(window),
        "excluded_by_registry": dict(sorted(dropped.items())),
        "corporate_actions": {
            "official_from": None
            if actions.official_from is None
            else actions.official_from.isoformat(),
            "n_official_xd_dates": len(actions.official_dates),
            "n_dividend_amounts": len(actions.dividends),
            "n_collapsed_sign_echoes": len(actions.echo_dates),
        },
        "splits": per_split,
        "diagnostics": {
            "zero_volume_bars": (
                "NOT_AVAILABLE — io/loaders.BAR_COLUMNS withholds volume from the "
                "pipeline (03a 5.13); the protocol 4.3 diagnostic cannot be counted "
                "without weakening that boundary"
            ),
            "peer_xd_proxy": (
                _peer_xd_proxy(peer_daily)
                if peer_daily
                else {"status": "NOT_APPLICABLE", "peers": {}}
            ),
        },
    }
