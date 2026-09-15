"""Row assembly: origin, target and the as-of feature matrix (protocol §2, §4.4).

The daily frame handed to the formulas is a slice that stops before day ``t``
(FEATURES.md §3.6), so no shift, mask or rolling window can reach today's
label. Today enters only as the three scalars the spec allows: ``L_t``,
``delta_t`` and the partial-day return built from them.

``P_t`` is read exactly once per row, after every feature exists, to form the
target. ``gates.assert_target_isolated`` re-checks that separation.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Sequence

from .clock import SessionClock
from .config import M2Config
from .features import (DailyRow, IntradayView, Value, build_f0, build_f0c, build_f1, build_f2,
                       build_f3, build_f4, build_f4q, impute, ALL_FEATURES)
from .frames import IntradayDay, load_ca, load_intraday, load_labels

OK = "OK"
NO_VALID_ORIGIN = "NO_VALID_ORIGIN"
ORIGIN_STALE = "ORIGIN_STALE"
NO_GOLD_LABEL = "NO_GOLD_LABEL"
M1_DISPOSITION = "M1_DISPOSITION"
WARM_UP = "WARM_UP"

#: Statuses that can never be scored; the population is cut on their union (S25).
UNSCORABLE = (NO_VALID_ORIGIN, ORIGIN_STALE, NO_GOLD_LABEL, M1_DISPOSITION, WARM_UP)


@dataclass
class Row:
    symbol: str
    day: date
    status: str
    origin: float | None
    origin_minute: int | None
    origin_age_seconds: int | None
    label_gold: float | None
    label_arm: float | None
    y: float | None                      # gold target, for scoring
    y_train: float | None                # arm target, for fitting
    features: dict[str, float] = field(default_factory=dict)
    reasons: dict[str, str] = field(default_factory=dict)
    feature_edge_minute: int | None = None
    feature_edge_date: date | None = None
    disposition: str | None = None

    @property
    def scorable(self) -> bool:
        return self.status == OK and self.y is not None

    def vector(self, names: Sequence[str]) -> list[float]:
        return [self.features[name] for name in names]


@dataclass
class Dataset:
    rows: dict[tuple[str, date], Row]
    calendar: dict[str, tuple[date, ...]]
    clock: SessionClock
    build_report: dict[str, Any]

    def symbol_rows(self, symbol: str) -> list[Row]:
        return [self.rows[(symbol, day)] for day in self.calendar[symbol]
                if (symbol, day) in self.rows]


def _log(numerator: float | None, denominator: float | None) -> float | None:
    if numerator is None or denominator is None or numerator <= 0 or denominator <= 0:
        return None
    return math.log(numerator / denominator)


def build_dataset(cfg: M2Config) -> Dataset:
    """Load the bounded window once and turn it into rows."""
    from ..snapshot.verify import require_ready

    require_ready(cfg.snapshot)  # a snapshot that is not READY is not readable
    clock = SessionClock.from_schedule(cfg.session_schedule.core, cfg.cutoff_minute)
    intraday = load_intraday(cfg, clock)
    gold = load_labels(cfg, "gold")
    arm_labels = gold if cfg.label_source == "gold" else load_labels(cfg, "silver")
    silver = load_labels(cfg, "silver")
    ledger = load_ca(cfg)

    # The ledger was emitted from the Silver series, so its span is what it can
    # speak for; outside it a day is XD_UNKNOWN and fails closed (§3.5).
    ca_span: dict[str, tuple[date, date]] = {}
    for (symbol, day) in silver:
        low, high = ca_span.get(symbol, (day, day))
        ca_span[symbol] = (min(low, day), max(high, day))

    rows: dict[tuple[str, date], Row] = {}
    calendar: dict[str, tuple[date, ...]] = {}
    report: dict[str, Any] = {"symbols": {}, "imputed": {}, "zero_variance": [],
                              "peer_set": {key: list(value) for key, value in cfg.peer_sets.items()}}

    for symbol in cfg.label_symbols:
        days = tuple(sorted(day for (sym, day) in gold if sym == symbol and cfg.in_scope(day)))
        calendar[symbol] = days
        peers = cfg.peer_sets.get(symbol, ())
        frame = [
            DailyRow(
                day=day,
                label=arm_labels.get((symbol, day)),
                origin=(intraday[(symbol, day)].origin if (symbol, day) in intraday else None),
                high=(intraday[(symbol, day)].high if (symbol, day) in intraday else None),
                low=(intraday[(symbol, day)].low if (symbol, day) in intraday else None),
                dividend=ledger.get((symbol, day), 0.0),
                xd_known=_ca_known(symbol, day, ca_span),
            )
            for day in days
        ]
        peer_origin = {peer: [_peer_origin(intraday, peer, symbol, day) for day in days]
                       for peer in peers}
        rows.update(_symbol_rows(cfg, clock, symbol, days, frame, intraday, gold, peer_origin,
                                 report))

    _summarise(report, rows)
    return Dataset(rows=rows, calendar=calendar, clock=clock, build_report=report)


def _ca_known(symbol: str, day: date, span: dict[str, tuple[date, date]]) -> bool:
    window = span.get(symbol)
    return bool(window) and window[0] <= day <= window[1]


def _peer_origin(intraday: dict[tuple[str, date], IntradayDay], peer: str, symbol: str,
                 day: date) -> float | None:
    """Peer close at or before the *own* origin of that day (§3.7 rule 1)."""
    own = intraday.get((symbol, day))
    other = intraday.get((peer, day))
    if own is None or other is None or own.theta is None:
        return None
    minutes = [minute for minute in other.closes if minute <= own.theta]
    return other.closes[max(minutes)] if minutes else None


def _symbol_rows(cfg: M2Config, clock: SessionClock, symbol: str, days: tuple[date, ...],
                 frame: list[DailyRow], intraday: dict[tuple[str, date], IntradayDay],
                 gold: dict[tuple[str, date], float],
                 peer_origin: dict[str, list[float | None]],
                 report: dict[str, Any]) -> dict[tuple[str, date], Row]:
    lag = cfg.label_lag
    out: dict[tuple[str, date], Row] = {}
    counts = {"rows": 0, "scorable": 0, **{status: 0 for status in UNSCORABLE}}

    # Turnover of each day over its at-or-before-cutoff bars (FEATURES.md §F4.4).
    # It needs no label, so it is available on the day itself; what gates it is
    # the same rule as any daily window — a past day is a closed day.
    turnover_all: list[float | None] = [_turnover(intraday.get((symbol, day))) for day in days]

    # rho and g of past days: both need P_d, so both stop at the label cut.
    rho_all: list[float | None] = [None] * len(frame)
    gap_all: list[float | None] = [None] * len(frame)
    for index, row in enumerate(frame):
        if index and row.xd_known and row.label is not None \
                and frame[index - 1].label is not None:
            rho_all[index] = _log(row.label + row.dividend, frame[index - 1].label)
        gap_all[index] = _log(row.label, row.origin)

    for index, day in enumerate(days):
        record = intraday.get((symbol, day))
        label_cut = index - (lag - 1)          # rows whose label has arrived by day t
        history = frame[:label_cut] if label_cut > 0 else []
        origin_history = frame[:index]          # intraday-only, available the same day
        disposition = (cfg.accepted.unusable.get((symbol, day))
                       or cfg.accepted.no_prediction.get((symbol, day)))

        status = OK
        if disposition:
            status = M1_DISPOSITION
        elif record is None or record.theta is None:
            status = NO_VALID_ORIGIN
        elif (record.origin_age_seconds(cfg.cutoff_seconds) or 0) > cfg.staleness_threshold_seconds:
            status = ORIGIN_STALE
        elif index < cfg.warm_up_days:
            status = WARM_UP
        elif (symbol, day) not in gold:
            status = NO_GOLD_LABEL

        row = Row(
            symbol=symbol, day=day, status=status,
            origin=record.origin if record else None,
            origin_minute=record.theta if record else None,
            origin_age_seconds=(record.origin_age_seconds(cfg.cutoff_seconds) if record else None),
            label_gold=gold.get((symbol, day)),
            label_arm=frame[index].label,
            y=None, y_train=None, disposition=disposition,
        )
        if status == OK:
            values = _feature_values(cfg, clock, record, frame, index, label_cut, history,
                                     origin_history, rho_all, gap_all, peer_origin, intraday,
                                     symbol, day, days, turnover_all,
                                     intraday.get((symbol, days[index - 1])) if index else None)
            row.features, row.reasons = impute(values)
            row.feature_edge_minute = record.theta
            row.feature_edge_date = history[-1].day if history else None
            # The target is read here and only here, after every feature exists.
            row.y = (row.label_gold - record.origin) if row.label_gold is not None else None
            row.y_train = (row.label_arm - record.origin) if row.label_arm is not None else None
            if row.y is None:
                row.status = status = NO_GOLD_LABEL
            for name, reason in row.reasons.items():
                report["imputed"][name] = report["imputed"].get(name, 0) + 1
                report["imputed"][f"{name}::{reason}"] = \
                    report["imputed"].get(f"{name}::{reason}", 0) + 1
        counts["rows"] += 1
        counts[status] = counts.get(status, 0) + 1
        counts["scorable"] += int(row.scorable)
        out[(symbol, day)] = row

    counts["first_usable"] = next((row.day.isoformat() for row in out.values() if row.scorable),
                                  None)
    report["symbols"][symbol] = counts
    return out


def _feature_values(cfg: M2Config, clock: SessionClock, record: IntradayDay,
                    frame: list[DailyRow], index: int, label_cut: int,
                    history: list[DailyRow], origin_history: list[DailyRow],
                    rho_all: list[float | None], gap_all: list[float | None],
                    peer_origin: dict[str, list[float | None]],
                    intraday: dict[tuple[str, date], IntradayDay], symbol: str,
                    day: date, days: tuple[date, ...],
                    turnover_all: list[float | None],
                    previous_record: IntradayDay | None) -> dict[str, Value]:
    view = IntradayView(record, clock, cfg.min_coverage_ratio, cfg.coverage_thresholds)
    today = frame[index]
    # Every daily window is anchored at t-1. If the label of t-1 has not arrived
    # under label_lag, the window is not stretched further back: the whole
    # label-dependent side is LABEL_UNAVAILABLE (FEATURES.md §3.6).
    labels_current = index > 0 and label_cut == index
    previous = history[-1] if labels_current and history else None

    rho_history = list(rho_all[:label_cut]) if labels_current else []
    gaps = list(gap_all[:label_cut]) if labels_current else []
    rho_today = (_log(record.origin + today.dividend, previous.label)
                 if previous is not None and today.xd_known else None)

    def ca_clean(days: int) -> bool:
        window = frame[max(0, index - days + 1): index + 1]
        return all(row.xd_known for row in window)

    values = build_f0(view, previous, today.dividend, today.xd_known)
    values.update(build_f0c(view, is_xd=today.dividend > 0.0,
                            ca_window_open=not ca_clean(61)))
    values.update(build_f1(view, origin_history, rho_today, rho_history, gaps, ca_clean,
                           values["f0_rms_intraday"], labels_current))
    peers = cfg.peer_sets.get(symbol, ())
    if peers:
        peer_days = {peer: intraday[(peer, day)] for peer in peers if (peer, day) in intraday}
        values.update(build_f2(
            view, record.open_first,
            peer_days if len(peer_days) == len(peers) else {},
            {peer: series[:index + 1] for peer, series in peer_origin.items()},
            [row.origin for row in origin_history] + [record.origin],
        ))
    values.update(build_f3(view))
    values.update(build_f4(
        view, history,
        previous_record.closes if previous_record else {},
        previous_record.theta if previous_record else None,
        turnover_all[:label_cut] if labels_current else [],
        turnover_all[:index], turnover_all[index],
        rho_history, days, index, labels_current))
    # The snapped set gets its own view: the originals keep their sampling, and
    # the two compete as separate IDs rather than one quietly replacing the other.
    values.update(build_f4q(
        IntradayView(record, clock, cfg.min_coverage_ratio, cfg.coverage_thresholds, snap=1)))
    return {name: values[name] for name in ALL_FEATURES if name in values}


def _turnover(record: IntradayDay | None) -> float | None:
    """``T_d`` in THB over the bars at or before the cutoff; ``None`` with no bars."""
    if record is None or not record.volumes:
        return None
    return sum(record.closes[minute] * volume for minute, volume in record.volumes.items()
               if minute in record.closes)


def _summarise(report: dict[str, Any], rows: dict[tuple[str, date], Row]) -> None:
    """Zero-variance columns and heavy imputation, both reported and neither hidden.

    S25 keeps a zero-variance column instead of dropping it, and FEATURES.md §9
    requires any feature imputed on more than 20% of a split to be raised as a
    data-quality finding rather than passed over.
    """
    scorable = [row for row in rows.values() if row.scorable]
    if not scorable:
        return
    findings: list[dict[str, Any]] = []
    for name in ALL_FEATURES:
        column = [row.features[name] for row in scorable if name in row.features]
        if column and min(column) == max(column):
            report["zero_variance"].append({"feature": name, "value": column[0],
                                            "rows": len(column)})
    for symbol in sorted({row.symbol for row in scorable}):
        subset = [row for row in scorable if row.symbol == symbol]
        for name in ALL_FEATURES:
            present = [row for row in subset if name in row.features]
            if not present:
                continue
            imputed = [row for row in present if name in row.reasons]
            rate = len(imputed) / len(present)
            if rate > 0.20:
                reasons: dict[str, int] = {}
                for row in imputed:
                    reasons[row.reasons[name]] = reasons.get(row.reasons[name], 0) + 1
                findings.append({"symbol": symbol, "feature": name,
                                 "imputed_rate": round(rate, 4), "rows": len(present),
                                 "reasons": reasons})
    report["data_quality_findings"] = findings
