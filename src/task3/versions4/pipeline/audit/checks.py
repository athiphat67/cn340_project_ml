"""Q02-Q09 over the bounded S1 snapshot (protocol §3.5, IMPLEMENTATION.md §6).

Nothing here applies a threshold: Q06 and Q07 describe what the training window
contains so the owner can approve `min_coverage` and the staleness rule
afterwards (S11). A date Q03 could not confirm is `BLOCKED`, never `PASS`
(S18 item 7). No target, residual or model score is computed anywhere.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Any

from ..snapshot.build import CA_SCHEMA, SETSMART_SCHEMA, SILVER_SCHEMA
from .config import AuditConfig
from .reader import Blocker, ReadPlan, open_unit
from .report import CheckResult

#: Lineage fields every copied row must still carry (protocol §3.5 Q02).
LINEAGE_FIELDS = {"intraday": ("source", "raw_file", "raw_sha256"),
                  "gold_labels": ("source", "raw_file", "raw_sha256"),
                  "silver_labels": ("source", "raw_file", "raw_sha256"),
                  "ca": ("source", "raw_file", "raw_sha256"),
                  "setsmart_eod": ("source", "raw_file", "raw_sha256")}


@dataclass
class DayFacts:
    """What one (symbol, trade_date) looks like across its intraday units."""
    bars: int = 0
    timezone_verified: bool = True
    session_verified: bool = True
    source_timezones: set[str] = field(default_factory=set)
    sessions: set[str] = field(default_factory=set)
    sources: set[str] = field(default_factory=set)
    minutes: set[int] = field(default_factory=set)
    incomplete: int = 0
    outside_trading_window: int = 0
    out_of_session_bars: int = 0
    last_bar_minute: int = -1
    last_bar_close: Decimal | None = None
    close_match: bool | None = None


@dataclass
class AuditState:
    cfg: AuditConfig
    plans: dict[str, ReadPlan]
    manifest: dict[str, Any]
    ledgers: dict[str, list[dict[str, Any]]] = field(default_factory=lambda: defaultdict(list))
    days: dict[tuple[str, date], DayFacts] = field(default_factory=dict)
    confirmed_days: set[tuple[str, date]] = field(default_factory=set)
    blocked_days: set[tuple[str, date]] = field(default_factory=set)
    #: Days a check failed on but the owner has already dispositioned (S27).
    dispositioned_days: set[tuple[str, date]] = field(default_factory=set)
    calendar_days: set[date] = field(default_factory=set)
    daily_closes: dict[tuple[str, date], float] = field(default_factory=dict)
    source_clock: dict[str, dict[str, Any]] = field(default_factory=dict)
    label_days: dict[tuple[str, str], set[date]] = field(default_factory=lambda: defaultdict(set))
    origin_ages: list[dict[str, Any]] = field(default_factory=list)

    def facts(self, symbol: str, day: date) -> DayFacts:
        return self.days.setdefault((symbol, day), DayFacts())

    def issue(self, check_id: str, symbol: str, day: date | None, code: str, count: int,
              detail: str = "", disposition: str | None = None) -> None:
        """Record a finding. A ``disposition`` marks one the owner has already decided."""
        self.ledgers["issues"].append(
            {"check_id": check_id, "symbol": symbol,
             "trade_date": day.isoformat() if day else None,
             "reason_code": code, "affected_rows": count, "detail": detail,
             "disposition": disposition})


def _seconds(value: Any) -> int:
    return value.hour * 3600 + value.minute * 60 + value.second


def _expected_fields(state: AuditState, role: str) -> tuple[str, ...]:
    if role == "silver_labels":
        return tuple(SILVER_SCHEMA.names)
    if role == "ca":
        return tuple(CA_SCHEMA.names)
    if role == "setsmart_eod":
        return tuple(SETSMART_SCHEMA.names)
    for entry in state.manifest["inputs"]:
        if entry["role"] == role and entry.get("schema"):
            return tuple(field["name"] for field in entry["schema"])
    return ()


# --------------------------------------------------------------------------- Q02

def q02_schema_lineage(state: AuditState) -> CheckResult:
    checked = affected = 0
    for purpose in ("STRUCTURE", "LABEL", "CA"):
        plan = state.plans[purpose]
        for unit in plan.units:
            table = open_unit(plan, unit.unit_id)
            checked += 1
            expected = _expected_fields(state, unit.role)
            if expected and tuple(table.schema.names) != expected:
                affected += 1
                state.issue("Q02", unit.symbol, unit.trade_date, "SCHEMA_MISMATCH", table.num_rows,
                            unit.unit_id)
                continue
            for name in LINEAGE_FIELDS.get(unit.role, ()):
                if name not in table.schema.names:
                    affected += 1
                    state.issue("Q02", unit.symbol, unit.trade_date, "LINEAGE_FIELD_ABSENT", 0, name)
                elif table.column(name).null_count:
                    affected += 1
                    state.issue("Q02", unit.symbol, unit.trade_date, "LINEAGE_FIELD_NULL",
                                table.column(name).null_count, name)
    return CheckResult("Q02", {"units": checked}, "PASS" if not affected else "FAIL",
                       "BLOCKER", checked, affected, (),
                       None if not affected else "schema or lineage did not hold for every unit",
                       ("issues",))


# --------------------------------------------------------------- structure pass

def scan_structure(state: AuditState) -> None:
    """One decode of the intraday units; Q03-Q06 read the facts it collects."""
    plan = state.plans["STRUCTURE"]
    for unit in plan.units:
        table = open_unit(plan, unit.unit_id)
        facts = state.facts(unit.symbol, unit.trade_date)
        rows = table.to_pylist()
        facts.bars += len(rows)
        facts.sources.add(unit.source or "")
        previous = None
        seen: dict[Any, dict[str, Any]] = {}
        exact = conflicting = invariant = 0
        unordered = 0
        for row in rows:
            facts.timezone_verified &= bool(row.get("timezone_verified"))
            facts.session_verified &= bool(row.get("session_verified"))
            if row.get("source_timezone"):
                facts.source_timezones.add(row["source_timezone"])
            if row.get("session"):
                facts.sessions.add(row["session"])
            minute = _seconds(row["bar_end"]) // 60
            facts.minutes.add(minute)
            if minute not in state.cfg.session_schedule.acceptable_minutes:
                facts.out_of_session_bars += 1
            if minute > facts.last_bar_minute:
                facts.last_bar_minute, facts.last_bar_close = minute, row["close"]
            facts.incomplete += 0 if row.get("is_complete", True) else 1
            facts.outside_trading_window += 0 if row.get("is_set_trading_window", True) else 1

            key = row["timestamp"]
            if previous is not None and key < previous:
                unordered += 1
            previous = key
            if key in seen:
                exact, conflicting = ((exact + 1, conflicting) if seen[key] == row
                                      else (exact, conflicting + 1))
            else:
                seen[key] = row

            high, low = row["high"], row["low"]
            opens, close = row["open"], row["close"]
            zero = Decimal(0)
            if (high < low or high < opens or high < close or low > opens or low > close
                    or min(opens, high, low, close) <= zero
                    or (row.get("volume") is not None and row["volume"] < zero)
                    or (row.get("tick_volume") is not None and row["tick_volume"] < zero)):
                invariant += 1

        if exact:
            state.issue("Q04", unit.symbol, unit.trade_date, "EXACT_DUPLICATE", exact, unit.unit_id)
        if conflicting:
            state.issue("Q04", unit.symbol, unit.trade_date, "CONFLICTING_DUPLICATE", conflicting,
                        unit.unit_id)
        if unordered:
            state.issue("Q04", unit.symbol, unit.trade_date, "OUT_OF_ORDER", unordered, unit.unit_id)
        if invariant:
            state.issue("Q05", unit.symbol, unit.trade_date, "OHLC_OR_VOLUME_INVARIANT", invariant,
                        unit.unit_id)


# --------------------------------------------------------------------------- Q03

def scan_calendar_evidence(state: AuditState) -> None:
    """Read the independent SETSMART calendar and daily closes (S26 items 2 and 3).

    Both come from the ``CA`` purpose rather than from the label purpose, so the
    exception to the no-label-join rule stays as narrow as it can be.
    """
    plan = state.plans["CA"]
    for unit in plan.units:
        if unit.role != "setsmart_eod" or unit.variant != "N":
            continue
        for row in open_unit(plan, unit.unit_id).to_pylist():
            state.calendar_days.add(row["trade_date"])
            if row["close"] is not None:
                state.daily_closes[(unit.symbol, row["trade_date"])] = row["close"]


def corroborate_clock(state: AuditState) -> None:
    """Compare the last bar of each day with the independent daily close.

    The last bar carries the closing auction; the 15:59 bar must never be used,
    because the gap from 15:59 to the close is what v4 predicts (D01).
    """
    tolerance = (state.cfg.accepted.declared.get("close_corroboration_tolerance_thb", 0.01)
                 if state.cfg.accepted else 0.01)
    per_source: dict[str, dict[str, Any]] = {}
    for (symbol, day), facts in state.days.items():
        expected = state.daily_closes.get((symbol, day))
        source = sorted(facts.sources)[0] if facts.sources else "unknown"
        record = per_source.setdefault(source, {"tested": 0, "matched": 0, "symbols": set()})
        if expected is None or facts.last_bar_close is None:
            continue
        record["tested"] += 1
        record["symbols"].add(symbol)
        if abs(float(facts.last_bar_close) - expected) <= tolerance:
            record["matched"] += 1
            facts.close_match = True
        else:
            facts.close_match = False
    minimum = (state.cfg.accepted.declared.get("close_corroboration_min_rate", 0.99)
               if state.cfg.accepted else 0.99)
    for source, record in per_source.items():
        rate = record["matched"] / record["tested"] if record["tested"] else None
        state.source_clock[source] = {
            "tested_days": record["tested"], "matched_days": record["matched"],
            "match_rate": rate, "tested_symbols": sorted(record["symbols"]),
            "corroborated": rate is not None and rate >= minimum,
            "min_rate": minimum, "tolerance_thb": tolerance,
        }


def q03_timezone_session(state: AuditState) -> CheckResult:
    """Confirm the timezone and the session, or block the day (S14, S26).

    The raw CSV carries no timezone metadata, so ``timezone_verified`` attests
    to a normalisation rather than to a check against the source. S26 supplies
    the two pieces of outside evidence that can settle it: an independent
    trading calendar, and the closing price of the day. A symbol without a
    daily series of its own inherits the verdict of the feed that supplies it,
    which is an inference the report has to disclose.
    """
    counts: dict[str, int] = defaultdict(int)
    schedule = state.cfg.session_schedule
    for (symbol, day), facts in sorted(state.days.items()):
        reasons: list[str] = []
        if not (facts.timezone_verified and facts.session_verified):
            reasons.append("SESSION_FLAG_FALSE")
        if facts.out_of_session_bars:
            reasons.append("OUT_OF_SESSION_BARS")
        if state.calendar_days and day not in state.calendar_days:
            reasons.append("NOT_IN_INDEPENDENT_CALENDAR")
        source = sorted(facts.sources)[0] if facts.sources else "unknown"
        clock = state.source_clock.get(source, {})
        if facts.close_match is False:
            reasons.append("CLOSE_MISMATCH")
        elif facts.close_match is None and not clock.get("corroborated"):
            reasons.append("CLOCK_NOT_CORROBORATED")
        disposition = (state.cfg.accepted.no_prediction.get((symbol, day))
                       if state.cfg.accepted else None)
        if reasons and disposition:
            # The check still fires; the owner has already decided what happens (S27).
            state.dispositioned_days.add((symbol, day))
            state.issue("Q03", symbol, day, reasons[0], facts.bars, ",".join(reasons),
                        disposition="NO_PREDICTION")
        elif reasons:
            state.blocked_days.add((symbol, day))
            for reason in reasons:
                counts[reason] += 1
            state.issue("Q03", symbol, day, reasons[0], facts.bars, ",".join(reasons))
        else:
            state.confirmed_days.add((symbol, day))
    total = len(state.days)
    blocked = len(state.blocked_days)
    return CheckResult(
        "Q03", {"symbol_days": total, "session_schedule_minutes": len(schedule.expected_minutes),
                "source_clock": state.source_clock, "reason_counts": dict(counts),
                "dispositioned_days": len(state.dispositioned_days)},
        "PASS" if not blocked else "FAIL", "BLOCKER", total, blocked, (),
        None if not blocked else "timezone or session could not be confirmed for every day; the "
                                 "schedule itself is an approved input, never inferred from the "
                                 "last bar (S14, S26)",
        ("issues",))


# --------------------------------------------------------------------------- Q04/Q05

def _issue_result(state: AuditState, check_id: str, severity: str, reason: str) -> CheckResult:
    rows = [row for row in state.ledgers["issues"] if row["check_id"] == check_id]
    affected = sum(row["affected_rows"] for row in rows)
    return CheckResult(check_id, {"symbol_days": len(state.days)},
                       "PASS" if not rows else "FAIL", severity, len(state.days), affected, (),
                       None if not rows else reason, ("issues",))


def q04_keys_order_duplicates(state: AuditState) -> CheckResult:
    return _issue_result(state, "Q04", "QUARANTINE",
                         "duplicate or out-of-order rows need a disposition (S13)")


def q05_invariants(state: AuditState) -> CheckResult:
    return _issue_result(state, "Q05", "QUARANTINE",
                         "rows break an OHLC or volume invariant and are quarantined")


# --------------------------------------------------------------------------- Q06

def _missing_runs(missing: set[int]) -> list[int]:
    """Lengths of the contiguous runs of missing minutes."""
    runs: list[int] = []
    for minute in sorted(missing):
        if runs and minute - 1 in missing:
            runs[-1] += 1
        else:
            runs.append(1)
    return runs


def q06_coverage(state: AuditState) -> CheckResult:
    """Coverage against the approved session (S26 item 1).

    The midday break is no longer inside the measured span, so a gap here means
    a minute the exchange was open and no bar arrived. Nothing separates a quiet
    minute from a feed failure, so short runs stay ``UNKNOWN_GAP`` (S12) and only
    a long run is called out as a suspected outage.
    """
    expected = state.cfg.session_schedule.expected_minutes
    accepted = state.cfg.accepted
    outage_run = (accepted.declared.get("outage_run_minutes", 30) if accepted else 30)
    floor = accepted.min_coverage_bars if accepted else None
    blocked = below_floor = excluded = 0
    for (symbol, day), facts in sorted(state.days.items()):
        core_seen = facts.minutes & expected
        missing = expected - facts.minutes
        runs = _missing_runs(missing)
        longest = max(runs, default=0)
        unusable = accepted.unusable.get((symbol, day)) if accepted else None
        no_prediction = accepted.no_prediction.get((symbol, day)) if accepted else None
        if (symbol, day) in state.blocked_days:
            blocked += 1
        if unusable:
            status, excluded = "EXCLUDED", excluded + 1
        elif no_prediction:
            status = "NO_PREDICTION"
        elif (symbol, day) in state.blocked_days:
            status = "BLOCKED"
        else:
            status = "REPORTED"
        under = floor is not None and facts.bars < floor
        below_floor += bool(under and not unusable)
        state.ledgers["coverage"].append({
            "symbol": symbol, "trade_date": day.isoformat(), "bars": facts.bars,
            "no_prediction": bool(no_prediction),
            "core_bars": len(core_seen), "expected_core_minutes": len(expected),
            "missing_core_minutes": len(missing), "longest_missing_run": longest,
            "gap_class": "OUTAGE_SUSPECTED" if longest >= outage_run else "UNKNOWN_GAP",
            "first_bar_end_minute": min(facts.minutes) if facts.minutes else None,
            "last_bar_end_minute": max(facts.minutes) if facts.minutes else None,
            "out_of_session_bars": facts.out_of_session_bars,
            "incomplete_bars": facts.incomplete,
            "bars_outside_trading_window": facts.outside_trading_window,
            "below_min_coverage": bool(under),
            "sessions": ",".join(sorted(facts.sessions)),
            "status": status,
            "disposition": unusable or None,
        })
    status = "BLOCKED" if blocked == len(state.days) and state.days else "PASS"
    return CheckResult(
        "Q06", {"symbol_days": len(state.days), "excluded": excluded,
                "below_min_coverage": below_floor, "min_coverage_bars": floor},
        status, "REPORT", len(state.days), blocked, ("Q03",) if blocked else (),
        "gaps are measured against the approved session; a run shorter than the declared outage "
        "length stays UNKNOWN_GAP because no evidence separates a quiet minute from a feed "
        "failure (S12)",
        ("coverage",))


# --------------------------------------------------------------------------- Q07

def q07_origin(state: AuditState) -> CheckResult:
    plan = state.plans["ORIGIN"]
    latest: dict[tuple[str, date], int] = {}
    for unit in plan.units:
        table = open_unit(plan, unit.unit_id)
        for value in table.column("bar_end").to_pylist():
            key = (unit.symbol, unit.trade_date)
            latest[key] = max(latest.get(key, -1), _seconds(value))
    accepted = state.cfg.accepted
    threshold = accepted.staleness_threshold_seconds if accepted else None
    missing = stale = 0
    for (symbol, day), facts in sorted(state.days.items()):
        seconds = latest.get((symbol, day))
        blocked = (symbol, day) in state.blocked_days
        unusable = accepted.unusable.get((symbol, day)) if accepted else None
        no_prediction = accepted.no_prediction.get((symbol, day)) if accepted else None
        age = None if seconds is None else state.cfg.cutoff_seconds - seconds
        over = threshold is not None and age is not None and age > threshold
        if seconds is None and not (unusable or no_prediction):
            missing += 1
        stale += bool(over and not (unusable or no_prediction))
        state.origin_ages.append({
            "symbol": symbol, "trade_date": day.isoformat(), "origin_age_seconds": age,
            "over_staleness_threshold": bool(over), "staleness_threshold_seconds": threshold,
            "status": ("EXCLUDED" if unusable else
                       "NO_PREDICTION" if no_prediction else
                       "NO_VALID_ORIGIN" if seconds is None else
                       "BLOCKED" if blocked else "REPORTED"),
            "disposition": unusable or no_prediction or None,
        })
    state.ledgers["origins"].extend(state.origin_ages)
    return CheckResult(
        "Q07", {"symbol_days": len(state.days), "staleness_threshold_seconds": threshold,
                "over_threshold": stale},
        "PASS", "REPORT", len(state.days), missing,
        ("Q03",) if state.blocked_days else (),
        "origin_age is reported; the threshold applied here is the value the owner approved in "
        "S26 and read back from the registry, never a value guessed in config (S11)",
        ("origins",))


# --------------------------------------------------------------------------- Q08/Q09

def scan_labels(state: AuditState) -> None:
    plan = state.plans["LABEL"]
    for unit in plan.units:
        table = open_unit(plan, unit.unit_id)
        source = "gold" if unit.role == "gold_labels" else "silver"
        rows = table.to_pylist()
        if not rows:
            continue
        state.label_days[(unit.symbol, source)].add(unit.trade_date)
        expected = state.cfg.label_sources[source]
        wrong = [row for row in rows if row.get("source") != expected]
        if wrong:
            state.issue("Q08", unit.symbol, unit.trade_date, "UNEXPECTED_LABEL_SOURCE", len(wrong),
                        f"expected {expected}")
        incomplete = [row for row in rows if row.get("is_complete") is False]
        if incomplete:
            state.issue("Q08", unit.symbol, unit.trade_date, "LABEL_NOT_COMPLETE", len(incomplete), "")


def q08_label_provenance(state: AuditState) -> CheckResult:
    for symbol in state.cfg.label_symbols:
        for source in ("gold", "silver"):
            days = state.label_days[(symbol, source)]
            state.ledgers["label_availability"].append({
                "symbol": symbol, "source": source,
                "source_name": state.cfg.label_sources[source],
                "days_with_label": len(days),
                "first_day": min(days).isoformat() if days else None,
                "last_day": max(days).isoformat() if days else None,
                "arrival_evidence": "NONE",
                "label_lag_status": "PENDING",
            })
    affected = sum(row["affected_rows"] for row in state.ledgers["issues"]
                   if row["check_id"] == "Q08")
    return CheckResult(
        "Q08", {"symbols": list(state.cfg.label_symbols)}, "PASS" if not affected else "FAIL",
        "BLOCKER" if affected else "REPORT", len(state.plans["LABEL"].units), affected, (),
        "neither source carries arrival evidence, so label_lag stays PENDING and S10 applies",
        ("label_availability", "issues"))


def q09_common_dates(state: AuditState) -> CheckResult:
    for symbol in state.cfg.label_symbols:
        gold, silver = state.label_days[(symbol, "gold")], state.label_days[(symbol, "silver")]
        common = gold & silver
        state.ledgers["common_dates"].append({
            "symbol": symbol, "gold_days": len(gold), "silver_days": len(silver),
            "common_days": len(common),
            "gold_only": len(gold - silver), "silver_only": len(silver - gold),
            "a1_a3_ready": len(common) > 0,
        })
    return CheckResult("Q09", {"symbols": list(state.cfg.label_symbols)}, "PASS", "REPORT",
                       len(state.cfg.label_symbols), None, (),
                       "A1 and A3 must train on the same dates; the common set is reported here (S15)",
                       ("common_dates",))
