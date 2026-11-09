"""Read-only two-round slots, latest results, attempt history and readiness."""

from __future__ import annotations

from datetime import date,datetime
from http.server import BaseHTTPRequestHandler
from urllib.parse import parse_qs, urlsplit
from zoneinfo import ZoneInfo

from api._http import send_json
from src.live_fetcher.market_data.supabase_storage import StorageError
from src.live_fetcher.operations.runtime import make_storage
from src.live_fetcher.dashboard.round_evaluation import canonical_round_attempts, validate_round_outcome
from src.live_fetcher.prediction.batch_e_adapters import build_batch_e_registry
from src.live_fetcher.prediction.prediction_schedule import load_round_policy, round_slots_for_date
from src.live_fetcher.prediction.trading_calendar import CalendarError


def _instant(value):
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None and parsed.utcoffset() is not None else None


def read_rounds(storage, query: dict[str, list[str]]) -> tuple[int, dict]:
    policy=load_round_policy()
    contract=query.get("contract_version",[policy.contract_version])[0]
    view=query.get("view",["slots"])[0]
    if contract!=policy.contract_version:
        return 400,{"status":"error","error":"Unsupported contract version"}
    if view=="predictions": view="slots"
    if view not in {"slots","history","readiness","capabilities"}:
        return 400,{"status":"error","error":"Invalid round view"}
    try:
        selected=query.get("date",[datetime.now(ZoneInfo("Asia/Bangkok")).date().isoformat()])[0]
        day=date.fromisoformat(selected)
        symbol=query.get("symbol",[None])[0]; task=query.get("task",[None])[0]
        round_name=query.get("round",[None])[0]
        if symbol not in {None,"ADVANC","KBANK"} or task not in {None,"task2","task3"} or round_name not in {None,"morning","afternoon"}:
            raise ValueError
        page=int(query.get("page",["1"])[0]); size=int(query.get("page_size",["100"])[0])
        if not 1<=page<=10000 or not 1<=size<=500: raise ValueError
    except (TypeError,ValueError):
        return 400,{"status":"error","error":"Invalid round filters"}
    if view=="capabilities":
        return 200,{"status":"ok","contract_version":contract,
            "calendar_version":policy.calendar_version,"targets":[{"task":t,"round":r,"target_definition_id":target.id,
            "definition":target.definition,"output_unit":target.output_unit} for t,r,target in policy.targets],
            "rounds":[{"round":t.name,"preparation":t.preparation.isoformat(),"event_cutoff":t.event_cutoff.isoformat(),
            "receipt_cutoff":t.receipt_cutoff.isoformat(),"inference_start":t.inference_start.isoformat(),
            "deadline_exclusive":t.deadline_exclusive.isoformat()} for t in policy.timings]}
    try:
        storage=storage or make_storage()
        slots=round_slots_for_date(day,policy=policy)
        if view=="readiness":
            persisted=storage.complete_prediction_round_read(storage.prediction_round_slots,
                identity=lambda row:(row.get("contract_version"),row.get("trade_date"),row.get("symbol"),row.get("task"),row.get("round")),
                contract_version=contract,trade_from=selected,trade_to=selected,symbol=symbol,task=task,round_name=round_name)
            known={tuple(row[name] for name in ("contract_version","trade_date","symbol","task","round")):row for row in persisted}
            entries=[]
            registry=build_batch_e_registry(policy)
            for slot in slots:
                if (symbol and slot.symbol!=symbol) or (task and slot.task!=task) or (round_name and slot.round!=round_name): continue
                ready=registry.resolve(slot,policy)
                saved=known.get(slot.identity)
                entries.append({**slot.as_dict(),"release_state":saved["readiness_state"] if saved else ready.state.value,
                                "release_reason":saved["readiness_reason"] if saved else ready.reason,
                                "input_state":"NOT_CHECKED" if saved is None else None,
                                "prediction":None,"persisted":False})
            return 200,{"status":"ok","contract_version":contract,"date":selected,"readiness":entries}
        filters=dict(contract_version=contract,trade_from=selected,trade_to=selected,symbol=symbol,task=task,round_name=round_name)
        if view=="history":
            rows=storage.complete_prediction_round_read(storage.prediction_round_attempts,
                identity=lambda row:row.get("attempt_id"),**filters)
            rows.sort(key=lambda row:(row["created_at"],row["attempt_id"]))
            start=(page-1)*size
            return 200,{"status":"ok","contract_version":contract,"date":selected,
                "attempts":rows[start:start+size],"history":{"page":page,"page_size":size,
                "total":len(rows),"has_more":start+size<len(rows)}}
        rows=storage.complete_prediction_round_read(storage.prediction_round_slots,
            identity=lambda row:(row.get("contract_version"),row.get("trade_date"),row.get("symbol"),row.get("task"),row.get("round")),**filters)
        attempts=storage.complete_prediction_round_read(storage.prediction_round_attempts,
            identity=lambda row:row.get("attempt_id"),**filters)
        outcomes=storage.complete_prediction_round_read(storage.prediction_round_outcomes,
            identity=lambda row:(row.get("contract_version"),row.get("trade_date"),row.get("symbol"),row.get("task"),row.get("round")),**filters)
        keys={(r["contract_version"],r["trade_date"],r["symbol"],r["task"],r["round"]):r for r in rows}
        registry=build_batch_e_registry(policy)
        for slot in slots:
            key=(contract,selected,slot.symbol,slot.task,slot.round)
            if (symbol and slot.symbol!=symbol) or (task and slot.task!=task) or (round_name and slot.round!=round_name): continue
            if key not in keys:
                ready=registry.resolve(slot,policy)
                keys[key]={**slot.as_dict(),"readiness_state":ready.state.value,"readiness_reason":ready.reason}
        latest={}
        for attempt in attempts:
            key=tuple(attempt[name] for name in ("contract_version","trade_date","symbol","task","round"))
            if key not in keys: continue
            if key not in latest or attempt["revision_no"]>latest[key]["revision_no"]: latest[key]=attempt
        canonical,_=canonical_round_attempts(attempts,policy=policy)
        actual={tuple(row[name] for name in ("contract_version","trade_date","symbol","task","round")):row for row in outcomes}
        records=[]
        for key,row in keys.items():
            if symbol and key[2]!=symbol or task and key[3]!=task or round_name and key[4]!=round_name: continue
            attempt=latest.get(key); prediction_attempt=canonical.get(key); outcome=actual.get(key)
            audit=attempt.get("audit") if attempt and isinstance(attempt.get("audit"),dict) else {}
            warning=(audit.get("input_reason") or attempt.get("input_reason")) if attempt else None
            degraded = bool(attempt and attempt.get("execution_status") == "SUCCEEDED"
                and str(warning or "").startswith("authorized_incomplete_inputs:"))
            deadline=_instant(attempt.get("deadline_at")) if attempt else _instant(row.get("deadline_at"))
            issued=_instant(attempt.get("issued_at")) if attempt else None
            saved_at=_instant(attempt.get("created_at")) if attempt else None
            has_output=bool(attempt and attempt.get("execution_status")=="SUCCEEDED"
                and ((key[3]=="task2" and attempt.get("prediction_label") in {"Up","Not Up"})
                     or (key[3]=="task3" and attempt.get("predicted_close") is not None)))
            is_late=bool(has_output and deadline and saved_at and (saved_at>=deadline or issued is None or issued>=deadline))
            is_recovered=bool(attempt and attempt.get("execution_mode")=="MANUAL_RECOVERY")
            display_attempt = prediction_attempt or (attempt if has_output and (degraded or is_late or is_recovered) else None)
            prediction=None
            if display_attempt:
                prediction=({"label":display_attempt["prediction_label"],"probability_up":display_attempt.get("probability_up")}
                    if key[3]=="task2" else {"predicted_close":display_attempt["predicted_close"]})
            now=datetime.now(ZoneInfo("Asia/Bangkok"))
            inference_start=_instant(row.get("inference_start_at"))
            persistence_status=("NOT_DUE" if attempt is None and inference_start and now<inference_start else
                "UNCONFIRMED" if attempt is None else
                "CONFIRMED_LATE" if is_late else "CONFIRMED" if saved_at is not None else "UNKNOWN")
            deadline_status=("LATE" if is_late else "ON_TIME" if has_output and saved_at is not None else
                "MISSED" if now>=deadline else "OPEN") if deadline else "UNKNOWN"
            _,outcome_reason=validate_round_outcome(outcome,policy=policy) if outcome else (None,"actual_missing")
            if degraded:
                eligibility="degraded_input_excluded"
            elif is_late:
                eligibility="late_prediction_excluded"
            elif outcome_reason:
                eligibility=outcome_reason
            else:
                eligibility="ELIGIBLE" if prediction_attempt else "prediction_missing"
            records.append({**row,"latest_attempt":attempt,"prediction_attempt":prediction_attempt,"prediction":
                prediction,"model_readiness":row.get("readiness_state"),
                "input_state":attempt.get("input_state") if attempt else "NOT_CHECKED" if persistence_status=="NOT_DUE" else "UNKNOWN",
                "inference_status":attempt.get("execution_status") if attempt else "NOT_DUE" if persistence_status=="NOT_DUE" else "UNKNOWN",
                "persistence_status":persistence_status,"deadline_status":deadline_status,
                "result_status":"RECOVERED_LATE" if is_recovered and is_late else
                    "RECOVERED" if is_recovered else "LATE" if is_late else
                    "DEGRADED" if degraded else "ON_TIME" if prediction_attempt else "UNCONFIRMED" if attempt is None else "UNRESOLVED",
                "input_quality":"DEGRADED" if degraded else "READY" if prediction_attempt else None,
                "input_warning":warning if degraded else None,
                "outcome":outcome,"evaluation_eligibility":eligibility})
        records.sort(key=lambda row:(row["round"],row["task"],row["symbol"]))
        start=(page-1)*size
        return 200,{"status":"ok","contract_version":contract,"date":selected,"slots":records[start:start+size],
            "history":{"page":page,"page_size":size,"total":len(records),"has_more":start+size<len(records)}}
    except (StorageError,CalendarError):
        return 503,{"status":"error","error":"Round data unavailable"}


class handler(BaseHTTPRequestHandler):
    def do_GET(self):
        status,payload=read_rounds(None,parse_qs(urlsplit(self.path).query))
        send_json(self,status,payload)
