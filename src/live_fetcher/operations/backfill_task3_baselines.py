"""Preview or append retrospective session anchors for selected Task 3 results.

The backfill reads selected predictions and market history only. It never reads
actual outcomes. Morning anchors use the prior SET session close; afternoon
anchors use the Pi M1 bar ending at 12:30 ICT. Later receipt times are retained
and labeled retrospective rather than treated as live availability evidence.
"""
from __future__ import annotations

import argparse
from datetime import UTC, date, datetime, time, timedelta
import hashlib
import json
import math
import re
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5
from zoneinfo import ZoneInfo

from ..market_data.set_daily_history import fetch_public_history
from ..operations import local_data, workbench
from ..prediction.batch_e_adapters import _set_tick_price
from ..prediction.trading_calendar import load_calendar
from . import workbench_evaluation


THAI = ZoneInfo("Asia/Bangkok")
BASELINE_ID = "no_change_tick_v1"
BASELINE_VERSION = "1"
DERIVATION_VERSION = "session_time_reconstruction_v1"
_ROOT = Path(__file__).resolve().parents[3]
_XD_EVIDENCE_PATH = _ROOT / "docs" / "XD_LEDGER_VERIFICATION.md"


def _sql(value: object) -> str:
    return str(value).replace("'", "''")


def _json(value: object) -> str:
    return json.dumps(value, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


def _instant(value: object) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return result if result.tzinfo and result.utcoffset() is not None else None


def _previous_session(day: date) -> date:
    calendar = load_calendar()
    previous = day - timedelta(days=1)
    for _ in range(370):
        if calendar.is_trading_day(previous):
            return previous
        previous -= timedelta(days=1)
    raise ValueError(f"no previous SET session found for {day.isoformat()}")


def _xd_adjustment(symbol: str, target_day: date) -> dict | None:
    """Read explicit local SET XD evidence; an absent ledger is not treated as zero."""
    if not _XD_EVIDENCE_PATH.is_file():
        return None
    text = _XD_EVIDENCE_PATH.read_text(encoding="utf-8")
    candidates = []
    for match in re.finditer(r"<!-- XD_EVIDENCE_JSON\s*(\{.*?\})\s*XD_EVIDENCE_JSON -->", text, re.S):
        try:
            record = json.loads(match.group(1))
            effective_start = date.fromisoformat(record["effective_date_start"])
            effective_end = date.fromisoformat(record["effective_date_end"])
            checked_at = _instant(record.get("checked_at"))
        except (KeyError, TypeError, ValueError, json.JSONDecodeError):
            continue
        if (record.get("provider") != "SETTRADE_X_CALENDAR" or symbol not in record.get("symbols", [])
                or not checked_at or not effective_start <= target_day <= effective_end):
            continue
        candidates.append((checked_at, record))
    if not candidates:
        return None
    checked_at, record = max(candidates, key=lambda item: item[0])
    if record.get("status") == "NO_EVENTS":
        amount = 0.0
    elif record.get("status") == "EVENTS" and isinstance(record.get("events"), list):
        relevant = [event for event in record["events"]
            if event.get("symbol") == symbol and event.get("xd_date") == target_day.isoformat()]
        amount = 0.0
        for event in relevant:
            try:
                dividend = float(event["dividend_thb"])
                announcement = _instant(event["announcement_available_at"])
            except (KeyError, TypeError, ValueError):
                return None
            if (not math.isfinite(dividend) or dividend <= 0 or not announcement
                    or len(event.get("evidence_sha256") or "") != 64):
                return None
            amount += dividend
    else:
        return None
    return {"amount": amount, "source": "docs/XD_LEDGER_VERIFICATION.md",
        "source_hash": hashlib.sha256(text.encode("utf-8")).hexdigest(),
        "checked_at": checked_at.isoformat(), "provider": record["provider"],
        "effective_date_start": record["effective_date_start"],
        "effective_date_end": record["effective_date_end"],
        "status": record["status"]}


def _selected_attempts(start: date, end: date) -> list[dict]:
    query = f"""
      with selected as (
        select distinct on (trade_date,round,task,symbol)
          trade_date,round,task,symbol,attempt_id,revision_no,selected_at,candidate_at,
          candidate_time_source,recorded_at
        from public.workbench_candidate_selection_events
        where trade_date between '{start.isoformat()}' and '{end.isoformat()}' and task='task3'
        order by trade_date,round,task,symbol,revision_no desc,selected_at desc
      )
      select json_build_object('attempt_id',a.attempt_id,'run_id',a.run_id,'slot',a.slot,
        'result',a.result,'run_mode',r.mode,'run_created_at',r.created_at,
        'revision_no',s.revision_no,'selected_at',s.selected_at,'candidate_at',s.candidate_at,
        'candidate_time_source',s.candidate_time_source,'recorded_at',coalesce(s.recorded_at,s.selected_at))
      from selected s join public.workbench_attempts a on a.attempt_id=s.attempt_id
      join public.workbench_runs r on r.run_id=a.run_id
      order by s.trade_date,s.round,s.symbol
    """
    return [json.loads(line) for line in workbench._psql(query).splitlines() if line]


def _existing_evidence(start: date, end: date) -> dict[str, dict]:
    query = f"""
      select json_build_object('baseline_evidence_id',baseline_evidence_id,'attempt_id',attempt_id,
        'trade_date',trade_date,'round',round,'symbol',symbol,'baseline_id',baseline_id,
        'baseline_version',baseline_version,'revision_no',revision_no,'baseline_value',baseline_value,
        'evidence_status',evidence_status,'derivation_version',derivation_version,
        'anchor_source',anchor_source,'source_record_id',source_record_id,'source_hash',source_hash,
        'anchor_trade_date',anchor_trade_date,'anchor_event_at',anchor_event_at,
        'anchor_event_time_rule',anchor_event_time_rule,'source_received_at',source_received_at,
        'reason',reason,'details',details,'created_at',created_at)
      from public.workbench_baseline_evidence
      where trade_date between '{start.isoformat()}' and '{end.isoformat()}'
      order by attempt_id,baseline_id,derivation_version,revision_no desc,created_at desc
    """
    latest = {}
    for line in workbench._psql(query).splitlines():
        if line:
            row = json.loads(line)
            latest.setdefault((row["attempt_id"], row["baseline_id"], row["derivation_version"]), row)
    return latest


def _daily_anchor(daily_rows: list[dict], symbol: str, target_day: date) -> dict | None:
    anchor_day = _previous_session(target_day)
    matches = [row for row in daily_rows if row.get("symbol") == symbol
               and row.get("source") == "set_web_daily"
               and row.get("trade_date") == anchor_day.isoformat()
               and row.get("price_basis") == "as_published"]
    if len(matches) != 1:
        return None
    xd = _xd_adjustment(symbol, target_day)
    if xd is None:
        return {"unavailable_reason": "corporate_action_value_missing"}
    row = matches[0]
    raw = float(row["close"])
    if not math.isfinite(raw) or raw <= 0:
        return None
    adjusted = raw - xd["amount"]
    if not math.isfinite(adjusted) or adjusted <= 0:
        return None
    event_at = datetime.combine(anchor_day, time(16, 30), tzinfo=THAI)
    return {"value": _set_tick_price(adjusted), "raw_close": raw, "xd_adjustment": xd["amount"],
        "source": "set_web_daily",
        "source_record_id": f"set_web_daily:{symbol}:{anchor_day.isoformat()}",
        "source_hash": row.get("raw_sha256"), "anchor_trade_date": anchor_day.isoformat(),
        "anchor_event_at": event_at.isoformat(),
        "anchor_event_time_rule": "previous SET session official close (16:30 ICT)",
        "source_received_at": row.get("retrieved_at"),
        "details": {"price_basis": row.get("price_basis"), "raw_close": raw,
            "tick_rule": "SET tick table; ROUND_HALF_UP",
            "xd_adjustment_thb": xd["amount"], "xd_evidence_source": xd["source"],
            "xd_evidence_sha256": xd["source_hash"], "xd_checked_at": xd["checked_at"],
            "xd_evidence_effective_range": [xd["effective_date_start"], xd["effective_date_end"]],
            "retrospective_receipt_allowed": True,
            "anchor_is_previous_session_price_not_target_actual": True}}


def _m1_anchor(bars: list[dict], symbol: str, target_day: date) -> dict | None:
    expected_end = datetime.combine(target_day, time(12, 30), tzinfo=THAI)
    matches = []
    for row in bars:
        if (row.get("source") != "pi_securities_mt5" or row.get("symbol") != symbol
                or row.get("interval") != "1m" or row.get("trade_date") != target_day.isoformat()
                or row.get("is_complete") is not True or row.get("is_imputed") is True):
            continue
        event_end = _instant(row.get("bar_end"))
        if event_end and event_end.astimezone(THAI) == expected_end:
            close = float(row["close"])
            if math.isfinite(close) and close > 0:
                matches.append((row, close, event_end))
    if not matches:
        return None
    closes = {close for _, close, _ in matches}
    if len(closes) != 1:
        return None
    row, raw, event_end = max(matches, key=lambda item: (
        _instant(item[0].get("received_at")) or datetime.min.replace(tzinfo=THAI),
        _instant(item[0].get("recorded_at")) or datetime.min.replace(tzinfo=THAI),
        item[0].get("dataset_id") or ""))
    return {"value": _set_tick_price(raw), "raw_close": raw, "source": "pi_securities_mt5",
        "source_record_id": f"{row.get('dataset_id')}:{symbol}:1m:{row.get('timestamp')}",
        "source_hash": row.get("raw_sha256"), "anchor_trade_date": target_day.isoformat(),
        "anchor_event_at": event_end.isoformat(),
        "anchor_event_time_rule": "target session morning close: observed M1 bar ending at 12:30 ICT",
        "source_received_at": row.get("received_at"),
        "details": {"raw_close": raw, "tick_rule": "SET tick table; ROUND_HALF_UP",
            "revision_count": len(matches), "consensus_close": raw,
            "retrospective_receipt_allowed": True,
            "anchor_is_morning_session_price_not_target_actual": True}}


def _make_evidence(attempt: dict, anchor: dict | None) -> dict:
    slot = attempt.get("slot") or {}
    result = attempt.get("result") or {}
    task_day = date.fromisoformat(slot["trade_date"])
    round_name = slot["round"]
    metadata = result.get("model_metadata") or (result.get("output") or {}).get("model_metadata") or {}
    old_baseline = metadata.get("baseline") or {}
    event_cutoff = old_baseline.get("event_cutoff_at") or result.get("event_cutoff_at")
    receipt_cutoff = old_baseline.get("receipt_cutoff_at") or result.get("receipt_cutoff_at")
    if not anchor or anchor.get("unavailable_reason"):
        unavailable_reason = (anchor or {}).get("unavailable_reason") or "session_anchor_source_missing"
        return {"evidence_status": "UNAVAILABLE", "baseline_value": None,
            "anchor_source": None, "source_record_id": None, "source_hash": None,
            "anchor_trade_date": None, "anchor_event_at": None,
            "anchor_event_time_rule": ("prior SET session close" if round_name == "morning"
                                       else "M1 bar ending at 12:30 ICT"),
            "source_received_at": None, "reason": unavailable_reason,
            "details": {"retrospective": True, "actual_outcomes_read": False},
            "event_cutoff": event_cutoff, "receipt_cutoff": receipt_cutoff}
    candidate_at = _instant(attempt.get("candidate_at"))
    source_received = _instant(anchor.get("source_received_at"))
    details = {**anchor["details"], "retrospective": True,
        "derivation_version": DERIVATION_VERSION, "actual_outcomes_read": False,
        "source_received_after_candidate": bool(candidate_at and source_received and source_received > candidate_at),
        "prediction_attempt_id": attempt["attempt_id"],
        "target_session": round_name, "target_trade_date": task_day.isoformat()}
    return {"evidence_status": "RECONSTRUCTED_RETROSPECTIVE", "baseline_value": anchor["value"],
        "anchor_source": anchor["source"], "source_record_id": anchor["source_record_id"],
        "source_hash": anchor["source_hash"], "anchor_trade_date": anchor["anchor_trade_date"],
        "anchor_event_at": anchor["anchor_event_at"],
        "anchor_event_time_rule": anchor["anchor_event_time_rule"],
        "source_received_at": anchor["source_received_at"], "reason": None, "details": details,
        "event_cutoff": event_cutoff, "receipt_cutoff": receipt_cutoff}


def _insert_evidence(attempt: dict, evidence: dict, revision_no: int) -> dict:
    slot = attempt["slot"]
    evidence_id = str(uuid5(NAMESPACE_URL,
        f"{attempt['attempt_id']}:{BASELINE_ID}:{DERIVATION_VERSION}:{revision_no}"))
    value = evidence.get("baseline_value")
    value_sql = "null" if value is None else format(float(value), ".10g")
    nullable = lambda key: "null" if evidence.get(key) is None else "'" + _sql(evidence[key]) + "'"
    contract = slot.get("contract_version") or "cn340-two-round-v1"
    model_event = nullable("event_cutoff")
    model_receipt = nullable("receipt_cutoff")
    sql = f"""
      insert into public.workbench_baseline_evidence(
        baseline_evidence_id,attempt_id,contract_version,trade_date,round,task,symbol,
        baseline_id,baseline_version,revision_no,baseline_value,evidence_status,derivation_version,
        anchor_source,source_record_id,source_hash,anchor_trade_date,anchor_event_at,
        anchor_event_time_rule,source_received_at,model_event_cutoff_at,model_receipt_cutoff_at,
        reason,details)
      values ('{evidence_id}','{attempt['attempt_id']}','{_sql(contract)}','{slot['trade_date']}',
        '{slot['round']}','task3','{slot['symbol']}','{BASELINE_ID}','{BASELINE_VERSION}',{revision_no},
        {value_sql},'{evidence['evidence_status']}','{DERIVATION_VERSION}',
        {nullable('anchor_source')},{nullable('source_record_id')},{nullable('source_hash')},
        {nullable('anchor_trade_date')},{nullable('anchor_event_at')},
        '{_sql(evidence['anchor_event_time_rule'])}',{nullable('source_received_at')},
        {model_event},{model_receipt},{nullable('reason')},'{_sql(_json(evidence['details']))}'::jsonb)
      on conflict(attempt_id,baseline_id,derivation_version,revision_no) do nothing;
      select json_build_object('baseline_evidence_id',baseline_evidence_id,'attempt_id',attempt_id,
        'trade_date',trade_date,'round',round,'symbol',symbol,'baseline_id',baseline_id,
        'revision_no',revision_no,'baseline_value',baseline_value,'evidence_status',evidence_status,
        'anchor_source',anchor_source,'source_record_id',source_record_id,'source_hash',source_hash,
        'anchor_trade_date',anchor_trade_date,'anchor_event_at',anchor_event_at,
        'anchor_event_time_rule',anchor_event_time_rule,'source_received_at',source_received_at,
        'reason',reason,'details',details,'created_at',created_at)
      from public.workbench_baseline_evidence where baseline_evidence_id='{evidence_id}'
    """
    output = workbench._psql(sql)
    rows = []
    for line in output.splitlines():
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            # psql also emits command tags such as "INSERT 0 1" between
            # the insert and the readback query.
            continue
        if row.get("baseline_evidence_id") == evidence_id:
            rows.append(row)
    if len(rows) != 1:
        raise RuntimeError(f"baseline evidence readback failed for attempt {attempt['attempt_id']}")
    return rows[0]


def backfill(start: date, end: date, *, apply: bool = False) -> dict:
    if start > end or (end - start).days > 30:
        raise ValueError("baseline date range must be at most 31 calendar days")
    if apply:
        workbench.ensure_schema()
    exists = workbench._psql(
        "select (to_regclass('public.workbench_baseline_evidence') is not null)::text")
    if exists != "true":
        raise RuntimeError("baseline evidence table is missing; run the local workbench schema setup")

    attempts = [row for row in _selected_attempts(start, end)
        if (row.get("slot") or {}).get("task") == "task3"]
    if not attempts:
        return {"status": "no_selected_task3_attempts", "rows": []}
    anchor_days = {_previous_session(date.fromisoformat(row["slot"]["trade_date"]))
                   for row in attempts if row["slot"]["round"] == "morning"}
    daily_start = min(anchor_days) if anchor_days else start
    if (end - daily_start).days > 30:
        raise ValueError("requested range plus prior-session anchors must fit within 31 calendar days")
    daily_by_symbol = {}
    store = local_data.local_storage()
    for symbol in ("ADVANC", "KBANK"):
        existing_rows = store.daily_market_rows(
            symbol, daily_start.isoformat(), end.isoformat(), limit=31)
        existing_dates = {row["trade_date"] for row in existing_rows}
        needed_dates = {day.isoformat() for day in anchor_days}
        missing_dates = needed_dates - existing_dates
        fetched_rows = []
        if missing_dates:
            fetched_rows = fetch_public_history(symbol, daily_start, end, retrieved_at=datetime.now(UTC))
            fetched_dates = {row["trade_date"] for row in fetched_rows}
            if not missing_dates <= fetched_dates:
                missing = sorted(missing_dates - fetched_dates)
                raise RuntimeError(f"SET history is missing previous-session anchors for {symbol}: {missing}")
            fetched_rows = [row for row in fetched_rows if row["trade_date"] in missing_dates]
            if apply:
                store.insert_daily_market_history_if_absent(fetched_rows)
        daily_by_symbol[symbol] = existing_rows + fetched_rows
    bars = store.pi_mt5_bars(("ADVANC", "KBANK"), start.isoformat(), end.isoformat(),
        intervals=("1m",), include_imputed=False)

    existing = _existing_evidence(start, end)
    result_rows = []
    for attempt in attempts:
        slot = attempt["slot"]
        if slot.get("symbol") not in {"ADVANC", "KBANK"} or slot.get("round") not in {"morning", "afternoon"}:
            continue
        result = attempt.get("result") or {}
        if workbench_evaluation._baseline_info(result, "task3", slot["round"]).get("status") == "CAPTURED":
            result_rows.append({"attempt_id": attempt["attempt_id"], "trade_date": slot["trade_date"],
                "round": slot["round"], "symbol": slot["symbol"], "status": "CAPTURED_EXISTS"})
            continue
        target_day = date.fromisoformat(slot["trade_date"])
        anchor = (_daily_anchor(daily_by_symbol[slot["symbol"]], slot["symbol"], target_day)
                  if slot["round"] == "morning"
                  else _m1_anchor(bars, slot["symbol"], target_day))
        evidence = _make_evidence(attempt, anchor)
        identity = (attempt["attempt_id"], BASELINE_ID, DERIVATION_VERSION)
        old = existing.get(identity)
        same = old and old.get("evidence_status") == evidence["evidence_status"] \
            and old.get("baseline_value") == evidence.get("baseline_value") \
            and old.get("source_record_id") == evidence.get("source_record_id") \
            and old.get("source_hash") == evidence.get("source_hash") \
            and old.get("details") == evidence.get("details")
        if same:
            result_rows.append({"attempt_id": attempt["attempt_id"], "trade_date": slot["trade_date"],
                "round": slot["round"], "symbol": slot["symbol"], "status": "ALREADY_RECORDED",
                "baseline_value": old.get("baseline_value"), "evidence_status": old.get("evidence_status")})
            continue
        revision = int(old.get("revision_no", 0)) + 1 if old else 1
        if apply:
            saved = _insert_evidence(attempt, evidence, revision)
            result_rows.append({"attempt_id": attempt["attempt_id"], "trade_date": slot["trade_date"],
                "round": slot["round"], "symbol": slot["symbol"], "status": "APPENDED",
                "baseline_value": saved.get("baseline_value"), "evidence_status": saved.get("evidence_status"),
                "anchor_source": saved.get("anchor_source"), "anchor_event_at": saved.get("anchor_event_at"),
                "source_received_at": saved.get("source_received_at"), "source_hash": saved.get("source_hash"),
                "reason": saved.get("reason"), "revision_no": saved.get("revision_no")})
        else:
            result_rows.append({"attempt_id": attempt["attempt_id"], "trade_date": slot["trade_date"],
                "round": slot["round"], "symbol": slot["symbol"], "status": "WOULD_APPEND",
                "baseline_value": evidence.get("baseline_value"),
                "evidence_status": evidence.get("evidence_status"),
                "anchor_source": evidence.get("anchor_source"), "anchor_event_at": evidence.get("anchor_event_at"),
                "source_received_at": evidence.get("source_received_at"), "source_hash": evidence.get("source_hash"),
                "reason": evidence.get("reason"), "revision_no": revision})
    return {"status": "applied" if apply else "dry_run", "count": len(result_rows), "rows": result_rows}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--from-date", required=True, help="first target trade date, YYYY-MM-DD")
    parser.add_argument("--through-date", required=True, help="last target trade date, YYYY-MM-DD")
    parser.add_argument("--apply", action="store_true", help="append evidence to the isolated local workbench DB")
    args = parser.parse_args()
    start, end = date.fromisoformat(args.from_date), date.fromisoformat(args.through_date)
    print(json.dumps(backfill(start, end, apply=args.apply), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
