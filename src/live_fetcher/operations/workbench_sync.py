"""Durable, idempotent mirror of local prediction history to Supabase."""
from __future__ import annotations

from datetime import date
import hashlib
import json
import os
from uuid import UUID, uuid5

from . import workbench
from ..market_data.supabase_storage import StorageError
from .. import LOCAL_PI_CHART_SYMBOLS

_SYNC_NAMESPACE = UUID("96c1c5c1-3fee-47cf-8c0d-6438538fd13c")
_MARKET_SYMBOLS = LOCAL_PI_CHART_SYMBOLS


def _local_market_bars(start: str, through: str):
    if workbench._psql("select to_regclass('public.mt5_batch_e_bars')") in {"", "null"}:
        return []
    raw = workbench._psql(
        "with latest as (select distinct on (symbol,interval,case when interval='1d' "
        "then trade_date::text else timestamp::text end) * from public.mt5_batch_e_bars "
        "where source='pi_securities_mt5' "
        f"and symbol in ({','.join(repr(s) for s in _MARKET_SYMBOLS)}) "
        f"and interval in ('1m','1d') and trade_date between '{start}' and '{through}' "
        "and not is_imputed and is_complete "
        "order by symbol,interval,case when interval='1d' then trade_date::text else timestamp::text end,"
        "received_at desc,recorded_at desc,dataset_id desc), bounded as ("
        "select *,row_number() over(partition by symbol,interval order by timestamp desc) as rn from latest) "
        "select coalesce(json_agg(json_build_object('dataset_id',dataset_id,'source',source,"
        "'symbol',symbol,'interval',interval,'timestamp',timestamp,'bar_end',bar_end,'trade_date',trade_date,"
        "'open',open,'high',high,'low',low,'close',close,'volume',volume,'tick_volume',tick_volume,"
        "'spread',spread,'session',session,'is_imputed',is_imputed,'is_complete',is_complete,"
        "'origin_timestamp',origin_timestamp,'raw_file',raw_file,'raw_sha256',raw_sha256,"
        "'source_row_number',source_row_number,'source_timezone',source_timezone,"
        "'timezone_verified',timezone_verified,'received_at',received_at,'recorded_at',recorded_at) "
        "order by symbol,interval,timestamp), '[]'::json) from bounded where rn<=500")
    return json.loads(raw) if raw else []


def _canonical(value):
    return json.dumps(value, separators=(",", ":"), sort_keys=True, allow_nan=False)


def _local_baseline_evidence(start: str, through: str) -> list[dict]:
    """Return append-only retrospective anchors as a separate sync payload section."""
    if workbench._psql("select to_regclass('public.workbench_baseline_evidence')") in {"", "null"}:
        return []
    raw = workbench._psql(
        "select json_build_object('baseline_evidence_id',baseline_evidence_id,'attempt_id',attempt_id,"
        "'contract_version',contract_version,'trade_date',trade_date,'round',round,'task',task,'symbol',symbol,"
        "'baseline_id',baseline_id,'baseline_version',baseline_version,'revision_no',revision_no,"
        "'baseline_value',baseline_value,'evidence_status',evidence_status,'derivation_version',derivation_version,"
        "'anchor_source',anchor_source,'source_record_id',source_record_id,'source_hash',source_hash,"
        "'anchor_trade_date',anchor_trade_date,'anchor_event_at',anchor_event_at,"
        "'anchor_event_time_rule',anchor_event_time_rule,'source_received_at',source_received_at,"
        "'model_event_cutoff_at',model_event_cutoff_at,'model_receipt_cutoff_at',model_receipt_cutoff_at,"
        "'reason',reason,'details',details,'created_at',created_at) "
        f"from public.workbench_baseline_evidence where trade_date between '{start}' and '{through}' "
        "order by trade_date,round,symbol,attempt_id,revision_no,created_at")
    return [json.loads(line) for line in raw.splitlines() if line]


def _hosted_storage():
    url=os.environ.get("CN340_HOSTED_SUPABASE_URL","")
    key=os.environ.get("CN340_HOSTED_SUPABASE_SERVICE_ROLE_KEY","")
    env_path=workbench._ROOT/".env"
    if (not url or not key) and env_path.exists():
        if env_path.stat().st_mode & 0o077:
            raise StorageError(".env must have mode 0600")
        from dotenv import dotenv_values
        values=dotenv_values(env_path)
        url=url or values.get("CN340_HOSTED_SUPABASE_URL","")
        key=key or values.get("CN340_HOSTED_SUPABASE_SERVICE_ROLE_KEY","")
    if not url or not key:
        raise StorageError("explicit Hosted sync credentials are required")
    from urllib.parse import urlparse
    from ..prediction.source_policy import load_source_policy
    expected=load_source_policy().get("supabase_project_ref")
    if not expected or urlparse(url).hostname != expected + ".supabase.co":
        raise StorageError("Hosted sync project does not match source policy")
    from ..market_data.supabase_storage import SupabaseStorage
    return SupabaseStorage(url,key)


def prepare(day):
    parsed = date.fromisoformat(day)
    if parsed.isoformat() != day:
        raise ValueError("invalid sync date")
    workbench.ensure_schema()
    raw = workbench._psql(
        "select json_build_object('runs',coalesce((select json_agg(json_build_object('run_id',run_id,"
        "'trade_date',trade_date,'round',round,'mode',mode,'created_at',created_at,"
        "'tasks',tasks,'symbols',symbols) order by created_at,run_id) "
        f"from public.workbench_runs where trade_date='{day}'),'[]'::json),"
        "'attempts',coalesce((select json_agg(json_build_object('attempt_id',attempt_id,'run_id',run_id,"
        "'slot',slot,'status',status,'result',result,'created_at',created_at) order by created_at,attempt_id) "
        f"from public.workbench_attempts where slot->>'trade_date'='{day}'),'[]'::json),"
        "'selection_events',coalesce((select json_agg(json_build_object('selection_event_id',selection_event_id,"
        "'trade_date',trade_date,'round',round,'task',task,'symbol',symbol,'revision_no',revision_no,"
        "'attempt_id',attempt_id,'selected_at',selected_at,'recorded_at',coalesce(recorded_at,selected_at),"
        "'candidate_at',candidate_at,'candidate_time_source',candidate_time_source) "
        "order by coalesce(recorded_at,selected_at),revision_no) "
        f"from public.workbench_candidate_selection_events where trade_date='{day}'),'[]'::json),"
        "'outcomes',coalesce((select json_agg(json_build_object('outcome_id',outcome_id,"
        "'resolution_key',resolution_key,'contract_version',contract_version,'trade_date',trade_date,"
        "'round',round,'task',task,'symbol',symbol,'target_definition_id',target_definition_id,"
        "'status',status,'reason',reason,'outcome',outcome,'created_at',created_at) "
        "order by created_at,outcome_id) "
        f"from public.workbench_outcomes where trade_date='{day}'),'[]'::json),"
        f"'market_bars','{workbench._sql(_canonical(_local_market_bars(day, day)))}'::json)")
    if not raw:
        raise RuntimeError("local sync snapshot is empty")
    payload = json.loads(raw)
    payload["baseline_evidence"] = _local_baseline_evidence(day, day)
    if not payload["runs"]:
        raise ValueError("no local prediction runs for this date")
    modes = {run["mode"] for run in payload["runs"]}
    source_mode = next(iter(modes)) if len(modes) == 1 else "MIXED"
    canonical = _canonical(payload)
    digest = hashlib.sha256(canonical.encode()).hexdigest()
    sync_id = str(uuid5(_SYNC_NAMESPACE, f"{day}:{digest}"))
    envelope = {"sync_id": sync_id, "trade_date": day, "source_mode": source_mode,
                "payload": payload, "payload_sha256": digest}
    encoded = _canonical(payload).replace("'", "''")
    workbench._psql(
        "insert into public.workbench_sync_outbox(sync_id,trade_date,source_mode,payload,payload_sha256) "
        f"values('{sync_id}','{day}','{source_mode}','{encoded}'::jsonb,'{digest}') on conflict(sync_id) do nothing")
    stored = workbench._psql(f"select json_build_object('payload',payload,'payload_sha256',payload_sha256,'source_mode',source_mode,'status',status,'server_received_at',server_received_at) from public.workbench_sync_outbox where sync_id='{sync_id}'")
    observed = json.loads(stored) if stored else None
    expected={"payload":payload,"payload_sha256":digest,"source_mode":source_mode}
    if not observed or any(observed.get(key)!=value for key,value in expected.items()):
        raise RuntimeError("local sync outbox exact readback mismatch")
    return {**envelope, "status": observed["status"], "server_received_at":observed["server_received_at"]}


def prepare_review_range(from_day: str, through_day: str):
    """Read a bounded, consistent Local review snapshot without creating an outbox row."""
    start, end = date.fromisoformat(from_day), date.fromisoformat(through_day)
    if start.isoformat() != from_day or end.isoformat() != through_day or start > end:
        raise ValueError("invalid review date range")
    if (end - start).days > 366:
        raise ValueError("review range is limited to 367 calendar days")
    raw = workbench._psql(
        "select json_build_object("
        "'runs',coalesce((select json_agg(json_build_object('run_id',run_id,'trade_date',trade_date,"
        "'round',round,'mode',mode,'created_at',created_at,'finished_at',finished_at) order by created_at,run_id) "
        f"from public.workbench_runs where trade_date between '{from_day}' and '{through_day}'),'[]'::json),"
        "'attempts',coalesce((select json_agg(json_build_object('attempt_id',attempt_id,'run_id',run_id,"
        "'slot',slot,'status',status,'result',result,'created_at',created_at) order by created_at,attempt_id) "
        f"from public.workbench_attempts where slot->>'trade_date' between '{from_day}' and '{through_day}'),'[]'::json),"
        "'selection_events',coalesce((select json_agg(json_build_object('selection_event_id',selection_event_id,"
        "'trade_date',trade_date,'round',round,'task',task,'symbol',symbol,'revision_no',revision_no,"
        "'attempt_id',attempt_id,'selected_at',selected_at,'recorded_at',coalesce(recorded_at,selected_at),"
        "'candidate_at',candidate_at,'candidate_time_source',candidate_time_source) "
        "order by trade_date,round,task,symbol,revision_no) "
        f"from public.workbench_candidate_selection_events where trade_date between '{from_day}' and '{through_day}'),'[]'::json),"
        "'outcomes',coalesce((select json_agg(json_build_object('outcome_id',outcome_id,'resolution_key',resolution_key,"
        "'contract_version',contract_version,'trade_date',trade_date,'round',round,'task',task,'symbol',symbol,"
        "'target_definition_id',target_definition_id,'status',status,'reason',reason,'outcome',outcome,'created_at',created_at) "
        "order by created_at,outcome_id) "
        f"from public.workbench_outcomes where trade_date between '{from_day}' and '{through_day}'),'[]'::json),"
        f"'market_bars','{workbench._sql(_canonical(_local_market_bars(from_day, through_day)))}'::json)")
    if not raw:
        raise RuntimeError("local review snapshot read failed")
    payload = json.loads(raw)
    payload["baseline_evidence"] = _local_baseline_evidence(from_day, through_day)
    # Reuse the exact Local evaluator and formulas; this is a pure projection.
    from . import workbench_evaluation
    dashboard = workbench_evaluation.summarize_payload(payload)
    return {"range": {"from": from_day, "to": through_day}, "payload": payload, "dashboard": dashboard}


def read(day=None):
    # Schema is initialized during backend startup and write preparation; dashboard
    # polling must remain select-only and must never run DDL.
    where = f" where trade_date='{date.fromisoformat(day).isoformat()}'" if day else ""
    rows = workbench._psql(
        "select json_build_object('sync_id',sync_id,'trade_date',trade_date,'source_mode',source_mode,"
        "'status',status,'payload_sha256',payload_sha256,'attempt_count',attempt_count,"
        "'last_attempt_at',last_attempt_at,'server_received_at',server_received_at,'last_error',last_error) "
        "from public.workbench_sync_outbox" + where + " order by created_at desc limit 100")
    return [json.loads(line) for line in rows.splitlines() if line]


def dispatch(sync_id, storage=None):
    try:
        sync_id = str(UUID(sync_id))
    except (ValueError, TypeError, AttributeError) as error:
        raise ValueError("invalid sync id") from error
    row = workbench._psql(
        "select json_build_object('sync_id',sync_id,'trade_date',trade_date,'source_mode',source_mode,"
        "'payload',payload,'payload_sha256',payload_sha256) from public.workbench_sync_outbox "
        f"where sync_id='{sync_id}'")
    if not row:
        raise ValueError("sync envelope not found")
    envelope = json.loads(row)
    canonical = _canonical(envelope["payload"])
    digest = hashlib.sha256(canonical.encode()).hexdigest()
    if digest != envelope["payload_sha256"]:
        raise StorageError("local sync payload hash mismatch")
    workbench._psql("update public.workbench_sync_outbox set status='SENDING',attempt_count=attempt_count+1,"
                    f"last_attempt_at=clock_timestamp(),last_error=null where sync_id='{sync_id}'")
    try:
        if storage is None:
            storage=_hosted_storage()
        receipt = storage.sync_local_first_envelope(envelope)
        if (receipt.get("sync_id") != sync_id or receipt.get("payload_sha256") != digest
                or receipt.get("payload") != envelope["payload"]
                or not isinstance(receipt.get("server_received_at"), str)):
            raise StorageError("Supabase Local-First readback mismatch")
        received = workbench._sql(receipt.get("server_received_at", ""))
        workbench._psql("update public.workbench_sync_outbox set status='DELIVERED',"
                        f"server_received_at='{received}'::timestamptz where sync_id='{sync_id}'")
        return {"sync_id": sync_id, "status": "DELIVERED", "payload_sha256": digest,
                "server_received_at": receipt["server_received_at"]}
    except Exception as error:
        reason = f"{type(error).__name__}: {str(error)[:400]}"
        workbench._psql("update public.workbench_sync_outbox set status='FAILED',"
                        f"last_error='{workbench._sql(reason)}' where sync_id='{sync_id}'")
        raise


def sync_date(day, storage=None):
    envelope = prepare(day)
    if os.environ.get("CN340_LOCAL_FIRST_SYNC_ENABLED") != "YES":
        status="ALREADY_SYNCED" if envelope["status"]=="DELIVERED" else "PENDING_APPROVAL"
        return {"sync_id": envelope["sync_id"], "status": status,
                "payload_sha256": envelope["payload_sha256"], "hosted_write": False}
    return {**dispatch(envelope["sync_id"], storage), "hosted_write": True}
