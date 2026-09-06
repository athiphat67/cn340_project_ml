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


@dataclass
class AuditState:
    cfg: AuditConfig
    plans: dict[str, ReadPlan]
    manifest: dict[str, Any]
    ledgers: dict[str, list[dict[str, Any]]] = field(default_factory=lambda: defaultdict(list))
    days: dict[tuple[str, date], DayFacts] = field(default_factory=dict)
    confirmed_days: set[tuple[str, date]] = field(default_factory=set)
    blocked_days: set[tuple[str, date]] = field(default_factory=set)
    label_days: dict[tuple[str, str], set[date]] = field(default_factory=lambda: defaultdict(set))
    origin_ages: list[dict[str, Any]] = field(default_factory=list)

    def facts(self, symbol: str, day: date) -> DayFacts:
        return self.days.setdefault((symbol, day), DayFacts())

    def issue(self, check_id: str, symbol: str, day: date | None, code: str, count: int,
              detail: str = "") -> None:
        self.ledgers["issues"].append(
            {"check_id": check_id, "symbol": symbol,
             "trade_date": day.isoformat() if day else None,
             "reason_code": code, "affected_rows": count, "detail": detail})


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
            facts.minutes.add(_seconds(row["bar_end"]) // 60)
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

def q03_timezone_session(state: AuditState) -> CheckResult:
    """Confirm the timezone and the session, or block the day.

    Two different failures are kept apart. A false ``timezone_verified`` or
    ``session_verified`` flag is a per-day problem. A null ``source_timezone``
    is a provenance problem for the whole source: the upstream README records
    that the raw CSV carries no timezone metadata, so the flag attests to a
    normalisation that was applied, not to a timezone that was checked against
    the source. Both block; neither is guessed away.
    """
    unverified = 0
    for (symbol, day), facts in state.days.items():
        if not (facts.timezone_verified and facts.session_verified):
            state.blocked_days.add((symbol, day))
            unverified += 1
            state.issue("Q03", symbol, day, "SESSION_FLAG_FALSE", facts.bars,
                        f"timezone_verified={facts.timezone_verified} "
                        f"session_verified={facts.session_verified}")
        elif not facts.source_timezones:
            state.blocked_days.add((symbol, day))
            unverified += 1
            state.issue("Q03", symbol, day, "SOURCE_TIMEZONE_ABSENT", facts.bars,
                        "the raw source declares no timezone, so the normalised value is an "
                        "upstream assumption rather than verified evidence")
        elif len(facts.source_timezones) > 1:
            state.blocked_days.add((symbol, day))
            unverified += 1
            state.issue("Q03", symbol, day, "SOURCE_TIMEZONE_CONFLICT", facts.bars,
                        f"source_timezones={sorted(facts.source_timezones)}")
        else:
            state.confirmed_days.add((symbol, day))
    total = len(state.days)
    return CheckResult(
        "Q03", {"symbol_days": total}, "PASS" if not unverified else "FAIL", "BLOCKER",
        total, unverified, (),
        None if not unverified else "timezone or session could not be confirmed from the data or "
                                    "its provenance; the schedule is never inferred from the "
                                    "last bar (S14)",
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

def q06_coverage(state: AuditState) -> CheckResult:
    blocked = 0
    for (symbol, day), facts in sorted(state.days.items()):
        if (symbol, day) in state.blocked_days:
            blocked += 1
        span = (max(facts.minutes) - min(facts.minutes) + 1) if facts.minutes else 0
        state.ledgers["coverage"].append({
            "symbol": symbol, "trade_date": day.isoformat(), "bars": facts.bars,
            "first_bar_end_minute": min(facts.minutes) if facts.minutes else None,
            "last_bar_end_minute": max(facts.minutes) if facts.minutes else None,
            "observed_span_minutes": span,
            "interior_missing_minutes": max(span - len(facts.minutes), 0),
            "gap_class": "UNKNOWN_GAP",
            "incomplete_bars": facts.incomplete,
            "bars_outside_trading_window": facts.outside_trading_window,
            "sessions": ",".join(sorted(facts.sessions)),
            "status": "BLOCKED" if (symbol, day) in state.blocked_days else "REPORTED",
        })
    status = "BLOCKED" if blocked == len(state.days) and state.days else "PASS"
    return CheckResult(
        "Q06", {"symbol_days": len(state.days)}, status, "REPORT", len(state.days), blocked,
        ("Q03",) if blocked else (),
        "no session schedule is approved yet, so every interior gap stays UNKNOWN_GAP (S12)",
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
    missing = 0
    for (symbol, day), facts in sorted(state.days.items()):
        seconds = latest.get((symbol, day))
        blocked = (symbol, day) in state.blocked_days
        if seconds is None:
            missing += 1
        state.origin_ages.append({"symbol": symbol, "trade_date": day.isoformat(),
                                  "origin_age_seconds": None if seconds is None
                                  else state.cfg.cutoff_seconds - seconds,
                                  "status": "NO_VALID_ORIGIN" if seconds is None
                                  else ("BLOCKED" if blocked else "REPORTED")})
    state.ledgers["origins"].extend(state.origin_ages)
    return CheckResult(
        "Q07", {"symbol_days": len(state.days)}, "PASS", "REPORT", len(state.days), missing,
        ("Q03",) if state.blocked_days else (),
        "origin_age is reported only; no staleness threshold is applied before the owner "
        "approves one (S11)",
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
