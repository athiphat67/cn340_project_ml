"""Guarded delivery of eligible one-click outbox requests to the canonical ledger.

Experimental and historical workbench attempts are deliberately not convertible to
canonical requests. Live requests must come from the accepted LIVE round runner.
"""
from __future__ import annotations

from datetime import datetime
from math import isfinite
import json
import os
from urllib.parse import urlparse
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from ..market_data.supabase_storage import StorageError

THAI = ZoneInfo("Asia/Bangkok")
OWNED_RPCS = (
    "/rpc/acquire_prediction_execution_lease",
    "/rpc/renew_prediction_execution_lease",
    "/rpc/release_prediction_execution_lease",
    "/rpc/record_prediction_round_attempt_owned",
    "/rpc/record_prediction_round_outcome_owned",
)
ATTEMPT_COLUMNS = (
    "attempt_id,request_key,request_payload,contract_version,trade_date,symbol,task,round,revision_no,"
    "supersedes_attempt_id,release_id,release_state,release_reason,input_state,execution_status,"
    "execution_mode,event_cutoff_at,receipt_cutoff_at,inference_start_at,deadline_at,issued_at,"
    "input_snapshot_id,audit,prediction_label,probability_up,predicted_close,created_at"
)


def inspect_hosted_contract(storage=None) -> dict:
    """Read only: identify the policy-pinned project and check its published schema."""
    if storage is None:
        from .dispatch import storage as create_storage
        storage = create_storage()
    from ..prediction.source_policy import load_source_policy
    expected_ref=load_source_policy().get("supabase_project_ref")
    host = urlparse(storage.base_url).hostname or ""
    project_matches_policy = host == f"{expected_ref}.supabase.co"
    document = storage._request("GET", "")
    paths = document.get("paths", {}) if isinstance(document, dict) else {}
    expected_columns = ATTEMPT_COLUMNS
    attempt_table_ok = True
    try:
        storage._request("GET", "prediction_round_attempts", query=[
            ("select", expected_columns), ("limit", "0")])
        storage._request("GET", "prediction_round_slots", query=[
            ("select", "contract_version,trade_date,symbol,task,round,target_definition_id,"
             "calendar_version,readiness_state,readiness_reason,updated_at"), ("limit", "0")])
    except Exception as error:
        attempt_table_ok = False
        attempt_table_error = f"{type(error).__name__}: {str(error)[:240]}"
    missing = [path for path in OWNED_RPCS if path not in paths]
    return {
        "project_host": host,
        "expected_project_ref": expected_ref,
        "project_matches_policy": project_matches_policy,
        "attempt_table_columns_readable": attempt_table_ok,
        "attempt_table_error": None if attempt_table_ok else attempt_table_error,
        # Migration 020 intentionally makes this table private; use fenced RPCs.
        "lease_table_readable": False,
        "lease_table_access": "FENCED_RPC_ONLY",
        "lease_table_error": "Direct table access is intentionally revoked; use owned RPCs.",
        "published_owned_rpcs": [path for path in OWNED_RPCS if path in paths],
        "missing_owned_rpcs": missing,
        "write_permission_exercised": False,
        "write_ready": project_matches_policy and attempt_table_ok and not missing,
    }


def _instant(value, name):
    if not isinstance(value, str):
        raise ValueError(f"{name}_missing")
    try:
        result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as error:
        raise ValueError(f"{name}_invalid") from error
    if result.tzinfo is None or result.utcoffset() is None:
        raise ValueError(f"{name}_timezone_missing")
    return result


def validate_live_request(request: dict, *, now: datetime | None = None) -> dict:
    """Reject replay/preview or stale, incomplete, late, or contract-mismatched attempts."""
    if not isinstance(request, dict) or set(request) != {"request_key", "attempt_id", "slot", "attempt"}:
        raise ValueError("canonical_request_shape_invalid")
    slot, attempt = request["slot"], request["attempt"]
    if not isinstance(slot, dict) or not isinstance(attempt, dict):
        raise ValueError("canonical_request_shape_invalid")
    if attempt.get("execution_mode") != "LIVE":
        raise ValueError("experimental_or_replay_results_are_not_deliverable")
    if attempt.get("execution_status") != "SUCCEEDED":
        raise ValueError("inference_not_succeeded")
    if attempt.get("release_state") != "READY" or attempt.get("input_state") != "READY":
        raise ValueError("mandatory_release_or_input_blocker")
    if slot.get("contract_version") != "cn340-two-round-v1":
        raise ValueError("unsupported_contract_version")
    required_ids = (request.get("request_key"), request.get("attempt_id"), attempt.get("release_id"),
                    attempt.get("input_snapshot_id"))
    if not all(isinstance(item, str) and item.strip() for item in required_ids):
        raise ValueError("canonical_identity_or_model_provenance_missing")
    try:
        UUID(request["request_key"])
        UUID(request["attempt_id"])
    except (ValueError, TypeError, AttributeError) as error:
        raise ValueError("canonical_request_ids_must_be_uuids") from error
    audit = attempt.get("audit")
    if not isinstance(audit, dict):
        raise ValueError("input_audit_missing")
    if audit.get("snapshot_id") != attempt.get("input_snapshot_id"):
        raise ValueError("snapshot_provenance_mismatch")
    if (slot.get("readiness_state") != attempt.get("release_state")
            or slot.get("readiness_reason") != attempt.get("release_reason")):
        raise ValueError("slot_and_attempt_readiness_mismatch")
    try:
        from ..prediction.prediction_schedule import load_round_policy, round_slots_for_date
        day = datetime.strptime(slot.get("trade_date", ""), "%Y-%m-%d").date()
        policy = load_round_policy()
        model_slot = next(item for item in round_slots_for_date(day, policy=policy)
                          if (item.symbol, item.task, item.round) ==
                          (slot.get("symbol"), slot.get("task"), slot.get("round")))
    except Exception as error:
        raise ValueError("canonical_slot_not_in_accepted_schedule") from error
    model_identity=model_slot.as_dict()
    for field in ("contract_version","trade_date","symbol","task","round","target_definition_id","calendar_version"):
        if slot.get(field)!=model_identity.get(field):
            raise ValueError(f"{field}_does_not_match_contract")
    for field in ("event_cutoff_at", "receipt_cutoff_at", "inference_start_at", "deadline_at"):
        actual = _instant(attempt.get(field), field)
        expected = getattr(model_slot, field)
        if actual.astimezone(THAI) != expected.astimezone(THAI):
            raise ValueError(f"{field}_does_not_match_contract")
    issued = _instant(attempt.get("issued_at"), "issued_at").astimezone(THAI)
    moment = now or datetime.now(THAI)
    if moment.tzinfo is None or moment.utcoffset() is None:
        raise ValueError("execution_clock_timezone_missing")
    moment = moment.astimezone(THAI)
    if slot.get("trade_date") != moment.date().isoformat():
        raise ValueError("historical_or_noncurrent_trade_date_is_not_deliverable")
    if issued < model_slot.inference_start_at or issued >= model_slot.deadline_at:
        raise ValueError("prediction_issued_outside_contract_window")
    if issued > moment:
        raise ValueError("prediction_issue_time_is_in_future")
    if moment >= model_slot.deadline_at:
        raise ValueError("delivery_deadline_expired")
    if not isinstance(audit.get("coverage"), list):
        raise ValueError("input_coverage_provenance_missing")
    provenance = audit.get("source_provenance")
    if not isinstance(provenance, list) or not provenance:
        raise ValueError("input_source_provenance_missing")
    for entry in provenance:
        if not isinstance(entry, dict) or not all(entry.get(key) for key in
                ("source", "symbol", "content_hash", "revision_id")):
            raise ValueError("input_source_revision_missing")
        if not isinstance(entry["content_hash"], str) or len(entry["content_hash"]) != 64 or any(
                char not in "0123456789abcdefABCDEF" for char in entry["content_hash"]):
            raise ValueError("input_content_hash_invalid")
        if entry.get("quality") not in {"healthy","degraded"}:
            raise ValueError("input_quality_not_accepted")
        event = _instant(entry.get("event_end"), "source_event_time").astimezone(THAI)
        received = _instant(entry.get("received_at"), "source_receipt_time").astimezone(THAI)
        event_start = _instant(entry.get("event_start"), "source_event_start").astimezone(THAI)
        if event_start > event or event > model_slot.event_cutoff_at or received > model_slot.receipt_cutoff_at:
            raise ValueError("source_receipt_or_event_exceeds_cutoff")
    if slot.get("task") == "task2":
        if attempt.get("prediction_label") not in {"Up", "Not Up"} or attempt.get("predicted_close") is not None:
            raise ValueError("task2_output_contract_mismatch")
        probability = attempt.get("probability_up")
        if probability is not None:
            try:
                probability = float(probability)
            except (TypeError, ValueError) as error:
                raise ValueError("task2_output_contract_mismatch") from error
            if not isfinite(probability) or not 0 <= probability <= 1:
                raise ValueError("task2_output_contract_mismatch")
    elif slot.get("task") == "task3":
        try:
            predicted = float(attempt.get("predicted_close"))
        except (TypeError, ValueError) as error:
            raise ValueError("task3_output_contract_mismatch") from error
        if predicted <= 0 or not isfinite(predicted) or attempt.get("prediction_label") is not None or attempt.get("probability_up") is not None:
            raise ValueError("task3_output_contract_mismatch")
    else:
        raise ValueError("unsupported_task")
    return {"slot": model_slot, "issued_at": issued.isoformat(), "now": moment.isoformat()}


def _local_rows(job_id):
    from . import workbench
    rows=workbench._psql(
        "select json_build_object('delivery_id',d.delivery_id,'attempt_id',d.attempt_id,'run_id',d.run_id,"
        "'status',d.status,'source_mode',d.source_mode,'request_key',d.request_key,'canonical_request',d.canonical_request,'payload',d.payload,"
        "'mode',r.mode,'trade_date',r.trade_date) from public.workbench_delivery_outbox d "
        "join public.workbench_runs r on r.run_id=d.run_id "
        f"join public.workbench_one_click_jobs j on j.run_id=r.run_id where j.job_id='{workbench._sql(job_id)}' "
        "order by d.created_at,d.attempt_id")
    return [json.loads(line) for line in rows.splitlines() if line]


def _record_attempt(delivery_id, request_key, status, *, error=None, remote=None, attempt_id=None):
    from . import workbench
    started = attempt_id is None
    attempt_id = str(uuid4()) if started else attempt_id
    readback=json.dumps(remote,separators=(",",":"),sort_keys=True).replace("'","''") if remote else None
    request_sql = 'null' if not request_key else chr(39)+workbench._sql(request_key)+chr(39)
    error_sql = 'null' if not error else chr(39)+workbench._sql(error[:500])+chr(39)
    remote_id_sql = 'null' if not remote else chr(39)+workbench._sql(remote.get('attempt_id',''))+chr(39)
    remote_created_sql = 'null' if not remote else chr(39)+workbench._sql(remote.get('created_at',''))+chr(39)
    readback_sql = 'null' if not readback else chr(39)+readback+chr(39)+'::jsonb'
    if started:
        terminal_at = 'null' if status == 'DELIVERING' else 'clock_timestamp()'
        workbench._psql(
            "insert into public.workbench_delivery_attempts(delivery_attempt_id,delivery_id,request_key,status,finished_at,error,"
            "remote_attempt_id,remote_created_at,readback) values "
            f"('{attempt_id}','{delivery_id}',{request_sql},'{workbench._sql(status)}',{terminal_at},{error_sql},"
            f"{remote_id_sql},{remote_created_sql},{readback_sql})")
        workbench._psql(
            f"update public.workbench_delivery_outbox set status='{workbench._sql(status)}',"
            "attempt_count=attempt_count+1,last_attempt_at=clock_timestamp(),"
            f"last_error={error_sql},remote_created_at={remote_created_sql} "
            f"where delivery_id='{workbench._sql(delivery_id)}'")
    else:
        workbench._psql(
            f"update public.workbench_delivery_attempts set status='{workbench._sql(status)}',finished_at=clock_timestamp(),"
            f"error={error_sql},remote_attempt_id={remote_id_sql},remote_created_at={remote_created_sql},readback={readback_sql} "
            f"where delivery_attempt_id='{workbench._sql(attempt_id)}' and delivery_id='{workbench._sql(delivery_id)}'")
        workbench._psql(
            f"update public.workbench_delivery_outbox set status='{workbench._sql(status)}',last_error={error_sql},"
            f"remote_created_at={remote_created_sql} where delivery_id='{workbench._sql(delivery_id)}'")
    return attempt_id


def _full_readback_matches(request, row, slot_rows=None):
    if not isinstance(row, dict):
        return False
    slot, attempt=request["slot"],request["attempt"]
    expected={"attempt_id":request["attempt_id"],"request_key":request["request_key"],
        "contract_version":slot["contract_version"],"trade_date":slot["trade_date"],"symbol":slot["symbol"],
        "task":slot["task"],"round":slot["round"],"release_id":attempt.get("release_id"),
        "release_state":attempt["release_state"],"release_reason":attempt.get("release_reason"),
        "input_state":attempt["input_state"],
        "execution_status":attempt["execution_status"],"execution_mode":attempt["execution_mode"],
        "input_snapshot_id":attempt.get("input_snapshot_id"),"prediction_label":attempt.get("prediction_label"),
        "probability_up":attempt.get("probability_up"),"predicted_close":attempt.get("predicted_close"),
        "audit":attempt.get("audit")}
    timestamp_fields=("event_cutoff_at","receipt_cutoff_at","inference_start_at","deadline_at","issued_at")
    expected.update({key: attempt.get(key) for key in timestamp_fields})
    for key,value in expected.items():
        actual = row.get(key)
        if key in timestamp_fields:
            try:
                if _instant(actual, key).astimezone(THAI) != _instant(value, key).astimezone(THAI):
                    return False
            except ValueError:
                return False
        elif actual != value:
            return False
    if row.get("request_payload") != request:
        return False
    revision_no = row.get("revision_no")
    if not isinstance(revision_no, int) or revision_no < 0:
        return False
    slots = slot_rows if slot_rows is not None else []
    if len(slots) != 1:
        return False
    expected_slot = {key: slot.get(key) for key in
                     ("contract_version", "trade_date", "symbol", "task", "round", "target_definition_id", "calendar_version")}
    expected_slot.update({key: slot.get(key) for key in ("readiness_state", "readiness_reason")})
    if any(slots[0].get(key) != value for key, value in expected_slot.items()):
        return False
    return bool(row.get("created_at"))


def dispatch_job(job_id, *, storage=None, writes_enabled=None, now=None):
    """Dispatch only already-built, current-day LIVE requests; old workbench runs stay held."""
    rows=_local_rows(job_id)
    if not rows:
        return {"job_id":job_id,"status":"NO_DELIVERIES","deliveries":[]}
    enabled=(os.environ.get("CN340_CANONICAL_WRITES_ENABLED") == "YES") if writes_enabled is None else bool(writes_enabled)
    outcomes=[]
    candidates=[]
    for row in rows:
        request=row.get("canonical_request")
        if row.get("source_mode")!="LIVE" or not isinstance(request,dict):
            outcomes.append({"delivery_id":row["delivery_id"],"attempt_id":row["attempt_id"],
                "status":"EXPERIMENTAL_HELD","reason":"No eligible LIVE canonical request; experimental/replay rows are never promoted."})
            continue
        try:
            validate_live_request(request,now=now)
        except ValueError as error:
            _record_attempt(row["delivery_id"],request.get("request_key"),"BLOCKED",error=str(error))
            outcomes.append({"delivery_id":row["delivery_id"],"attempt_id":row["attempt_id"],"status":"BLOCKED","reason":str(error)})
            continue
        candidates.append((row,request))
    if not candidates:
        status="EXPERIMENTAL_HELD" if all(item["status"]=="EXPERIMENTAL_HELD" for item in outcomes) else "BLOCKED"
        return {"job_id":job_id,"status":status,"deliveries":outcomes,"hosted_write":False}
    if not enabled:
        for row,request in candidates:
            _record_attempt(row["delivery_id"],request["request_key"],"HELD_FOR_APPROVAL",error="Hosted canonical writes are disabled pending explicit approval.")
            outcomes.append({"delivery_id":row["delivery_id"],"attempt_id":row["attempt_id"],"status":"HELD_FOR_APPROVAL"})
        return {"job_id":job_id,"status":"HELD_FOR_APPROVAL","deliveries":outcomes,"hosted_write":False}
    try:
        if storage is None:
            from .dispatch import storage as create_storage
            storage=create_storage()
        contract=inspect_hosted_contract(storage)
        if not contract["write_ready"]:
            for row,request in candidates:
                reason="hosted_owned_rpc_or_table_contract_unavailable"
                _record_attempt(row["delivery_id"],request["request_key"],"HOSTED_CONTRACT_BLOCKED",error=reason)
                outcomes.append({"delivery_id":row["delivery_id"],"attempt_id":row["attempt_id"],
                    "status":"HOSTED_CONTRACT_BLOCKED","reason":reason})
            return {"job_id":job_id,"status":"HOSTED_CONTRACT_BLOCKED","hosted_contract":contract,
                    "deliveries":outcomes,"hosted_write":False}
        from .global_lease import DatabaseExecutionLease
        from ..prediction.prediction_runner import record_round_request
        with DatabaseExecutionLease(storage):
            for row,request in candidates:
                attempt_row=None
                delivery_attempt_id=_record_attempt(row["delivery_id"],request["request_key"],"DELIVERING")
                try:
                    saved=record_round_request(storage,request)
                    remote_rows=storage.prediction_round_attempts(request_key=request["request_key"],limit=2)
                    slots=storage.prediction_round_slots(trade_from=request["slot"]["trade_date"],
                        trade_to=request["slot"]["trade_date"],symbol=request["slot"]["symbol"],
                        task=request["slot"]["task"],round_name=request["slot"]["round"],limit=2)
                    if len(remote_rows)!=1 or not _full_readback_matches(request,remote_rows[0],slots):
                        raise StorageError("canonical_readback_payload_mismatch")
                    attempt_row=remote_rows[0]
                    _record_attempt(row["delivery_id"],request["request_key"],"DELIVERED",remote=attempt_row,
                                    attempt_id=delivery_attempt_id)
                    outcomes.append({"delivery_id":row["delivery_id"],"attempt_id":row["attempt_id"],
                        "status":"DELIVERED","remote_attempt_id":attempt_row.get("attempt_id"),
                        "remote_created_at":attempt_row.get("created_at"),"verified_live_eligible":True})
                except Exception as error:
                    reason=f"{type(error).__name__}: {str(error)[:400]}"
                    _record_attempt(row["delivery_id"],request["request_key"],"DELIVERY_FAILED",error=reason,
                                    attempt_id=delivery_attempt_id)
                    outcomes.append({"delivery_id":row["delivery_id"],"attempt_id":row["attempt_id"],
                        "status":"DELIVERY_FAILED","reason":reason})
    except Exception as error:
        reason=f"{type(error).__name__}: {str(error)[:400]}"
        for row,request in candidates:
            _record_attempt(row["delivery_id"],request["request_key"],"DELIVERY_FAILED",error=reason)
            outcomes.append({"delivery_id":row["delivery_id"],"attempt_id":row["attempt_id"],"status":"DELIVERY_FAILED","reason":reason})
    statuses={item["status"] for item in outcomes}
    final="DELIVERED" if statuses=={"DELIVERED"} else "PARTIAL" if "DELIVERED" in statuses else "DELIVERY_FAILED"
    return {"job_id":job_id,"status":final,"deliveries":outcomes,"hosted_write":True}
