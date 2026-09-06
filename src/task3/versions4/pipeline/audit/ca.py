"""Q10 corporate-action ledger (protocol §3.5, S25 step 4).

Four steps, in order: settle the ex-date on the exchange calendar, cross-check
the cash amount against SETSMART, refuse to read silence as "no dividend"
outside the ledger's coverage, and look for a non-cash action in the
adjusted-to-unadjusted ratio. A step that cannot be settled yields
``XD_UNKNOWN`` or ``CA_UNKNOWN``; nothing is guessed.
"""

from __future__ import annotations

import math
from datetime import date, datetime
from typing import Any
from zoneinfo import ZoneInfo

from .checks import AuditState
from .reader import open_unit
from .report import CheckResult

#: Declared tolerances. Both are proposals for the owner, not approved values.
CASH_TOLERANCE_THB = 0.01
RATIO_TOLERANCE_LOG = 1e-4


def _series(state: AuditState) -> tuple[dict, dict, dict]:
    """Read the CA purpose: Yahoo dividends plus both SETSMART series."""
    plan = state.plans["CA"]
    dividends: dict[str, list[dict[str, Any]]] = {}
    raw: dict[tuple[str, date], dict[str, Any]] = {}
    adjusted: dict[tuple[str, date], dict[str, Any]] = {}
    for unit in plan.units:
        table = open_unit(plan, unit.unit_id)
        rows = table.to_pylist()
        if unit.role == "ca":
            dividends[unit.symbol] = rows
        elif unit.variant == "N":
            raw.update({(unit.symbol, row["trade_date"]): row for row in rows})
        else:
            adjusted.update({(unit.symbol, row["trade_date"]): row for row in rows})
    return dividends, raw, adjusted


def _previous_close(raw: dict, symbol: str, day: date) -> tuple[date | None, float | None]:
    days = sorted(key[1] for key in raw if key[0] == symbol and key[1] < day)
    if not days:
        return None, None
    return days[-1], raw[(symbol, days[-1])]["close"]


def _prior_semantics(dividends: list[dict], raw: dict, symbol: str, zone: ZoneInfo) -> str:
    """Decide whether SETSMART ``prior`` encodes the ex-dividend adjustment.

    §6 requires this assumption to be proven here. If ``prior`` simply repeats
    the previous close on every ex-date, the cash cross-check is not available
    from this field and the ledger says so instead of reporting a MISMATCH it
    cannot substantiate.
    """
    tested = adjusted_looking = 0
    for row in dividends:
        ex_date = datetime.fromtimestamp(row["ex_date_epoch"], zone).date()
        prior = raw.get((symbol, ex_date), {}).get("prior")
        _, previous_close = _previous_close(raw, symbol, ex_date)
        if prior is None or previous_close is None or row["amount"] <= CASH_TOLERANCE_THB:
            continue
        tested += 1
        adjusted_looking += abs(previous_close - prior) > CASH_TOLERANCE_THB
    if not tested:
        return "UNTESTED"
    return "ADJUSTED" if adjusted_looking else "PREVIOUS_CLOSE"


def q10_corporate_actions(state: AuditState) -> CheckResult:
    dividends, raw, adjusted = _series(state)
    unknown = 0
    events = 0
    semantics: dict[str, str] = {}

    for symbol in state.cfg.label_symbols:
        zone = ZoneInfo(state.cfg.timezone)
        covered = sorted(key[1] for key in raw if key[0] == symbol)
        coverage = (covered[0], covered[-1]) if covered else (None, None)
        semantics[symbol] = _prior_semantics(dividends.get(symbol, []), raw, symbol, zone)

        for row in dividends.get(symbol, []):
            events += 1
            epoch = row["ex_date_epoch"]
            ex_date = datetime.fromtimestamp(epoch, zone).date()

            # Step 1 - the ex-date has to land on a day the exchange traded.
            calendar = "ON_TRADING_DAY" if (symbol, ex_date) in state.days else "NOT_A_TRADING_DAY"
            confirmed_day = (symbol, ex_date) in state.confirmed_days

            # Step 2 - cross-check the cash amount, but only if `prior` can carry one.
            prior = raw.get((symbol, ex_date), {}).get("prior")
            previous_day, previous_close = _previous_close(raw, symbol, ex_date)
            delta = None if prior is None or previous_close is None else previous_close - prior
            if semantics[symbol] != "ADJUSTED":
                cross_check = "NOT_USABLE_PRIOR_IS_PREVIOUS_CLOSE"
            elif delta is None:
                cross_check = "NOT_AVAILABLE"
            else:
                cross_check = ("MATCH" if abs(delta - row["amount"]) <= CASH_TOLERANCE_THB
                               else "MISMATCH")

            # Step 3 - a covered, calendar-settled event whose cross-check did not contradict it.
            in_coverage = bool(covered) and coverage[0] <= ex_date <= coverage[1]
            reasons = []
            if calendar != "ON_TRADING_DAY":
                reasons.append("NOT_A_TRADING_DAY")
            if not confirmed_day:
                reasons.append("SESSION_UNCONFIRMED")
            if not in_coverage:
                reasons.append("OUTSIDE_LEDGER_COVERAGE")
            if cross_check == "MISMATCH":
                reasons.append("CROSS_CHECK_MISMATCH")
            verdict = "CONFIRMED" if not reasons else "XD_UNKNOWN"
            unknown += verdict == "XD_UNKNOWN"
            state.ledgers["ca_ledger"].append({
                "symbol": symbol, "ex_date_epoch": epoch, "ex_date": ex_date.isoformat(),
                "amount": row["amount"], "calendar_status": calendar,
                "session_confirmed": confirmed_day, "cross_check": cross_check,
                "prior_semantics": semantics[symbol], "delta_from_prior": delta,
                "previous_trading_day": previous_day.isoformat() if previous_day else None,
                "in_ledger_coverage": in_coverage, "verdict": verdict,
                "verdict_reason": ",".join(reasons) or None,
                "tolerance_thb": CASH_TOLERANCE_THB,
            })

        # Step 4 - SET's adjusted series tracks splits and par changes, not cash dividends,
        # so the ratio is expected to hold flat; any move is a non-cash suspect.
        previous_ratio = None
        for day in covered:
            close_raw = raw[(symbol, day)]["close"]
            close_adj = adjusted.get((symbol, day), {}).get("close")
            if not close_raw or not close_adj:
                previous_ratio = None
                continue
            ratio = close_adj / close_raw
            if previous_ratio:
                observed = math.log(ratio / previous_ratio)
                if abs(observed) > RATIO_TOLERANCE_LOG:
                    state.ledgers["ca_ratio_anomalies"].append({
                        "symbol": symbol, "trade_date": day.isoformat(),
                        "observed_log_change": observed, "adjusted_close": close_adj,
                        "unadjusted_close": close_raw, "flag": "noncash_suspect",
                        "verdict": "CA_UNKNOWN", "tolerance_log": RATIO_TOLERANCE_LOG,
                    })
            previous_ratio = ratio

    suspects = len(state.ledgers["ca_ratio_anomalies"])
    blocked = ("Q03",) if state.blocked_days else ()
    return CheckResult(
        "Q10", {"symbols": list(state.cfg.label_symbols), "events": events,
                "prior_semantics": semantics},
        "PASS" if not unknown and not suspects else "FAIL",
        "BLOCKER" if unknown or suspects else "REPORT", events, unknown + suspects, blocked,
        "an event that is not calendar-settled or coverage-backed stays XD_UNKNOWN, and every "
        "reason is recorded; a move in the adjusted-to-unadjusted ratio stays CA_UNKNOWN. "
        "Absence of an event is never evidence of no dividend.",
        ("ca_ledger", "ca_ratio_anomalies"))
