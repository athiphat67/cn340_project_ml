"""Explicit, per-release source admission. Unapproved MT5 contracts fail closed."""
from dataclasses import replace
import json
from pathlib import Path

from .model_adapters import ReleaseState

DEFAULT_PATH = Path(__file__).resolve().parents[3] / "configs/prediction_sources.json"


def mt5_input_record(row, dataset_id, *, volume_unit="source_units"):
    """One canonical conversion for imported files, rehearsal and database reads."""
    import hashlib
    fields = {k: float(row[k]) for k in ("open", "high", "low", "close", "volume")}
    payload = {"file": row["raw_sha256"], "row": int(row["source_row_number"]), "fields": fields}
    return dict(kind="bars", data_kind="provider_1m_bar", symbol=row["symbol"],
        provider_symbol=row["symbol"], source="pi_securities_mt5", interval="1m", trade_date=row["trade_date"],
        event_start=row["timestamp"], event_end=row["bar_end"], received_at=row["received_at"],
        ingested_at=row.get("recorded_at", row["received_at"]), timestamp_convention="bar_open", price_basis="raw",
        fields=fields, units={k: volume_unit if k == "volume" else "THB" for k in fields},
        content_hash=hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest(),
        revision_id=f'{dataset_id}:{row["raw_sha256"]}:{row["source_row_number"]}', revision_no=0,
        complete=True, session=row["session"], quality="degraded", reference_kind=None,
        is_imputed=bool(row.get("is_imputed", False)))


def compare_ohlc(left, right, *, tolerance=1e-5):
    """Provider float encodings are compared below the smallest SET price tick."""
    from math import isclose, isfinite
    if not isfinite(tolerance) or not 0 < tolerance < 0.005:
        raise ValueError("OHLC tolerance must be smaller than half the minimum price tick")
    from .input_snapshot import instant
    a = {instant(r["timestamp"]): r for r in left}
    b = {instant(r["timestamp"]): r for r in right}
    overlap = sorted(a.keys() & b.keys())
    matches = sum(all(isclose(float(a[t][k]), float(b[t][k]), rel_tol=0, abs_tol=tolerance)
                      for k in ("open", "high", "low", "close")) for t in overlap)
    volume_matches = sum(float(a[t]["volume"]) == float(b[t]["volume"]) for t in overlap)
    return {"overlap": len(overlap), "ohlc_matches": matches, "volume_matches": volume_matches,
            "price_tolerance": tolerance, "compatibility_approved": False}


def load_source_policy(path=DEFAULT_PATH, *, fallback=False):
    raw = json.loads(Path(path).read_text())
    if raw.get("version") != 1 or not isinstance(raw.get("slots"), dict):
        raise ValueError("invalid prediction source policy")
    if fallback:
        if not isinstance(raw.get("fallback_slots"), dict) or not raw["fallback_slots"]:
            raise ValueError("no preconfigured fallback source policy")
        raw = {**raw, "slots": raw["fallback_slots"]}
    return raw


def admitted_mt5_volume_unit(source_policy):
    entries = source_policy.get("slots", {}).values()
    return "shares" if any(e.get("source") == "pi_securities_mt5" and e.get("approved") is True
        and e.get("volume_unit") == "shares" and e.get("same_source_history_evidence")
        for e in entries) else "source_units"


def configure_registry(registry, policy, source_policy, *, execution_mode="LIVE", trade_date=None):
    """Admit a source only against the exact model release and evidence references."""
    from .prediction_schedule import round_slots_for_date
    from datetime import datetime
    from .prediction_schedule import THAI
    from .trading_calendar import load_calendar

    day = trade_date or datetime.now(THAI).date()
    calendar = load_calendar(version=policy.calendar_version)
    if not calendar.is_trading_day(day):
        day = calendar.next_trading_day(day)
    slots = round_slots_for_date(day, policy=policy)
    allowed = {f"{s.task}/{s.round}/{s.symbol}" for s in slots}
    if not set(source_policy["slots"]) <= allowed:
        raise ValueError("unknown source-policy slot")
    for slot in slots:
        ready = registry.resolve(slot, policy)
        if ready.release is None:
            continue
        if slot.task == "task3":
            from .prediction_schedule import previous_trading_day
            previous = previous_trading_day(day, calendar)
            second_previous = previous_trading_day(previous, calendar)
            # The pinned live.py requires peers for two prior sessions and today.
            # Keep a full extra calendar day so both historical closing labels survive.
            days = (day - second_previous).days + 1
            inputs = tuple(replace(req, lookback_days=min(req.lookback_days, days))
                           if req.kind == "bars" and req.optional else req for req in ready.release.inputs)
            registry.register(slot.task, slot.round, slot.symbol,
                release=replace(ready.release, inputs=inputs), adapter=ready.adapter, reason=ready.reason)
            ready = registry.resolve(slot, policy)
        entry = source_policy["slots"].get(f"{slot.task}/{slot.round}/{slot.symbol}")
        if entry is None:
            continue
        source = entry.get("source")
        reason = None
        if source not in {"yahoo_chart_1m", "pi_securities_mt5", "yahoo_with_mt5_history"}:
            reason = "source_not_supported"
        elif source == "yahoo_with_mt5_history":
            if (entry.get("release_id") != ready.release.release_id or entry.get("approved") is not True
                    or not (isinstance(entry.get("owner_approval"), str) and entry["owner_approval"].strip())):
                reason = "merged_history_source_unapproved"
        elif source == "pi_securities_mt5":
            required = ("owner_approval", "timezone_evidence", "alignment_evidence")
            if (entry.get("release_id") != ready.release.release_id
                    or not all(isinstance(entry.get(k), str) and entry[k].strip() for k in required)
                    or not (entry.get("approved") is True or
                            execution_mode == "REPLAY" and entry.get("replay_only") is True)):
                reason = "mt5_model_owner_compatibility_unapproved"
            elif slot.task == "task3" and (entry.get("volume_unit") != "shares"
                    or not entry.get("same_source_history_evidence")):
                reason = "mt5_volume_units_or_history_unverified"
            elif any("TTB" in req.symbols for req in ready.release.inputs if req.kind == "bars") and not entry.get("ttb_alignment_evidence"):
                reason = "mt5_ttb_alignment_unverified"
        if reason:
            registry.register(slot.task, slot.round, slot.symbol, state=ReleaseState.BLOCKED, reason=reason)
            continue
        inputs = tuple(replace(req, source=source,
                        units=(("volume", "shares"),) if source in {"pi_securities_mt5", "yahoo_with_mt5_history"}
                        and slot.task == "task3" else req.units)
                       if req.kind == "bars" else req
                       for req in ready.release.inputs)
        registry.register(slot.task, slot.round, slot.symbol,
            release=replace(ready.release, inputs=inputs), adapter=ready.adapter,
            reason="source_policy:" + json.dumps({k: entry[k] for k in (
                "source", "release_id", "owner_approval", "timezone_evidence", "alignment_evidence",
                "volume_unit", "same_source_history_evidence", "ttb_alignment_evidence") if k in entry}, sort_keys=True))
    return registry
