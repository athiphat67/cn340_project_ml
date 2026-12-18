"""Local-only durable experimental workbench jobs."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
import json
import os
from pathlib import Path
import subprocess
import tempfile
import threading
import time
import csv
from io import StringIO
import hashlib
from threading import Lock
from uuid import UUID, uuid4
from uuid import uuid5
from zoneinfo import ZoneInfo
from ..prediction.prediction_schedule import THAI, load_local_first_policy, load_round_policy, round_slots_for_date

from . import local_data

_ROOT = Path(__file__).resolve().parents[3]
_PYTHON = Path(os.environ.get("CN340_PYTHON") or _ROOT / ".venv/bin/python")
_DB = local_data.DB
_POOL = ThreadPoolExecutor(max_workers=1, thread_name_prefix="workbench")
_LOCK = Lock()
_ACTIVE = set()
_SCHEDULED = set()
_PREVIEW_CACHE = {}
_PREVIEW_CACHE_LOCK = Lock()
_PREVIEW_TTL_SECONDS = 3600


class LiveExecutionBlocked(RuntimeError):
    """A LIVE one-click request cannot pass the current contract or approval gate."""


def _project_python():
    if not _PYTHON.is_file():
        raise RuntimeError('project Python 3.11 environment is missing at ' + str(_PYTHON))
    return str(_PYTHON)


def _psql_command() -> list[str]:
    """psql over TCP when CN340_WORKBENCH_PG_DSN is set (Docker compose), else docker exec.

    Both paths accept only a loopback host or a service name listed in
    CN340_LOCAL_DB_HOSTS, which prevents hosted/production writes.
    """
    def local_only(url):
        try:
            local_data.pipeline.ensure_isolated_database(url)
        except ValueError:
            raise RuntimeError("workbench writes require the approved local database") from None
    local_only(os.environ.get("CN340_LOCAL_SUPABASE_URL", local_data.LOCAL_URL))
    options = ["-v", "ON_ERROR_STOP=1", "-At"]
    dsn = os.environ.get("CN340_WORKBENCH_PG_DSN")
    if dsn:
        if not dsn.startswith(("postgresql://", "postgres://")):
            raise RuntimeError("CN340_WORKBENCH_PG_DSN must be a postgresql:// URL")
        local_only(dsn)
        return ["psql", dsn, *options]  # password via PGPASSWORD, never in the DSN
    return ["docker", "exec", "-i", _DB, "psql", "-U", "postgres", "-d", "postgres", *options]


def _psql(sql: str) -> str:
    result = subprocess.run(_psql_command(), input=sql, text=True, capture_output=True, timeout=30)
    if result.returncode:
        raise RuntimeError("local workbench database operation failed: " + result.stderr[-500:])
    return result.stdout.strip()


def ensure_schema():
    _psql("""create table if not exists public.workbench_runs(
        run_id uuid primary key, trade_date date not null, round text not null,
        mode text not null check(mode in ('PREVIEW','HISTORICAL_REPLAY')),
        status text not null, created_at timestamptz not null default clock_timestamp(),
        finished_at timestamptz, error text);
      alter table public.workbench_runs drop constraint if exists workbench_runs_mode_check;
      do $$ begin
        if not exists (select 1 from pg_constraint where conrelid='public.workbench_runs'::regclass
                       and conname='workbench_runs_mode_wb5_check') then
          alter table public.workbench_runs add constraint workbench_runs_mode_wb5_check
            check(mode in ('PREVIEW','HISTORICAL_REPLAY','LIVE'));
        end if;
      end $$;
      create table if not exists public.workbench_attempts(
        attempt_id uuid primary key, run_id uuid not null references public.workbench_runs(run_id),
        slot jsonb not null, status text not null, result jsonb not null,
        created_at timestamptz not null default clock_timestamp());
      create index if not exists workbench_attempts_run_idx on public.workbench_attempts(run_id,created_at);
      create unique index if not exists workbench_attempts_slot_uq on public.workbench_attempts
        (run_id,(slot->>'round'),(slot->>'task'),(slot->>'symbol'));
      create table if not exists public.workbench_candidate_selection_events(
        selection_event_id uuid primary key, trade_date date not null,
        round text not null check(round in ('morning','afternoon')),
        task text not null check(task in ('task2','task3')),
        symbol text not null check(symbol in ('ADVANC','KBANK')),
        revision_no integer not null check(revision_no > 0),
        attempt_id uuid not null references public.workbench_attempts(attempt_id),
        selected_at timestamptz not null default clock_timestamp(),
        unique(trade_date,round,task,symbol,revision_no));
      alter table public.workbench_candidate_selection_events add column if not exists candidate_at timestamptz;
      alter table public.workbench_candidate_selection_events add column if not exists candidate_time_source text;
      alter table public.workbench_candidate_selection_events add column if not exists recorded_at timestamptz default clock_timestamp();
      alter table public.workbench_candidate_selection_events add column if not exists selected_by text;
      update public.workbench_candidate_selection_events e set recorded_at=coalesce(e.recorded_at,e.selected_at),
        candidate_at=coalesce(e.candidate_at,nullif(a.result->>'prediction_output_at','')::timestamptz,
          nullif(a.result->>'attempt_finished_at','')::timestamptz,
          nullif(a.result->>'execution_finished_at','')::timestamptz),
        candidate_time_source=coalesce(e.candidate_time_source,
          case when a.result ? 'prediction_output_at' then coalesce(a.result->>'prediction_time_source','prediction_output_at')
            when a.result ? 'attempt_finished_at' then 'attempt_finished_at'
            when a.result ? 'execution_finished_at' then 'execution_finished_at'
            else 'output_time_unavailable' end)
        from public.workbench_attempts a where e.attempt_id=a.attempt_id
          and (e.recorded_at is null or e.candidate_time_source is null);
      update public.workbench_candidate_selection_events set recorded_at=selected_at where recorded_at is null;
      create index if not exists workbench_candidate_selection_current_idx
        on public.workbench_candidate_selection_events(trade_date,round,task,symbol,revision_no desc);
      alter table public.workbench_runs add column if not exists tasks jsonb not null default '["task2","task3"]'::jsonb;
      alter table public.workbench_runs add column if not exists symbols jsonb not null default '["ADVANC","KBANK"]'::jsonb;
      alter table public.workbench_runs add column if not exists cancel_requested_at timestamptz;
      alter table public.workbench_runs add column if not exists recovery_note text;
      alter table public.workbench_runs add column if not exists started_at timestamptz;
      create table if not exists public.workbench_data_jobs(
        job_id uuid primary key, trade_date date not null, round text not null, mode text not null,
        tasks jsonb not null, symbols jsonb not null, sources jsonb not null,
        status text not null, progress jsonb not null default '{}'::jsonb,
        created_at timestamptz not null default clock_timestamp(), finished_at timestamptz, error text,
        cancel_requested_at timestamptz, recovery_note text);
      alter table public.workbench_data_jobs add column if not exists cancel_requested_at timestamptz;
      alter table public.workbench_data_jobs add column if not exists recovery_note text;
      create table if not exists public.workbench_yahoo_daily(
        symbol text not null, trade_date date not null, open double precision not null,
        high double precision not null, low double precision not null, close double precision not null,
        volume double precision, source text not null, retrieved_at timestamptz not null,
        file_sha256 text not null, primary key(symbol,trade_date,retrieved_at));
      create table if not exists public.workbench_one_click_jobs(
        job_id uuid primary key, trade_date date not null, round text not null,
        mode text not null check(mode in ('PREVIEW','HISTORICAL_REPLAY')),
        tasks jsonb not null, symbols jsonb not null, sources jsonb not null,
        fetch_job_id uuid not null, run_id uuid not null, status text not null,
        stage text not null, progress jsonb not null default '{}'::jsonb, cancel_requested_at timestamptz,
        created_at timestamptz not null default clock_timestamp(), finished_at timestamptz, error text);
      alter table public.workbench_one_click_jobs drop constraint if exists workbench_one_click_jobs_mode_check;
      do $$ begin
        if not exists (select 1 from pg_constraint where conrelid='public.workbench_one_click_jobs'::regclass
                       and conname='workbench_one_click_mode_wb5_check') then
          alter table public.workbench_one_click_jobs add constraint workbench_one_click_mode_wb5_check
            check(mode in ('PREVIEW','HISTORICAL_REPLAY','LIVE'));
        end if;
      end $$;
      create table if not exists public.workbench_delivery_outbox(
        delivery_id uuid primary key, attempt_id uuid not null unique references public.workbench_attempts(attempt_id),
        run_id uuid not null references public.workbench_runs(run_id), status text not null,
        payload jsonb not null, payload_sha256 text not null, created_at timestamptz not null default clock_timestamp());
      alter table public.workbench_delivery_outbox add column if not exists request_key uuid;
      alter table public.workbench_delivery_outbox add column if not exists canonical_request jsonb;
      alter table public.workbench_delivery_outbox add column if not exists source_mode text not null default 'EXPERIMENTAL';
      alter table public.workbench_delivery_outbox add column if not exists attempt_count integer not null default 0;
      alter table public.workbench_delivery_outbox add column if not exists last_attempt_at timestamptz;
      alter table public.workbench_delivery_outbox add column if not exists last_error text;
      alter table public.workbench_delivery_outbox add column if not exists remote_created_at timestamptz;
      create table if not exists public.workbench_delivery_attempts(
        delivery_attempt_id uuid primary key, delivery_id uuid not null references public.workbench_delivery_outbox(delivery_id),
        request_key uuid, status text not null, started_at timestamptz not null default clock_timestamp(),
        finished_at timestamptz, error text, remote_attempt_id uuid, remote_created_at timestamptz,
        readback jsonb);
      create index if not exists workbench_delivery_attempts_history_idx
        on public.workbench_delivery_attempts(delivery_id,started_at desc);
      create table if not exists public.workbench_delivery_mock(
        delivery_id uuid primary key references public.workbench_delivery_outbox(delivery_id),
        payload jsonb not null, payload_sha256 text not null, readback_at timestamptz not null default clock_timestamp());
      create table if not exists public.workbench_sync_outbox(
        sync_id uuid primary key, trade_date date not null, source_mode text not null,
        payload jsonb not null, payload_sha256 text not null, status text not null default 'PENDING',
        attempt_count integer not null default 0, last_attempt_at timestamptz,
        server_received_at timestamptz, last_error text,
        created_at timestamptz not null default clock_timestamp());
      alter table public.workbench_one_click_jobs add column if not exists cancel_requested_at timestamptz;
      """)
    _psql("""create table if not exists public.workbench_baseline_evidence(
        baseline_evidence_id uuid primary key,
        attempt_id uuid not null references public.workbench_attempts(attempt_id),
        contract_version text not null, trade_date date not null,
        round text not null check(round in ('morning','afternoon')),
        task text not null check(task='task3'),
        symbol text not null check(symbol in ('ADVANC','KBANK')),
        baseline_id text not null, baseline_version text not null,
        revision_no integer not null check(revision_no > 0),
        baseline_value numeric,
        evidence_status text not null check(evidence_status in ('RECONSTRUCTED_RETROSPECTIVE','UNAVAILABLE')),
        derivation_version text not null,
        anchor_source text, source_record_id text, source_hash text,
        anchor_trade_date date, anchor_event_at timestamptz,
        anchor_event_time_rule text not null,
        source_received_at timestamptz,
        model_event_cutoff_at timestamptz, model_receipt_cutoff_at timestamptz,
        reason text, details jsonb not null default '{}'::jsonb,
        created_at timestamptz not null default clock_timestamp(),
        unique(attempt_id,baseline_id,derivation_version,revision_no),
        check(baseline_value is null or baseline_value > 0),
        check(source_hash is null or source_hash ~ '^[0-9a-f]{64}$'));
      create index if not exists workbench_baseline_evidence_slot_idx
        on public.workbench_baseline_evidence(trade_date,round,symbol,revision_no desc);
      """)


def _sql(value): return str(value).replace("'", "''")


def _submit(kind, entity_id, target, *args):
    key=(kind,entity_id)
    with _LOCK:
        if key in _SCHEDULED: return False
        _SCHEDULED.add(key)
    def tracked():
        with _LOCK: _ACTIVE.add(key)
        try: target(*args)
        finally:
            with _LOCK:
                _ACTIVE.discard(key)
                _SCHEDULED.discard(key)
    try: _POOL.submit(tracked)
    except Exception:
        with _LOCK: _SCHEDULED.discard(key)
        raise
    return True


def _cancel_requested(table, key, entity_id):
    return _psql(f"select (cancel_requested_at is not null)::text from public.{table} where {key}='{entity_id}'") == 'true'


def _claim(table, key, entity_id):
    """Atomically claim queued work so multiple backend processes cannot execute it."""
    return bool(_psql(f"update public.{table} set status='RUNNING' where {key}='{entity_id}' "
                      "and status='QUEUED' and cancel_requested_at is null returning " + key))


def local_yahoo_rows(symbols, start_date, end_date):
    # Read-only callers must not perform schema mutations.
    symbols_sql=','.join("'"+_sql(symbol)+"'" for symbol in symbols)
    output=_psql("select json_build_object('symbol',symbol,'trade_date',trade_date,'open',open,'high',high,'low',low,'close',close,'volume',volume,'source',source,'retrieved_at',retrieved_at,'file_sha256',file_sha256) from public.workbench_yahoo_daily where symbol in ("+symbols_sql+") and trade_date between '"+_sql(start_date)+"' and '"+_sql(end_date)+"' order by symbol,trade_date,retrieved_at")
    return [json.loads(line) for line in output.splitlines() if line]


def create_fetch(day, round_name, mode, tasks, symbols, sources, job_id=None):
    parsed=date.fromisoformat(day)
    if parsed.isoformat()!=day or round_name not in {'morning','afternoon','both'} or mode not in {'PREVIEW','HISTORICAL_REPLAY','LIVE'}: raise ValueError('invalid data preparation selection')
    if (not isinstance(tasks,list) or not tasks or not all(isinstance(item,str) for item in tasks)
            or len(tasks)!=len(set(tasks)) or set(tasks)-{'task2','task3'}): raise ValueError('invalid task selection')
    if (not isinstance(symbols,list) or not symbols or not all(isinstance(item,str) for item in symbols)
            or len(symbols)!=len(set(symbols)) or set(symbols)-{'ADVANC','KBANK'}): raise ValueError('invalid symbol selection')
    if (not isinstance(sources,list) or not sources or not all(isinstance(item,str) for item in sources)
            or len(sources)!=len(set(sources)) or set(sources)-{'pi_mt5','yahoo'}): raise ValueError('invalid data sources')
    try: job_id=str(UUID(job_id)) if job_id else str(uuid4())
    except (ValueError, TypeError, AttributeError) as error: raise ValueError('job_id must be a UUID') from error
    ensure_schema()
    payload=json.dumps({'pi_mt5':'QUEUED' if 'pi_mt5' in sources else 'NOT_SELECTED','yahoo':'QUEUED' if 'yahoo' in sources else 'NOT_SELECTED'})
    inserted=_psql("with inserted as (insert into public.workbench_data_jobs(job_id,trade_date,round,mode,tasks,symbols,sources,status,progress) values "+
        f"('{job_id}','{day}','{round_name}','{mode}','{json.dumps(tasks)}'::jsonb,'{json.dumps(symbols)}'::jsonb,'{json.dumps(sources)}'::jsonb,'QUEUED','{payload}'::jsonb) on conflict(job_id) do nothing returning job_id) "+
        "select 'NEW:QUEUED' from inserted union all select 'EXISTING:'||status from public.workbench_data_jobs "+
        f"where job_id='{job_id}' and not exists(select 1 from inserted)")
    if inserted.startswith('EXISTING:'):
        existing=_psql(f"select (trade_date='{day}' and round='{round_name}' and mode='{mode}' and tasks='{json.dumps(tasks)}'::jsonb and symbols='{json.dumps(symbols)}'::jsonb and sources='{json.dumps(sources)}'::jsonb)::text from public.workbench_data_jobs where job_id='{job_id}'")
        if existing != 'true': raise ValueError('job_id already belongs to a different fetch request')
        status=inserted.split(':',1)[1]
        if status in {'FAILED','PARTIAL','INTERRUPTED','CANCELLED'}:
            _psql(f"update public.workbench_data_jobs set status='QUEUED',finished_at=null,cancel_requested_at=null,recovery_note=concat_ws('; ',nullif(recovery_note,''),'Retry requested') where job_id='{job_id}'")
            _submit('fetch',job_id,_fetch_data,job_id,day,round_name,mode,tasks,symbols,sources)
            return {'job_id':job_id,'status':'QUEUED'}
        return {'job_id':job_id,'status':status}
    _submit('fetch',job_id,_fetch_data,job_id,day,round_name,mode,tasks,symbols,sources)
    return {'job_id':job_id,'status':'QUEUED'}


def create_one_click(day, round_name, mode='PREVIEW', tasks=None, symbols=None,
                     sources=None, job_id=None):
    """Queue one local Fetch → Readiness → Prediction flow under one durable ID."""
    parsed=date.fromisoformat(day)
    if parsed.isoformat()!=day or round_name not in {'morning','afternoon','both'} or mode not in {'PREVIEW','HISTORICAL_REPLAY','LIVE'}:
        raise ValueError('invalid one-click selection')
    tasks=['task2','task3'] if tasks is None else tasks
    symbols=['ADVANC','KBANK'] if symbols is None else symbols
    # Pi MT5 is opt-in since the demo account expired; stored history still serves the models.
    sources=['yahoo'] if sources is None else sources
    if not isinstance(tasks,list) or not tasks or len(tasks)!=len(set(tasks)) or set(tasks)-{'task2','task3'}:
        raise ValueError('invalid task selection')
    if not isinstance(symbols,list) or not symbols or len(symbols)!=len(set(symbols)) or set(symbols)-{'ADVANC','KBANK'}:
        raise ValueError('invalid symbol selection')
    if not isinstance(sources,list) or not sources or len(sources)!=len(set(sources)) or set(sources)-{'pi_mt5','yahoo'}:
        raise ValueError('invalid data sources')
    try: job_id=str(UUID(job_id)) if job_id else str(uuid4())
    except (ValueError,TypeError,AttributeError) as error: raise ValueError('job_id must be a UUID') from error
    ensure_schema();fetch_id=str(uuid4());run_id=str(uuid4())
    request={'trade_date':day,'round':round_name,'mode':mode,'tasks':tasks,'symbols':symbols,'sources':sources}
    encoded=json.dumps(request,separators=(',',':'))
    inserted=_psql("with inserted as (insert into public.workbench_one_click_jobs(job_id,trade_date,round,mode,tasks,symbols,sources,fetch_job_id,run_id,status,stage,progress) values "+
        f"('{job_id}','{day}','{round_name}','{mode}','{json.dumps(tasks)}'::jsonb,'{json.dumps(symbols)}'::jsonb,'{json.dumps(sources)}'::jsonb,'{fetch_id}','{run_id}','QUEUED','QUEUED','{{}}'::jsonb) on conflict(job_id) do nothing returning job_id) "+
        "select 'NEW' from inserted union all select 'EXISTING' from public.workbench_one_click_jobs "+
        f"where job_id='{job_id}' and not exists(select 1 from inserted)")
    if inserted=='EXISTING':
        stored=_psql(f"select json_build_object('trade_date',trade_date,'round',round,'mode',mode,'tasks',tasks,'symbols',symbols,'sources',sources,'status',status) from public.workbench_one_click_jobs where job_id='{job_id}'")
        existing=json.loads(stored)
        if any(existing[key]!=request[key] for key in request):
            raise ValueError('job_id already belongs to a different one-click request')
        if existing['status'] in {'FAILED','PARTIAL','INTERRUPTED','BLOCKED','LIVE_PARTIAL','AWAITING_APPROVAL'}:
            _psql(f"update public.workbench_one_click_jobs set status='QUEUED',stage='QUEUED',finished_at=null,error=null where job_id='{job_id}'")
            _submit('one-click',job_id,_run_one_click,job_id)
        return {'job_id':job_id,'status':existing['status']}
    _submit('one-click',job_id,_run_one_click,job_id)
    return {'job_id':job_id,'status':'QUEUED'}


def _update_one_click(job_id, stage, status=None, detail=None, error=None):
    progress=json.dumps(detail or {},separators=(',',':')).replace("'","''")
    terminal=status in {'COMPLETE','PARTIAL','LOCAL_COMPLETE','LOCAL_PARTIAL','LIVE_COMPLETE','LIVE_PARTIAL','AWAITING_APPROVAL','FAILED','BLOCKED','CANCELLED'}
    _psql(f"update public.workbench_one_click_jobs set stage='{_sql(stage)}',progress='{progress}'::jsonb"+
          (f",status='{status}'" if status else '')+
          (",finished_at=clock_timestamp()" if terminal else '')+
          (f",error='{_sql(error)}'" if error else '')+f" where job_id='{job_id}'")


def _queue_local_deliveries(run_id):
    """Retain evidence for the disabled hosted-delivery step; never send it."""
    rows=_psql("select json_build_object('run_id',r.run_id,'trade_date',r.trade_date,'mode',r.mode,'attempt_id',a.attempt_id,'slot',a.slot,'status',a.status,'result',a.result) from public.workbench_runs r join public.workbench_attempts a on a.run_id=r.run_id where r.run_id='"+_sql(run_id)+"' order by a.created_at")
    attempts=[json.loads(line) for line in rows.splitlines() if line]
    if not attempts: raise RuntimeError('prediction run missing from local readback')
    queued=0
    for attempt in attempts:
        result=attempt.get('result') or {};slot=attempt.get('slot') or {}
        payload={'run_id':run_id,'attempt_id':attempt['attempt_id'],'trade_date':attempt['trade_date'],
            'round':slot.get('round'),'task':slot.get('task'),'symbol':slot.get('symbol'),
            'mode':attempt['mode'],'inference_status':attempt.get('status'),
            'readiness':result.get('readiness') or result.get('input_quality'),
            'release_id':result.get('release_id'),'snapshot_id':result.get('snapshot_id'),
            'output':result.get('output'),'source_provenance':result.get('source_provenance'),
            'warnings':[result.get('warning'),result.get('reason')],
            'verified_live_eligible':False,'hosted_write_status':'NOT_SENT_REQUIRES_SEPARATE_APPROVAL'}
        raw=json.dumps(payload,separators=(',',':'),sort_keys=True,allow_nan=False)
        digest=hashlib.sha256(raw.encode()).hexdigest();delivery_id=str(uuid4())
        _psql("insert into public.workbench_delivery_outbox(delivery_id,attempt_id,run_id,status,payload,payload_sha256) values "+
              f"('{delivery_id}','{attempt['attempt_id']}','{run_id}','EXPERIMENTAL_HELD','{_sql(raw)}'::jsonb,'{digest}') on conflict(attempt_id) do nothing")
        queued+=1
    return queued


def _wait_one_click_until(job_id, target, stage):
    from datetime import datetime
    thai = ZoneInfo('Asia/Bangkok')
    last_update = 0.0
    while True:
        now = datetime.now(thai)
        if now >= target:
            return True
        if _cancel_requested('workbench_one_click_jobs', 'job_id', job_id):
            _update_one_click(job_id, 'CANCELLED', 'CANCELLED', {'stage': stage})
            return False
        remaining = max(1, int((target - now).total_seconds()))
        if time.monotonic() - last_update >= 15:
            _update_one_click(job_id, stage, 'RUNNING', {
                'waiting_until': target.isoformat(), 'remaining_seconds': remaining,
                'verified_live_eligible': False})
            last_update = time.monotonic()
        time.sleep(min(5, remaining))


def _live_delivery_evidence(day, round_name, row, outbox, storage):
    """Read the exact acknowledged LIVE envelope and verify Hosted attempt + slot."""
    from ..prediction.prediction_schedule import load_round_policy, round_slots_for_date
    from .workbench_delivery import _full_readback_matches

    identity = (row.get('contract_version'), day, row.get('symbol'), row.get('task'), round_name)
    try:
        confirmed = outbox.latest_confirmed(identity)
    except Exception:
        return None, None, 'OUTBOX_READ_FAILED', None
    if confirmed is None:
        try:
            pending = outbox.get_pending(identity)
        except Exception:
            pending = None
        candidate = row.get('canonical_request')
        if pending and pending.get('attempt_id') == row.get('attempt_id'):
            candidate = pending
        if candidate and candidate.get('attempt_id') == row.get('attempt_id'):
            return candidate, None, 'HELD_FOR_APPROVAL', None
        return None, None, 'NO_CONFIRMED_OUTBOX_REQUEST', None
    request, evidence = confirmed
    if request.get('attempt_id') != row.get('attempt_id') or request.get('request_key') != row.get('request_key'):
        return request, None, 'OUTBOX_IDENTITY_MISMATCH', None
    if storage is None:
        return request, None, 'READBACK_FAILED', evidence
    try:
        attempts = storage.prediction_round_attempts(request_key=request['request_key'], limit=2)
        slots = storage.prediction_round_slots(trade_from=day, trade_to=day, symbol=row['symbol'],
            task=row['task'], round_name=round_name, limit=2)
    except Exception:
        return request, None, 'READBACK_FAILED', evidence
    if len(attempts) != 1 or not _full_readback_matches(request, attempts[0], slots):
        return request, attempts[0] if attempts else None, 'READBACK_MISMATCH', evidence
    return request, attempts[0], 'DELIVERED', evidence


def _save_live_results(run_id, day, round_name, rows):
    from ..prediction.durable_outbox import DurablePredictionOutbox, configured_outbox_path
    from .dispatch import storage as external_storage

    outbox = DurablePredictionOutbox(configured_outbox_path())
    try:
        hosted = external_storage()
    except Exception:
        hosted = None
    saved = []
    slot_fields = ('contract_version','trade_date','symbol','task','round','target_definition_id',
                   'calendar_version','release_state','release_id','input_state','execution_status',
                   'execution_mode','issued_at','created_at')
    for row in rows:
        slot = {key: row.get(key) for key in slot_fields if key in row}
        attempt_id = row.get('attempt_id') or str(uuid5(UUID(run_id), '/'.join(
            str(row.get(key, '')) for key in ('round','task','symbol'))))
        request, remote, delivery_status, evidence = _live_delivery_evidence(day, round_name, row, outbox, hosted)
        row['hosted_delivery'] = delivery_status
        row['hosted_readback'] = ({'attempt_id':remote.get('attempt_id'), 'created_at':remote.get('created_at'),
                                   'revision_no':remote.get('revision_no')} if remote else None)
        row['verified_live_eligible'] = bool(delivery_status == 'DELIVERED'
            and row.get('real_model_accuracy_eligible') is True)
        result = json.dumps(row, separators=(',',':'), allow_nan=False).replace("'", "''")
        slot_json = json.dumps(slot, separators=(',',':'), allow_nan=False).replace("'", "''")
        status = 'PASS' if row.get('execution_status') == 'SUCCEEDED' else 'BLOCKED'
        _psql("insert into public.workbench_attempts(attempt_id,run_id,slot,status,result) values " +
              f"('{attempt_id}','{run_id}','{slot_json}'::jsonb,'{status}','{result}'::jsonb) on conflict do nothing")
        saved.append(attempt_id)
        if delivery_status == 'DELIVERED' and request and remote:
            delivery_id = str(uuid5(UUID(attempt_id), 'cn340-canonical-delivery'))
            payload = json.dumps({'run_id':run_id,'attempt_id':attempt_id,'trade_date':day,
                'round':round_name,'task':row.get('task'),'symbol':row.get('symbol'),
                'source_mode':'LIVE','canonical_request':request,'readback':remote},
                separators=(',',':'),sort_keys=True,allow_nan=False).replace("'", "''")
            request_key = _sql(request['request_key'])
            digest = hashlib.sha256(payload.encode()).hexdigest()
            _psql("insert into public.workbench_delivery_outbox(delivery_id,attempt_id,run_id,status,payload,payload_sha256,"
                "request_key,canonical_request,source_mode,attempt_count,last_attempt_at,remote_created_at) values " +
                f"('{delivery_id}','{attempt_id}','{run_id}','DELIVERED','{payload}'::jsonb,'{digest}',"
                f"'{request_key}','{_sql(json.dumps(request,separators=(',',':'),sort_keys=True))}'::jsonb,'LIVE',1,"
                f"clock_timestamp(),'{_sql(remote['created_at'])}') on conflict(attempt_id) do nothing")
            delivery_attempt_id = str(uuid5(UUID(delivery_id), 'initial-hosted-readback'))
            readback = json.dumps(remote,separators=(',',':'),sort_keys=True).replace("'", "''")
            _psql("insert into public.workbench_delivery_attempts(delivery_attempt_id,delivery_id,request_key,status,"
                "started_at,finished_at,remote_attempt_id,remote_created_at,readback) values " +
                f"('{delivery_attempt_id}','{delivery_id}','{request_key}','DELIVERED',clock_timestamp(),"
                f"clock_timestamp(),'{_sql(remote['attempt_id'])}','{_sql(remote['created_at'])}','{readback}'::jsonb) "
                "on conflict(delivery_attempt_id) do nothing")
        else:
            delivery_id = str(uuid5(UUID(attempt_id), 'cn340-canonical-delivery'))
            request_key = "null" if not row.get('request_key') else f"'{_sql(row['request_key'])}'"
            reason = delivery_status if delivery_status else 'NO_CONFIRMED_OUTBOX_REQUEST'
            payload = json.dumps({'run_id':run_id,'attempt_id':attempt_id,'trade_date':day,
                'round':round_name,'task':row.get('task'),'symbol':row.get('symbol'),
                'source_mode':'LIVE','delivery_status':reason,'verified_live_eligible':False},
                separators=(',',':'),sort_keys=True).replace("'", "''")
            digest = hashlib.sha256(payload.encode()).hexdigest()
            _psql("insert into public.workbench_delivery_outbox(delivery_id,attempt_id,run_id,status,payload,payload_sha256,"
                "request_key,canonical_request,source_mode,last_error) values " +
                f"('{delivery_id}','{attempt_id}','{run_id}','{_sql(reason)}','{payload}'::jsonb,'{digest}',"
                f"{request_key},{'null' if not request else chr(39)+_sql(json.dumps(request,separators=(',',':'),sort_keys=True))+chr(39)+'::jsonb'},'LIVE','{_sql(reason)}') "
                "on conflict(attempt_id) do nothing")
            delivery_attempt_id = str(uuid5(UUID(delivery_id), 'initial-hosted-readback'))
            error = _sql(reason)
            _psql("insert into public.workbench_delivery_attempts(delivery_attempt_id,delivery_id,request_key,status,"
                "started_at,finished_at,error) values " +
                f"('{delivery_attempt_id}','{delivery_id}',{request_key},'{_sql(reason)}',clock_timestamp(),"
                f"clock_timestamp(),'{error}') on conflict(delivery_attempt_id) do nothing")
    _psql(f"update public.workbench_runs set status='COMPLETE',finished_at=clock_timestamp() where run_id='{run_id}'")
    return saved


def _run_live_one_click(job_id, day, round_name, tasks, symbols, sources, fetch_job_id, run_id):
    from datetime import datetime, timedelta
    from . import local_data
    from ..prediction.prediction_schedule import THAI, load_round_policy, round_slots_for_date

    from ..prediction.durable_outbox import DurablePredictionOutbox, configured_outbox_path
    # Fail storage preparation immediately, while there is still time to repair it.
    DurablePredictionOutbox(configured_outbox_path())
    policy = load_round_policy()
    slots = [slot for slot in round_slots_for_date(date.fromisoformat(day), policy=policy)
             if slot.round == round_name and slot.task in tasks and slot.symbol in symbols]
    if len(slots) != len(tasks) * len(symbols):
        raise LiveExecutionBlocked('selected LIVE slots are unavailable in the accepted trading calendar')
    timing = next(item for item in policy.timings if item.name == round_name)
    receipt_cutoff = min(slot.receipt_cutoff_at for slot in slots)
    inference_start = max(slot.inference_start_at for slot in slots)
    deadline = min(slot.deadline_at for slot in slots)
    now = datetime.now(THAI)
    if now >= deadline:
        raise LiveExecutionBlocked('LIVE delivery deadline has passed; no canonical write was attempted')

    refresh_at = receipt_cutoff - timedelta(seconds=90)
    if now < refresh_at and not _wait_one_click_until(job_id, refresh_at, 'WAITING_FOR_RECEIPT_REFRESH'):
        return {'status':'CANCELLED','rows':[]}
    if datetime.now(THAI) < receipt_cutoff:
        refresh_id = str(uuid5(UUID(job_id), f'{round_name}:receipt-cutoff-refresh'))
        _update_one_click(job_id, 'RECEIPT_REFRESH', 'RUNNING', {'fetch_job_id':fetch_job_id,
            'receipt_refresh_job_id':refresh_id,'receipt_cutoff_at':receipt_cutoff.isoformat()})
        inserted = _psql("with inserted as (insert into public.workbench_data_jobs(job_id,trade_date,round,mode,tasks,symbols,sources,status) values "+
            f"('{refresh_id}','{day}','{round_name}','LIVE','{json.dumps(tasks)}'::jsonb,'{json.dumps(symbols)}'::jsonb,'{json.dumps(sources)}'::jsonb,'QUEUED') on conflict(job_id) do nothing returning job_id) select 'NEW' from inserted union all select 'EXISTING' from public.workbench_data_jobs where job_id='{refresh_id}' and not exists(select 1 from inserted)")
        if inserted == 'NEW':
            _fetch_data(refresh_id, day, round_name, 'LIVE', tasks, symbols, sources)
        else:
            refresh_status = _psql(f"select status from public.workbench_data_jobs where job_id='{refresh_id}'")
            if refresh_status not in {'COMPLETE','PARTIAL'}:
                _psql(f"update public.workbench_data_jobs set status='QUEUED',finished_at=null,error=null,cancel_requested_at=null where job_id='{refresh_id}'")
                _fetch_data(refresh_id, day, round_name, 'LIVE', tasks, symbols, sources)
        fetch_job_id = refresh_id
        if _cancel_requested('workbench_one_click_jobs', 'job_id', job_id):
            _update_one_click(job_id, 'CANCELLED', 'CANCELLED', {'fetch_job_id':fetch_job_id});return {'status':'CANCELLED','rows':[]}

    if datetime.now(THAI) < inference_start and not _wait_one_click_until(job_id, inference_start, 'WAITING_FOR_INFERENCE_WINDOW'):
        return {'status':'CANCELLED','rows':[]}
    if datetime.now(THAI) >= deadline:
        raise LiveExecutionBlocked('LIVE delivery deadline expired before inference; no canonical write was attempted')
    from .workbench_delivery import inspect_hosted_contract
    write_enabled = os.environ.get('CN340_CANONICAL_WRITES_ENABLED') == 'YES'
    try:
        contract = inspect_hosted_contract()
    except Exception:
        contract = {'write_ready':False}
    can_dispatch = write_enabled and contract.get('write_ready') is True

    _update_one_click(job_id, 'READINESS_PREDICTION', 'RUNNING', {'fetch_job_id':fetch_job_id,
        'run_id':run_id,'receipt_cutoff_at':receipt_cutoff.isoformat(),
        'inference_start_at':inference_start.isoformat(),'deadline_at':deadline.isoformat(),
        'slots':[],'verified_live_eligible':False})
    slot_updates = {}
    def on_slot(row):
        key = '/'.join(str(row.get(name,'')) for name in ('round','task','symbol'))
        slot_updates[key] = row
        _update_one_click(job_id, 'READINESS_PREDICTION', 'RUNNING', {
            'fetch_job_id':fetch_job_id,'run_id':run_id,'slots':list(slot_updates.values()),
            'verified_live_eligible':False})
    rows = local_data.run_live_round(date.fromisoformat(day), round_name, tasks, symbols,
        on_slot=on_slot, defer_delivery=not can_dispatch)
    _save_live_results(run_id, day, round_name, rows)
    local_run = next((item for item in read(day, limit=None) if item['run_id'] == run_id), None)
    if local_run is None or len(local_run.get('attempts',[])) != len(tasks) * len(symbols):
        raise RuntimeError('LIVE Local PostgreSQL result readback mismatch')
    passed = sum(row.get('execution_status') == 'SUCCEEDED' for row in rows)
    delivered = sum(row.get('hosted_delivery') == 'DELIVERED' for row in rows)
    degraded = sum(row.get('input_quality') == 'DEGRADED' for row in rows)
    verified = bool(rows) and delivered == len(rows) and degraded == 0 and all(
        row.get('real_model_accuracy_eligible') is True for row in rows)
    held = sum(row.get('hosted_delivery') == 'HELD_FOR_APPROVAL' for row in rows)
    delivery_status = ('DELIVERED' if delivered == len(rows) else 'PARTIAL' if delivered else
                       'PENDING_APPROVAL' if held else 'BLOCKED')
    final_status = ('BLOCKED' if passed == 0 else 'AWAITING_APPROVAL' if held and delivered == 0 else
                    'LIVE_COMPLETE' if delivered == len(rows) else 'LIVE_PARTIAL')
    return {'status':final_status,'rows':rows,'run_id':run_id,'fetch_job_id':fetch_job_id,
        'attempted':len(rows),'inference_pass':passed,'degraded':degraded,'blocked':len(rows)-passed,
        'delivered':delivered,'delivery_status':delivery_status,'awaiting_approval':held,
        'verified_live_eligible':verified}


def _live_submission_block_reason(day, round_name, tasks, symbols, *, now=None):
    """Return why a LIVE submission cannot run now; prediction can still run locally."""
    moment = now or datetime.now(THAI)
    target = date.fromisoformat(day)
    if moment.date() != target:
        return 'Canonical LIVE submission is limited to the current Thailand trade date.'
    if round_name == 'both':
        return 'Canonical LIVE submission requires one round; both rounds can run locally.'
    slots = [slot for slot in round_slots_for_date(target, policy=load_round_policy())
             if slot.round == round_name and slot.task in tasks and slot.symbol in symbols]
    if len(slots) != len(tasks) * len(symbols):
        return 'Canonical LIVE submission has no complete accepted slot set for this date.'
    if moment < max(slot.receipt_cutoff_at for slot in slots):
        return 'Canonical LIVE receipt window has not opened; local prediction will use available inputs.'
    if moment < max(slot.inference_start_at for slot in slots):
        return 'Canonical LIVE inference window has not opened; local prediction will run now.'
    if moment >= min(slot.deadline_at for slot in slots):
        return 'Canonical LIVE deadline has passed; local prediction will be saved as late.'
    return None


def _run_local_only_one_click(job_id, run_id, day, round_name, tasks, symbols, *, reason,
                              fetch_job_id, fetch_row):
    """Save an experimental prediction when this request cannot be a canonical LIVE run."""
    today = datetime.now(THAI).date()
    local_mode = 'HISTORICAL_REPLAY' if date.fromisoformat(day) < today else 'PREVIEW'
    readiness_result = {'mode':local_mode,'preflight':'DEFERRED_TO_SLOT_EXECUTION'}
    _update_one_click(job_id,'PREDICTION',detail={
        'fetch_job_id':fetch_job_id,'fetch_status':fetch_row.get('status'),
        'readiness':readiness_result,'run_id':run_id,'execution_mode':
            'HISTORICAL_REPLAY' if local_mode=='HISTORICAL_REPLAY' else 'LOCAL_PREVIEW',
        'canonical_submission_eligibility':'NOT_ELIGIBLE','canonical_submission_reason':reason})

    existing_mode = _psql(f"select mode from public.workbench_runs where run_id='{run_id}'")
    if existing_mode and existing_mode != local_mode:
        old_run_id = run_id
        run_id = str(uuid4())
        _psql(f"update public.workbench_runs set status='CANCELLED',finished_at=clock_timestamp(),"
              f"error='{_sql('LIVE submission was not eligible; local prediction saved under a separate run')}' "
              f"where run_id='{old_run_id}' and status in ('QUEUED','RUNNING')")
        _insert_run(run_id, day, round_name, local_mode, tasks, symbols)
        _psql(f"update public.workbench_one_click_jobs set run_id='{run_id}' where job_id='{job_id}'")
        run = 'NEW:QUEUED'
    else:
        run = _insert_run(run_id, day, round_name, local_mode, tasks, symbols)
    if run.startswith('NEW:'):
        _run(run_id, day, round_name, local_mode, tasks, symbols)
    else:
        state = run.split(':', 1)[1]
        if state not in {'COMPLETE'}:
            _psql(f"update public.workbench_runs set status='QUEUED',finished_at=null,error=null,cancel_requested_at=null where run_id='{run_id}'")
            _run(run_id, day, round_name, local_mode, tasks, symbols)
    final = next((item for item in read(day, limit=None) if item['run_id'] == run_id), {})
    attempts = final.get('attempts', [])
    attempted = len(attempts)
    passed = sum(item.get('status') == 'PASS' for item in attempts)
    timing_by_slot = []
    for item in attempts:
        slot = item.get('slot') or {}
        result = item.get('result') or {}
        timing_by_slot.append({key:result.get(key) for key in (
            'run_timing_status','temporal_classification','operational_deadline_at')})
        timing_by_slot[-1].update({key:slot.get(key) for key in ('round','task','symbol')})
    local_input_read=next((item.get('result',{}).get('local_input_read') for item in attempts
                           if item.get('result',{}).get('local_input_read')),None)
    outcome = 'LOCAL_COMPLETE' if attempted and passed == attempted else 'LOCAL_PARTIAL'
    _update_one_click(job_id, 'LOCAL_READBACK', outcome, {
        'fetch_job_id':fetch_job_id, 'fetch_status':fetch_row.get('status'),
        'readiness':readiness_result, 'run_id':run_id, 'execution_mode':local_mode,
        'attempted':attempted, 'inference_pass':passed, 'timing_by_slot':timing_by_slot,
        'local_input_read':local_input_read,
        'delivery_rows':0,
        'delivery_status':'NOT_ELIGIBLE', 'hosted_delivery':'NOT_SENT',
        'canonical_submission_eligibility':'NOT_ELIGIBLE',
        'canonical_submission_reason':reason, 'verified_live_eligible':False})


def _run_one_click(job_id):
    try:
        if not _claim('workbench_one_click_jobs','job_id',job_id): return
        source=_psql(f"select json_build_object('trade_date',trade_date,'round',round,'mode',mode,'tasks',tasks,'symbols',symbols,'sources',sources,'fetch_job_id',fetch_job_id,'run_id',run_id,'cancel_requested_at',cancel_requested_at) from public.workbench_one_click_jobs where job_id='{job_id}'")
        request=json.loads(source);day=request['trade_date'];round_name=request['round'];mode=request['mode']
        fetch_id=request['fetch_job_id'];run_id=request['run_id'];tasks=request['tasks'];symbols=request['symbols'];sources=request['sources']
        if request['cancel_requested_at']:
            _update_one_click(job_id,'CANCELLED','CANCELLED');return
        _update_one_click(job_id,'FETCH',detail={'fetch_job_id':fetch_id})
        fetch=_psql("with inserted as (insert into public.workbench_data_jobs(job_id,trade_date,round,mode,tasks,symbols,sources,status) values "+
            f"('{fetch_id}','{day}','{round_name}','{mode}','{json.dumps(tasks)}'::jsonb,'{json.dumps(symbols)}'::jsonb,'{json.dumps(sources)}'::jsonb,'QUEUED') on conflict(job_id) do nothing returning job_id) select 'NEW' from inserted union all select 'EXISTING' from public.workbench_data_jobs where job_id='{fetch_id}' and not exists(select 1 from inserted)")
        if fetch=='NEW':
            _fetch_data(fetch_id,day,round_name,mode,tasks,symbols,sources)
        else:
            status=_psql(f"select status from public.workbench_data_jobs where job_id='{fetch_id}'")
            if status not in {'COMPLETE','PARTIAL'}:
                _psql(f"update public.workbench_data_jobs set status='QUEUED',finished_at=null,error=null,cancel_requested_at=null where job_id='{fetch_id}'")
                _fetch_data(fetch_id,day,round_name,mode,tasks,symbols,sources)
        fetch_row=next((item for item in read_fetch(day,limit=None) if item['job_id']==fetch_id),{})
        if _cancel_requested('workbench_one_click_jobs','job_id',job_id):
            _update_one_click(job_id,'CANCELLED','CANCELLED',{'fetch_job_id':fetch_id,'fetch_status':fetch_row.get('status')});return
        readiness_result={'mode':mode,'preflight':'DEFERRED_TO_SLOT_EXECUTION'}
        if _cancel_requested('workbench_one_click_jobs','job_id',job_id):
            _update_one_click(job_id,'CANCELLED','CANCELLED',{'fetch_job_id':fetch_id});return
        if mode == 'LIVE':
            _update_one_click(job_id,'LIVE_ELIGIBILITY',detail={
                'fetch_job_id':fetch_id,'fetch_status':fetch_row.get('status'),
                'fetch_progress':fetch_row.get('progress'),'readiness':readiness_result})
            if not _psql("select (mode='LIVE')::text from public.workbench_one_click_jobs where job_id='"+job_id+"'") == 'true':
                raise LiveExecutionBlocked('LIVE job identity changed')
            live_block_reason = _live_submission_block_reason(day, round_name, tasks, symbols)
            if live_block_reason:
                _run_local_only_one_click(job_id, run_id, day, round_name, tasks, symbols,
                    reason=live_block_reason, fetch_job_id=fetch_id, fetch_row=fetch_row)
                return
            run=_insert_run(run_id,day,round_name,'LIVE',tasks,symbols)
            if run.startswith('NEW:'):
                pass
            else:
                state=run.split(':',1)[1]
                if state not in {'COMPLETE'}:
                    _psql(f"update public.workbench_runs set status='QUEUED',finished_at=null,error=null,cancel_requested_at=null where run_id='{run_id}'")
            try:
                result=_run_live_one_click(job_id,day,round_name,tasks,symbols,sources,fetch_id,run_id)
            except LiveExecutionBlocked as error:
                if str(error) == 'LIVE job identity changed':
                    raise
                _run_local_only_one_click(job_id, run_id, day, round_name, tasks, symbols,
                    reason=str(error), fetch_job_id=fetch_id, fetch_row=fetch_row)
                return
            if result.get('status') == 'CANCELLED': return
            _update_one_click(job_id,result['status'],result['status'],{
                'fetch_job_id':result.get('fetch_job_id',fetch_id),'run_id':run_id,
                'attempted':result['attempted'],'inference_pass':result['inference_pass'],
                'degraded':result['degraded'],'blocked':result['blocked'],'delivered':result['delivered'],
                'delivery_status':result['delivery_status'],'hosted_delivery':result['delivery_status'],
                'readiness':readiness_result,
                'execution_mode':'LIVE', 'canonical_submission_eligibility':
                    'ELIGIBLE' if result['verified_live_eligible'] else 'NOT_VERIFIED',
                'verified_live_eligible':result['verified_live_eligible'],
                'slots':result['rows'],'source_mode':'LIVE'})
            return
        _update_one_click(job_id,'PREDICTION',detail={
            'fetch_job_id':fetch_id,'readiness':readiness_result,'run_id':run_id,
            'execution_mode':'HISTORICAL_REPLAY' if mode=='HISTORICAL_REPLAY' else 'LOCAL_PREVIEW'})
        run=_insert_run(run_id,day,round_name,mode,tasks,symbols)
        if run.startswith('NEW:'):
            _run(run_id,day,round_name,mode,tasks,symbols)
        else:
            state=run.split(':',1)[1]
            if state not in {'COMPLETE'}:
                _psql(f"update public.workbench_runs set status='QUEUED',finished_at=null,error=null,cancel_requested_at=null where run_id='{run_id}'")
                _run(run_id,day,round_name,mode,tasks,symbols)
        delivery_count=_queue_local_deliveries(run_id)
        final=next((item for item in read(day,limit=None) if item['run_id']==run_id),{})
        attempted=len(final.get('attempts',[]));passed=sum(item.get('status')=='PASS' for item in final.get('attempts',[]))
        local_input_read=next((item.get('result',{}).get('local_input_read')
                               for item in final.get('attempts',[])
                               if item.get('result',{}).get('local_input_read')),None)
        from .workbench_delivery import dispatch_job
        delivery_result=dispatch_job(job_id)
        outcome='LOCAL_COMPLETE' if attempted and passed==attempted and fetch_row.get('status')=='COMPLETE' else 'LOCAL_PARTIAL'
        _update_one_click(job_id,'LOCAL_READBACK',outcome,{'fetch_job_id':fetch_id,'fetch_status':fetch_row.get('status'),
            'readiness':readiness_result,'run_id':run_id,'attempted':attempted,'inference_pass':passed,
            'local_input_read':local_input_read,
            'delivery_rows':delivery_count,'delivery_status':delivery_result.get('status'),
            'hosted_delivery':'NOT_SENT_REQUIRES_SEPARATE_APPROVAL' if not delivery_result.get('hosted_write') else delivery_result.get('status'),
            'verified_live_eligible':False})
    except LiveExecutionBlocked as error:
        _update_one_click(job_id,'BLOCKED','BLOCKED',error=str(error)[:500])
    except Exception as error:
        if 'run_id' in locals():
            _psql(f"update public.workbench_runs set status='FAILED',finished_at=clock_timestamp(),error='{_sql(str(error)[:500])}' where run_id='{run_id}' and status in ('QUEUED','RUNNING')")
        _update_one_click(job_id,'FAILED','FAILED',error=str(error)[:500])


def read_one_click(day=None):
    where=f" where trade_date='{date.fromisoformat(day).isoformat()}'" if day else ''
    rows=_psql("select json_build_object('job_id',job_id,'trade_date',trade_date,'round',round,'mode',mode,'tasks',tasks,'symbols',symbols,'sources',sources,'fetch_job_id',fetch_job_id,'run_id',run_id,'status',status,'stage',stage,'progress',progress,'created_at',created_at,'finished_at',finished_at,'error',error) from public.workbench_one_click_jobs"+where+" order by created_at desc limit 30")
    return [json.loads(line) for line in rows.splitlines() if line]


def read_local_deliveries(day=None):
    where=f" where r.trade_date='{date.fromisoformat(day).isoformat()}'" if day else ''
    rows=_psql("select json_build_object('delivery_id',d.delivery_id,'attempt_id',d.attempt_id,'run_id',d.run_id,'status',d.status,'source_mode',d.source_mode,'request_key',d.request_key,'attempt_count',d.attempt_count,'last_attempt_at',d.last_attempt_at,'last_error',d.last_error,'remote_created_at',d.remote_created_at,'payload',d.payload,'payload_sha256',d.payload_sha256,'mock_readback_hash',m.payload_sha256,'mock_readback_at',m.readback_at,'hosted_write_status',d.payload->>'hosted_write_status','delivery_attempts',coalesce((select json_agg(json_build_object('delivery_attempt_id',a.delivery_attempt_id,'status',a.status,'started_at',a.started_at,'finished_at',a.finished_at,'error',a.error,'remote_created_at',a.remote_created_at) order by a.started_at desc) from public.workbench_delivery_attempts a where a.delivery_id=d.delivery_id),'[]'::json)) from public.workbench_delivery_outbox d join public.workbench_runs r on r.run_id=d.run_id left join public.workbench_delivery_mock m on m.delivery_id=d.delivery_id"+where+" order by d.created_at desc limit 100")
    return [json.loads(line) for line in rows.splitlines() if line]


def mock_local_delivery(job_id):
    try: job_id=str(UUID(job_id))
    except (ValueError,TypeError,AttributeError) as error: raise ValueError('job_id must be a UUID') from error
    ensure_schema();jobs=read_one_click();job=next((item for item in jobs if item['job_id']==job_id),None)
    if not job: raise ValueError('one-click job not found')
    rows=_psql("select json_build_object('delivery_id',delivery_id,'payload',payload,'payload_sha256',payload_sha256) from public.workbench_delivery_outbox where run_id='"+job['run_id']+"'")
    count=0
    for line in rows.splitlines():
        if not line: continue
        item=json.loads(line);raw=json.dumps(item['payload'],separators=(',',':'),sort_keys=True,allow_nan=False)
        if hashlib.sha256(raw.encode()).hexdigest()!=item['payload_sha256']:
            raise RuntimeError('local delivery payload hash mismatch')
        encoded=raw.replace("'","''")
        _psql("insert into public.workbench_delivery_mock(delivery_id,payload,payload_sha256) values "+
              f"('{item['delivery_id']}','{encoded}'::jsonb,'{item['payload_sha256']}') on conflict(delivery_id) do nothing")
        readback=_psql(f"select payload_sha256 from public.workbench_delivery_mock where delivery_id='{item['delivery_id']}'")
        if readback!=item['payload_sha256']: raise RuntimeError('local mock delivery readback mismatch')
        count+=1
    return {'job_id':job_id,'mock_readback_count':count,'supabase_written':False}


def _fetch_data(job_id, day, round_name, mode, tasks, symbols, sources):
    progress={source:'QUEUED' if source in sources else 'NOT_SELECTED' for source in ('pi_mt5','yahoo')}
    if _cancel_requested('workbench_data_jobs','job_id',job_id):
        _psql(f"update public.workbench_data_jobs set status='CANCELLED',finished_at=clock_timestamp() where job_id='{job_id}'")
        return
    if not _claim('workbench_data_jobs','job_id',job_id):
        return
    errors=[]
    def update(source,status,detail=None):
        progress[source]={'status':status,**(detail or {})}
        _psql(f"update public.workbench_data_jobs set progress='{json.dumps(progress,separators=(',',':')).replace(chr(39),chr(39)*2)}'::jsonb where job_id='{job_id}'")
    if 'pi_mt5' in sources and not _cancel_requested('workbench_data_jobs','job_id',job_id):
        update('pi_mt5','RUNNING')
        try:
            command=[_project_python(),'-m','src.live_fetcher.operations.local_data','fetch','--date',day,'--round',round_name]
            result=subprocess.run(command,cwd=_ROOT,capture_output=True,text=True,timeout=600)
            stages=[]
            for line in result.stdout.splitlines():
                try: stages.append(json.loads(line))
                except json.JSONDecodeError: pass
            final=next((row for row in reversed(stages) if row.get('stage') in {'MT5_PERSIST_READBACK','LOCAL_DATA_HANDOFF'}),{})
            if not (final.get('stage')=='MT5_PERSIST_READBACK' and final.get('status')=='PASS'):
                raise RuntimeError(final.get('reason') or result.stderr[-400:] or 'Pi fetch failed')
            update('pi_mt5','PASS',final)
        except Exception as error:
            errors.append('pi_mt5: '+str(error));update('pi_mt5','BLOCKED',{'reason':str(error)[:400]})
    if 'yahoo' in sources and not _cancel_requested('workbench_data_jobs','job_id',job_id):
        update('yahoo','RUNNING')
        try:
            from datetime import timedelta
            from scripts.import_yahoo_external_daily import SYMBOLS,prepare
            end=date.fromisoformat(day)+timedelta(days=1);start=date.fromisoformat(day)-timedelta(days=120)
            root=_ROOT/'outputs/local_fallback/workbench_yahoo_daily'
            script='import sys; from pathlib import Path; from scripts.import_yahoo_external_daily import fetch_run; print(fetch_run(Path(sys.argv[1]),sys.argv[2],sys.argv[3]))'
            fetched=subprocess.run([_project_python(),'-c',script,str(root),start.isoformat(),end.isoformat()],cwd=_ROOT,capture_output=True,text=True,timeout=600)
            if fetched.returncode: raise RuntimeError(fetched.stderr[-400:] or 'Yahoo fetch failed')
            manifest=Path(fetched.stdout.strip().splitlines()[-1])
            rows,rejected=prepare(manifest)
            if not rows: raise RuntimeError('Yahoo returned no validated rows')
            for row in rows:
                fields={k:row.get(k) for k in ('open','high','low','close','volume')}
                _psql("insert into public.workbench_yahoo_daily(symbol,trade_date,open,high,low,close,volume,source,retrieved_at,file_sha256) values "+
                    f"('{_sql(row['symbol'])}','{row['trade_date']}',{fields['open']},{fields['high']},{fields['low']},{fields['close']},{'null' if fields['volume'] is None else fields['volume']},'yahoo_finance','{_sql(row['retrieved_at'])}','{_sql(row['file_sha256'])}') on conflict(symbol,trade_date,retrieved_at) do nothing")
            stored=local_yahoo_rows(SYMBOLS,start.isoformat(),end.isoformat())
            if len(stored)<len(rows): raise RuntimeError('Yahoo local persistence readback count mismatch')
            update('yahoo','PASS',{'manifest':str(manifest.relative_to(_ROOT)),'rows':len(rows),'readback_rows':len(rows),'rejected':rejected})
        except Exception as error:
            errors.append('yahoo: '+str(error));update('yahoo','BLOCKED',{'reason':str(error)[:400]})
    status='COMPLETE' if not errors else ('PARTIAL' if any(v.get('status')=='PASS' for v in progress.values() if isinstance(v,dict)) else 'FAILED')
    if _cancel_requested('workbench_data_jobs','job_id',job_id): status='CANCELLED'
    _psql(f"update public.workbench_data_jobs set status='{status}',finished_at=clock_timestamp(),error='{_sql('; '.join(errors)) if errors else ''}' where job_id='{job_id}'")


def read_fetch(day=None, limit=50):
    if limit is not None and (type(limit) is not int or limit < 1): raise ValueError('invalid fetch history limit')
    where=f" where trade_date='{date.fromisoformat(day).isoformat()}'" if day else ''
    limit_sql=f' limit {limit}' if limit is not None else ''
    rows=_psql("select json_build_object('job_id',job_id,'trade_date',trade_date,'round',round,'mode',mode,'tasks',tasks,'symbols',symbols,'sources',sources,'status',status,'progress',progress,'created_at',created_at,'finished_at',finished_at,'error',error,'cancel_requested_at',cancel_requested_at,'recovery_note',recovery_note) from public.workbench_data_jobs"+where+" order by created_at desc"+limit_sql)
    return [json.loads(line) for line in rows.splitlines() if line]


def preview_snapshot(day, round_name, tasks=None, symbols=None, input_policy='ROUND_AS_OF', *,
                     mode='PREVIEW', check_only=False, readiness_id=None):
    """Run the existing adapters once; read stored inputs and return JSON only."""
    if date.fromisoformat(day).isoformat() != day or round_name not in {'morning','afternoon','both'}:
        raise ValueError('invalid preview date/round')
    if input_policy not in {'ROUND_AS_OF','LATEST_AVAILABLE'}:
        raise ValueError('invalid input policy')
    if mode not in {'PREVIEW','HISTORICAL_REPLAY'}:
        raise ValueError('LIVE is a delivery intent; use one-click for a LIVE submission attempt')
    tasks = ['task2','task3'] if tasks is None else tasks
    symbols = ['ADVANC','KBANK'] if symbols is None else symbols
    if not isinstance(tasks,list) or not tasks or len(tasks)!=len(set(tasks)) or set(tasks)-{'task2','task3'}:
        raise ValueError('invalid preview tasks')
    if not isinstance(symbols,list) or not symbols or len(symbols)!=len(set(symbols)) or set(symbols)-{'ADVANC','KBANK'}:
        raise ValueError('invalid preview symbols')
    # Every interactive prediction presents the complete four-slot panel.
    tasks=['task2','task3']
    symbols=['ADVANC','KBANK']
    selection={'date':day,'round':round_name,'tasks':tasks,'symbols':symbols,
               'input_policy':input_policy,'mode':mode}
    checked=None
    checked_snapshots={}
    if readiness_id:
        with _PREVIEW_CACHE_LOCK:
            cached=_PREVIEW_CACHE.get(readiness_id)
        if not cached or time.monotonic()-cached[0] > _PREVIEW_TTL_SECONDS:
            raise ValueError('Readiness expired; check inputs again')
        checked=cached[1]
        if checked.get('selection') != selection or not checked.get('check_only'):
            raise ValueError('Selection changed; check inputs again')
        checked_snapshots={(row.get('round'),row.get('task'),row.get('symbol')):row.get('snapshot_id')
                           for row in checked['slots']}
    as_of=checked['as_of'] if checked else datetime.now(THAI).isoformat()
    selected_rounds=['morning','afternoon'] if round_name=='both' else [round_name]
    run_started=datetime.now(THAI)
    local_policy=load_local_first_policy()
    model_slots={(slot.round,slot.task,slot.symbol):slot for slot in round_slots_for_date(
        date.fromisoformat(day),policy=load_round_policy())}
    run_id=str(uuid4())
    timing={name:{'deadline':local_policy.deadline_at(date.fromisoformat(day),name),
                  'status':'ON_TIME' if run_started < local_policy.deadline_at(date.fromisoformat(day),name) else 'LATE'}
            for name in selected_rounds}

    # A readiness check stays read-only. A real prediction gets a durable run
    # identity before its first model subprocess, then each slot is saved as it
    # finishes so another slot cannot erase its evidence by failing.
    if check_only:
        command=_preview_command(day,round_name,tasks,symbols,input_policy,mode,as_of,readiness=True)
        try:
            rows=_run_preview_command(command,day,round_name,tasks,symbols)
        except Exception as error:
            rows=[_failed_slot(day,selected_round,task,symbol,str(error))
                  for selected_round in selected_rounds for task in tasks for symbol in symbols]
    else:
        rows=[]
        rounds=sorted({name for name in selected_rounds})
        run_round=rounds[0] if len(rounds)==1 else 'both'
        run_persisted=False
        persistence_errors=[]
        try:
            ensure_schema()
            _insert_run(run_id,day,run_round,'HISTORICAL_REPLAY' if mode=='HISTORICAL_REPLAY' else 'PREVIEW',tasks,symbols)
            _psql(f"update public.workbench_runs set status='RUNNING',started_at='{run_started.isoformat()}' where run_id='{run_id}'")
            run_persisted=True
        except Exception as error:
            persistence_errors.append(str(error)[:300])
        command=_preview_command(day,round_name,tasks,symbols,input_policy,mode,as_of)
        batch_started=datetime.now(THAI)
        try:
            batch_rows=_run_preview_command(command,day,round_name,tasks,symbols)
            batch_error=None
        except Exception as error:
            batch_rows=[_failed_slot(day,selected_round,task,symbol,str(error))
                        for selected_round in selected_rounds for task in tasks for symbol in symbols]
            batch_error=str(error)
        batch_finished=datetime.now(THAI)
        for selected_round in selected_rounds:
            for task in tasks:
                for symbol in symbols:
                    row=next((item for item in batch_rows if item.get('task')==task and
                              item.get('symbol')==symbol and item.get('round')==selected_round),
                             _failed_slot(day,selected_round,task,symbol,batch_error or 'No diagnostics returned'))
                    try:
                        attempt_started=datetime.fromisoformat(
                            row.get('execution_started_at','').replace('Z','+00:00')).astimezone(THAI)
                    except (AttributeError,TypeError,ValueError):
                        attempt_started=batch_started
                    try:
                        attempt_finished=datetime.fromisoformat(
                            row.get('execution_finished_at','').replace('Z','+00:00')).astimezone(THAI)
                    except (AttributeError,TypeError,ValueError):
                        attempt_finished=batch_finished
                    deadline=timing[selected_round]['deadline']
                    model_slot=model_slots.get((selected_round,task,symbol))
                    if row.get('temporal_classification'):
                        row['model_temporal_classification']=row['temporal_classification']
                    if mode=='HISTORICAL_REPLAY':
                        row['temporal_classification']='RETROSPECTIVE'
                    elif input_policy=='LATEST_AVAILABLE':
                        row['temporal_classification']=('EARLY_EXPLORATORY' if model_slot and attempt_started<model_slot.event_cutoff_at
                            else 'RETROSPECTIVE' if attempt_started>=deadline else 'LATE_EXPLORATORY')
                    elif model_slot:
                        row['temporal_classification']=('PRELIMINARY' if attempt_started<model_slot.event_cutoff_at
                            else 'LATE_ROUND_AS_OF' if attempt_started>=deadline else 'ROUND_AS_OF')
                    snapshot_key=(selected_round,task,symbol)
                    if (checked and row.get('snapshot_id') is not None
                            and checked_snapshots.get(snapshot_key)!=row.get('snapshot_id')):
                        row['readiness_snapshot_changed']=True
                        row['warning']='Input snapshot differs from readiness check; review the saved run before candidate selection.'
                    row.update(run_id=run_id,attempt_id=str(uuid5(UUID(run_id),f'{selected_round}/{task}/{symbol}')),
                        operational_policy_id=local_policy.policy_id,run_started_at=run_started.isoformat(),
                        attempt_started_at=attempt_started.isoformat(),attempt_finished_at=attempt_finished.isoformat(),
                        operational_deadline_at=deadline.isoformat(),
                        run_timing_status='ON_TIME' if attempt_started < deadline else 'LATE',
                        execution_mode='HISTORICAL_REPLAY' if mode=='HISTORICAL_REPLAY' else 'LOCAL_PREVIEW',
                        hosted_delivery='NOT_SENT',verified_live_eligible=False)
                    _annotate_slot_execution(row)
                    rows.append(row)
                    if run_persisted:
                        try:
                            _persist_preview_attempt(run_id,row,mode)
                        except Exception as error:
                            persistence_errors.append(str(error)[:300])
        if run_persisted and not persistence_errors:
            try:
                expected=len(rows)
                observed=int(_psql(f"select count(*) from public.workbench_attempts where run_id='{run_id}'"))
                if observed != expected:
                    raise RuntimeError(f'local readback mismatch: expected {expected} attempts, found {observed}')
                _psql(f"update public.workbench_runs set status='COMPLETE',finished_at=clock_timestamp() where run_id='{run_id}'")
            except Exception as error:
                persistence_errors.append(str(error)[:300])
        if persistence_errors and run_persisted:
            try:
                error_text='; '.join(persistence_errors)[:500]
                _psql(f"update public.workbench_runs set status='FAILED',finished_at=clock_timestamp(),error='{_sql(error_text)}' where run_id='{run_id}'")
            except Exception:
                pass
    from .reason_text import describe
    for row in rows:
        row['reason_text']=describe(row.get('reason') or row.get('execution_error'))
        row['warning_text']=describe(row.get('warning') or (row.get('output') or {}).get('input_warning'))
    preview_id=str(uuid4())
    result={'mode':'LOCAL_PREVIEW',
            'execution_mode':'HISTORICAL_REPLAY' if mode == 'HISTORICAL_REPLAY' else 'LOCAL_PREVIEW',
            'input_policy':input_policy,
            'preview_id':preview_id,'run_id':run_id if not check_only else None,'trade_date':day,'slots':rows,
            'generated_at':datetime.now(ZoneInfo('Asia/Bangkok')).isoformat(),
            'as_of':as_of,'selection':selection,'check_only':check_only,
            'operational_policy_id':local_policy.policy_id,
            'database_results_written':False if check_only else not persistence_errors,
            'save_status':'NOT_SAVED' if check_only else 'SAVED' if not persistence_errors else 'FAILED',
            'save_error':None if check_only or not persistence_errors else '; '.join(persistence_errors)[:300],
            'saved_count':0 if check_only else len(rows)-len(persistence_errors) if not persistence_errors else None,
            'predictions_saved_count':sum(row.get('inference')=='PASS' for row in rows) if not check_only and not persistence_errors else 0,
            'hosted_delivery':'NOT_SENT','verified_live_eligible':False}
    now=time.monotonic()
    with _PREVIEW_CACHE_LOCK:
        for key,(created,_) in list(_PREVIEW_CACHE.items()):
            if now-created > _PREVIEW_TTL_SECONDS: _PREVIEW_CACHE.pop(key,None)
        if len(_PREVIEW_CACHE) >= 24:
            oldest=min(_PREVIEW_CACHE,key=lambda key:_PREVIEW_CACHE[key][0])
            _PREVIEW_CACHE.pop(oldest,None)
        _PREVIEW_CACHE[preview_id]=(now,result)
    return result


def _preview_command(day, round_name, tasks, symbols, input_policy, mode, as_of, readiness=False):
    python=_project_python()
    command=[python,'-m','src.live_fetcher.operations.local_data','preview','--date',day,
             '--round',round_name,'--as-of',as_of]
    if mode=='HISTORICAL_REPLAY': command.append('--historical-replay')
    else: command.extend(['--input-policy',input_policy])
    if readiness: command.append('--readiness-only')
    if len(tasks)==1: command.extend(['--task',tasks[0]])
    if len(symbols)==1: command.extend(['--symbol',symbols[0]])
    return command


def retry_preview_save(preview_id):
    """Retry local persistence for cached output without fetching or inferring again."""
    try: preview_id=str(UUID(preview_id))
    except (ValueError,TypeError,AttributeError) as error: raise ValueError('invalid preview_id') from error
    with _PREVIEW_CACHE_LOCK: cached=_PREVIEW_CACHE.get(preview_id)
    if cached is None or time.monotonic()-cached[0] > _PREVIEW_TTL_SECONDS:
        raise ValueError('Run output is no longer in memory; export the preview before retrying')
    preview=cached[1]
    run_id=preview.get('run_id')
    if not run_id or not preview.get('slots'):
        raise ValueError('Preview has no persisted run identity')
    selection=preview['selection']
    mode='HISTORICAL_REPLAY' if preview.get('execution_mode')=='HISTORICAL_REPLAY' else 'PREVIEW'
    ensure_schema()
    _insert_run(run_id,preview['trade_date'],selection['round'],mode,selection['tasks'],selection['symbols'])
    started_at=next((row.get('run_started_at') for row in preview['slots'] if row.get('run_started_at')),
                    preview['generated_at'])
    _psql(f"update public.workbench_runs set status='RUNNING',started_at=coalesce(started_at,'{_sql(started_at)}') where run_id='{run_id}'")
    errors=[]
    for row in preview['slots']:
        try: _persist_preview_attempt(run_id,row,mode)
        except Exception as error: errors.append(str(error)[:300])
    if not errors:
        try:
            count=int(_psql(f"select count(*) from public.workbench_attempts where run_id='{run_id}'"))
            if count!=len(preview['slots']):
                raise RuntimeError(f'local readback mismatch: expected {len(preview["slots"])} attempts, found {count}')
        except Exception as error: errors.append(str(error)[:300])
    if errors:
        message='; '.join(errors)[:500]
        _psql(f"update public.workbench_runs set status='FAILED',finished_at=clock_timestamp(),error='{_sql(message)}' where run_id='{run_id}'")
        return {'run_id':run_id,'status':'FAILED','saved_count':None,'save_error':message,'hosted_delivery':'NOT_SENT'}
    _psql(f"update public.workbench_runs set status='COMPLETE',finished_at=clock_timestamp(),error=null where run_id='{run_id}'")
    return {'run_id':run_id,'status':'COMPLETE','saved_count':len(preview['slots']),
            'predictions_saved_count':sum(row.get('inference')=='PASS' for row in preview['slots']),
            'hosted_delivery':'NOT_SENT'}


def _run_preview_command(command,day,round_name,tasks,symbols):
    # A complete local MT5 history can span many PostgREST pages. Give one
    # batched inference enough time to finish; each HTTP page still has its own
    # short storage timeout and failures are returned per slot by preflight.
    stdout,stderr=_stream_preview(command)
    rows={}
    failure=None
    local_input_read=None
    selected_rounds=('morning','afternoon') if round_name=='both' else (round_name,)
    for line in stdout.splitlines():
        try: row=json.loads(line)
        except json.JSONDecodeError: continue
        if not isinstance(row,dict) or 'progress' in row: continue
        if row.get('stage')=='PERSISTED_INPUTS':
            local_input_read={key:row.get(key) for key in (
                'mt5_symbols','m1_rows','d1_rows','storage_connect_seconds','mt5_history_read_seconds')}
        if row.get('stage')=='LOCAL_DATA_HANDOFF' and row.get('status')=='BLOCKED':
            failure=row.get('reason')
        if (row.get('trade_date')==day and row.get('round') in selected_rounds
                and row.get('task') in tasks and row.get('symbol') in symbols):
            rows[(row['round'],row['task'],row['symbol'])]=row
    results=[rows.get((selected_round,task,symbol)) or _failed_slot(day,selected_round,task,symbol,
                failure or stderr[-400:] or 'No diagnostics returned for this slot')
            for selected_round in selected_rounds for task in tasks for symbol in symbols]
    if local_input_read:
        for result in results:
            result['local_input_read']=local_input_read
    return results


def _stream_preview(command,timeout=600):
    """Run the preview subprocess and pass its progress lines to the dashboard's
    activity log as they arrive. Same result as subprocess.run(..., timeout=600)."""
    from . import activity
    if not activity.active():  # readiness checks and scripts: no live log needed
        completed=subprocess.run(command,cwd=_ROOT,capture_output=True,text=True,timeout=timeout)
        return completed.stdout,completed.stderr
    with tempfile.TemporaryFile(mode='w+') as errors:
        process=subprocess.Popen(command,cwd=_ROOT,stdout=subprocess.PIPE,stderr=errors,text=True,
                                 env={**os.environ,'CN340_PROGRESS':'1'})
        timed_out=[]
        timer=threading.Timer(timeout,lambda:(timed_out.append(True),process.kill()))
        timer.start()
        lines=[]
        try:
            for line in process.stdout:
                lines.append(line)
                if activity.active():
                    _log_progress_line(activity,line)
            process.wait()
        finally:
            timer.cancel()
        if timed_out:
            raise subprocess.TimeoutExpired(command,timeout)
        errors.seek(0)
        return ''.join(lines),errors.read()


def _log_progress_line(activity,line):
    try: row=json.loads(line)
    except json.JSONDecodeError: return
    if not isinstance(row,dict): return
    if row.get('progress')=='slot_started': activity.slot_started(row)
    elif row.get('progress')=='slot_finished': activity.slot_finished(row,row.get('seconds') or 0)
    elif row.get('stage')=='PERSISTED_INPUTS': activity.log('Connected to the local database; reading stored bars per slot')


def _failed_slot(day,round_name,task,symbol,reason):
    now=datetime.now(THAI).isoformat()
    return {'trade_date':day,'round':round_name,'task':task,'symbol':symbol,
            'inference':'BLOCKED','snapshot':'BLOCKED','adapter':'BLOCKED','freshness':'BLOCKED',
            'reason':str(reason)[:400],'execution_started_at':now,'execution_finished_at':now,
            'readiness':'BLOCKED','input_quality':None,'fallback_used':None,'model_metadata':None,
            'release_id':None,'snapshot_id':None,'source_provenance':None,'input_diagnostics':[],
            'execution_error':str(reason)[:400],'verified_live_eligible':False}


def _annotate_slot_execution(row):
    """Persist fallback/model fields without changing adapter output or scoring."""
    row.setdefault('input_quality', None)
    row.setdefault('source_provenance', None)
    row.setdefault('input_diagnostics', [])
    output = row.get('output') if isinstance(row.get('output'), dict) else {}
    metadata = output.get('model_metadata') if isinstance(output.get('model_metadata'), dict) else None
    row.setdefault('model_metadata', metadata)
    warning = ' '.join(str(value) for value in (
        output.get('input_warning'), row.get('warning'), row.get('reason')) if value)
    explicit = metadata.get('fallback_used') if metadata else None
    if isinstance(explicit, bool):
        row['fallback_used'] = explicit
    elif metadata and metadata.get('fallback_reason'):
        row['fallback_used'] = True
    elif 'fallback used' in warning.lower() or 'previous approved model used' in warning.lower():
        row['fallback_used'] = True
    elif row.get('inference') == 'PASS':
        row['fallback_used'] = False
    else:
        row.setdefault('fallback_used', None)
    if row.get('inference') not in {'PASS', 'NOT_RUN'}:
        row.setdefault('execution_error', row.get('reason'))
    return row


def _persist_preview_attempt(run_id,row,mode):
    attempt_id=row['attempt_id']
    slot={key:row.get(key) for key in ('contract_version','trade_date','round','task','symbol',
        'target_definition_id','release_id','snapshot_id') if key in row}
    result={**row,'run_mode':'HISTORICAL_REPLAY' if mode=='HISTORICAL_REPLAY' else 'PREVIEW',
        'hosted_write_status':'NOT_SENT_REQUIRES_SEPARATE_APPROVAL'}
    status='PASS' if row.get('inference')=='PASS' and row.get('output') is not None else 'BLOCKED'
    encoded=json.dumps(result,separators=(',',':'),sort_keys=True,allow_nan=False)
    slot_json=json.dumps(slot,separators=(',',':'),sort_keys=True,allow_nan=False)
    _psql("insert into public.workbench_attempts(attempt_id,run_id,slot,status,result) values "+
        f"('{attempt_id}','{run_id}','{_sql(slot_json)}'::jsonb,'{status}','{_sql(encoded)}'::jsonb) on conflict(attempt_id) do nothing")
    observed=_psql(f"select result from public.workbench_attempts where attempt_id='{attempt_id}' and run_id='{run_id}'")
    if not observed or json.loads(observed)!=result:
        raise RuntimeError(f'local attempt readback mismatch for {row.get("round")}/{row.get("task")}/{row.get("symbol")}')


def _db_run_started(run_id):
    try: return _psql(f"select count(*) from public.workbench_runs where run_id='{run_id}'")=='1'
    except Exception: return False


def save_selected_preview(preview_id, selected_slots, *, confirm=False, stage_delivery=False):
    """Persist only user-confirmed successful preview slots to local experimental history."""
    if confirm is not True: raise ValueError('explicit local-save confirmation required')
    try: preview_id=str(UUID(preview_id))
    except (ValueError,TypeError,AttributeError) as error: raise ValueError('invalid preview_id') from error
    if not isinstance(selected_slots,list) or not selected_slots or any(not isinstance(item,str) for item in selected_slots):
        raise ValueError('select at least one prediction slot')
    if len(selected_slots)!=len(set(selected_slots)): raise ValueError('duplicate selected slot')
    with _PREVIEW_CACHE_LOCK:
        cached=_PREVIEW_CACHE.get(preview_id)
    if cached is None or time.monotonic()-cached[0] > _PREVIEW_TTL_SECONDS:
        raise ValueError('preview expired or backend restarted; run Preview again before saving')
    preview=cached[1]
    key=lambda row:'/'.join(str(row.get(name,'')) for name in ('round','task','symbol'))
    rows={key(row):row for row in preview['slots']}
    if set(selected_slots)-rows.keys(): raise ValueError('selected slot is not part of this preview')
    selected=[rows[item] for item in selected_slots]
    if any(row.get('inference')!='PASS' or not row.get('output') for row in selected):
        raise ValueError('only successful model predictions can be saved')
    ordered=sorted(selected_slots)
    selection_hash=hashlib.sha256(json.dumps(ordered,separators=(',',':')).encode()).hexdigest()
    run_id=str(uuid5(UUID(preview_id),selection_hash))
    day=preview['trade_date']
    rounds=sorted({row['round'] for row in selected})
    run_round=rounds[0] if len(rounds)==1 else 'both'
    tasks=sorted({row['task'] for row in selected})
    symbols=sorted({row['symbol'] for row in selected})
    ensure_schema()
    run_mode = 'HISTORICAL_REPLAY' if preview.get('execution_mode') == 'HISTORICAL_REPLAY' else 'PREVIEW'
    created=_insert_run(run_id,day,run_round,run_mode,tasks,symbols)
    if created.startswith('EXISTING:'):
        existing=read(day,limit=None)
        saved=next((item for item in existing if item['run_id']==run_id),None)
        if saved and saved.get('status') == 'COMPLETE' and len(saved.get('attempts',[]))==len(selected):
            return {'run_id':run_id,'status':saved['status'],'saved_count':len(selected),
                    'delivery_count':len(selected) if stage_delivery else 0,'hosted_delivery':'NOT_SENT'}
    for row in selected:
        slot_key=key(row)
        attempt_id=str(uuid5(UUID(run_id),slot_key))
        slot={'trade_date':day,'round':row['round'],'task':row['task'],'symbol':row['symbol'],
              'contract_version':row.get('contract_version'),'target_definition_id':row.get('target_definition_id')}
        result={**row,'run_id':run_id,'attempt_id':attempt_id,'run_mode':run_mode,
                'execution_mode':'HISTORICAL_REPLAY' if run_mode == 'HISTORICAL_REPLAY' else 'LOCAL_PREVIEW',
                'verified_live_eligible':False,
                'hosted_write_status':'NOT_SENT_REQUIRES_SEPARATE_APPROVAL'}
        encoded=json.dumps(result,separators=(',',':'),sort_keys=True,allow_nan=False)
        slot_json=json.dumps(slot,separators=(',',':'),sort_keys=True)
        _psql("insert into public.workbench_attempts(attempt_id,run_id,slot,status,result) values "+
              f"('{attempt_id}','{run_id}','{_sql(slot_json)}'::jsonb,'PASS','{_sql(encoded)}'::jsonb) on conflict do nothing")
        if not stage_delivery:
            continue
        payload={'run_id':run_id,'attempt_id':attempt_id,'trade_date':day,'round':row['round'],
            'task':row['task'],'symbol':row['symbol'],'source_mode':'EXPERIMENTAL',
            'inference_status':'PASS','readiness':row.get('readiness'),'release_id':row.get('release_id'),
            'snapshot_id':row.get('snapshot_id'),'output':row.get('output'),
            'source_provenance':row.get('source_provenance'),'input_diagnostics':row.get('input_diagnostics'),
            'warnings':[row.get('warning'),row.get('reason'),(row.get('output') or {}).get('input_warning')],
            'verified_live_eligible':False,'hosted_write_status':'NOT_SENT_REQUIRES_SEPARATE_APPROVAL'}
        raw=json.dumps(payload,separators=(',',':'),sort_keys=True,allow_nan=False)
        digest=hashlib.sha256(raw.encode()).hexdigest()
        delivery_id=str(uuid5(UUID(attempt_id),'cn340-selected-experimental-delivery'))
        _psql("insert into public.workbench_delivery_outbox(delivery_id,attempt_id,run_id,status,payload,payload_sha256,source_mode) values "+
              f"('{delivery_id}','{attempt_id}','{run_id}','EXPERIMENTAL_HELD','{_sql(raw)}'::jsonb,'{digest}','EXPERIMENTAL') on conflict(attempt_id) do nothing")
    observed=_psql(f"select count(*) from public.workbench_attempts where run_id='{run_id}'")
    if int(observed)!=len(selected): raise RuntimeError('selected preview local readback count mismatch')
    _psql(f"update public.workbench_runs set status='COMPLETE',finished_at=clock_timestamp() where run_id='{run_id}'")
    return {'run_id':run_id,'status':'COMPLETE','saved_count':len(selected),
            'delivery_count':len(selected) if stage_delivery else 0,'hosted_delivery':'NOT_SENT'}


def candidate_choices(day, round_name='both'):
    """Return saved successful attempts and the latest local candidate per logical slot."""
    from .reason_text import describe
    parsed=date.fromisoformat(day)
    if parsed.isoformat()!=day: raise ValueError('invalid candidate date')
    if round_name not in {'morning','afternoon','both'}: raise ValueError('invalid candidate round')
    policy=load_local_first_policy()
    attempts=_psql("select json_build_object('attempt_id',a.attempt_id,'run_id',a.run_id,'run_mode',r.mode,'slot',a.slot,"
        "'result',a.result,'created_at',a.created_at) from public.workbench_attempts a "
        "join public.workbench_runs r on r.run_id=a.run_id "
        f"where a.slot->>'trade_date'='{day}' and a.status='PASS' and a.result->>'inference'='PASS' "
        "and jsonb_typeof(a.result->'output')='object' order by a.created_at desc")
    selected=_psql("select json_build_object("
        "'selection_event_id',selection_event_id,'trade_date',trade_date,'round',round,'task',task,'symbol',symbol,'revision_no',revision_no,"
        "'attempt_id',attempt_id,'selected_at',selected_at,'recorded_at',coalesce(recorded_at,selected_at),"
        "'candidate_at',candidate_at,'candidate_time_source',candidate_time_source,'selected_by',coalesce(selected_by,'auto')) "
        "from public.workbench_candidate_selection_events "
        f"where trade_date='{day}' order by trade_date,round,task,symbol,revision_no")
    groups={}
    for slot in round_slots_for_date(parsed,policy=load_round_policy()):
        if round_name in {'both',slot.round}:
            key=(day,slot.round,slot.task,slot.symbol)
            groups[key]={'trade_date':day,'round':slot.round,'task':slot.task,
                'symbol':slot.symbol,'attempts':[],'current':None}
    for line in attempts.splitlines():
        if not line: continue
        row=json.loads(line); slot=row['slot']; result=row['result']
        if round_name not in {'both',slot.get('round')}: continue
        key=(slot['trade_date'],slot['round'],slot['task'],slot['symbol'])
        group=groups.setdefault(key,{'trade_date':slot['trade_date'],'round':slot['round'],
            'task':slot['task'],'symbol':slot['symbol'],'attempts':[],'current':None})
        output=result.get('output') or {}
        group['attempts'].append({'attempt_id':row['attempt_id'],'run_id':row['run_id'],
            'created_at':row['created_at'],'mode':row.get('run_mode'),'output':output,
            'model':output.get('model_metadata') or result.get('model_metadata'),
            'release_id':result.get('release_id'),
            'snapshot_id':result.get('snapshot_id') or slot.get('snapshot_id'),
            'prediction_output_at':(result.get('prediction_output_at') or result.get('attempt_finished_at')
                or result.get('execution_finished_at')),
            'prediction_time_source':(result.get('prediction_time_source')
                or ('attempt_finished_at' if result.get('attempt_finished_at') else
                    'execution_finished_at' if result.get('execution_finished_at') else 'output_time_unavailable')),
            'input_warning':output.get('input_warning') or result.get('warning') or result.get('reason'),
            'warning_text':describe(output.get('input_warning') or result.get('warning') or result.get('reason')),
            'temporal_classification':result.get('temporal_classification')})
    histories={}
    for line in selected.splitlines():
        if not line: continue
        event=json.loads(line); key=(event['trade_date'],event['round'],event['task'],event['symbol'])
        histories.setdefault(key,[]).append(event)
    for key,group in groups.items():
        events=histories.get(key,[])
        deadline=policy.deadline_at(parsed,group['round']).isoformat()
        deadline_at=datetime.fromisoformat(deadline)
        before=[event for event in events if event.get('candidate_at') and
            datetime.fromisoformat(event['candidate_at']) < deadline_at]
        group['selection_history']=events
        group['current']=events[-1] if events else None
        group['at_deadline']=before[-1] if before else None
        group['deadline_at']=deadline
        group['operational_policy_id']=policy.policy_id
    round_order={'morning':0,'afternoon':1}
    return {'trade_date':day,'round':round_name,'operational_policy_id':policy.policy_id,
        'slots':sorted(groups.values(),key=lambda row:(round_order[row['round']],row['task'],row['symbol']))}


def candidate_history(from_day, through_day):
    """Return read-only Local candidate revisions for a bounded date range."""
    start, end = date.fromisoformat(from_day), date.fromisoformat(through_day)
    today = datetime.now(THAI).date()
    if (start.isoformat() != from_day or end.isoformat() != through_day or start > end
            or end > today or (end - start).days > 366):
        raise ValueError('invalid candidate history date range')
    selected_days = _psql("select distinct trade_date from public.workbench_candidate_selection_events "
        f"where trade_date between '{from_day}' and '{through_day}' order by trade_date desc")
    history, selected_attempts = [], set()
    from . import workbench_evaluation
    evaluations = workbench_evaluation.read(from_text=from_day, to_text=through_day).get('evaluations', [])
    actuals = {}
    def timestamp_order(value):
        try:
            return datetime.fromisoformat(value.replace('Z', '+00:00')).timestamp()
        except (AttributeError, TypeError, ValueError, OverflowError):
            return float('-inf')
    for row in evaluations:
        outcome = row.get('outcome')
        if not outcome:
            continue
        key = tuple(row.get(name) for name in ('trade_date', 'round', 'task', 'symbol'))
        current = actuals.get(key)
        stamp = row.get('outcome_created_at') or row.get('created_at')
        if current is None or timestamp_order(stamp) > timestamp_order(current[0]):
            actuals[key] = (stamp, row)
    for day in selected_days.splitlines():
        payload = candidate_choices(day, 'both')
        for slot in payload['slots']:
            attempts = {item['attempt_id']: item for item in slot['attempts']}
            latest_revision = (slot.get('current') or {}).get('revision_no')
            for event in slot.get('selection_history', []):
                attempt = attempts.get(event.get('attempt_id'), {})
                if attempt:
                    selected_attempts.add(event['attempt_id'])
                is_current = event.get('revision_no') == latest_revision
                actual_row = (actuals.get(tuple(event.get(name) for name in
                    ('trade_date', 'round', 'task', 'symbol'))) or (None, {}))[1] if is_current else {}
                actual_evidence = actual_row.get('outcome') or {}
                actual_provenance = actual_evidence.get('provenance') or {}
                actual_value = actual_evidence.get('actual_value', actual_evidence.get('value_numeric'))
                actual_label = actual_evidence.get('value_label')
                if event.get('task') == 'task2' and actual_label not in {'Up', 'Not Up'}:
                    reference = actual_evidence.get('reference_value')
                    if reference is not None and actual_value is not None:
                        actual_label = 'Up' if float(actual_value) > float(reference) else 'Not Up'
                history.append({**event,
                    'mode':attempt.get('mode'),
                    'selection_state':'current' if is_current else 'superseded',
                    'status':'PASS' if attempt else None,
                    'release_id':attempt.get('release_id'), 'snapshot_id':attempt.get('snapshot_id'),
                    'prediction':attempt.get('output'),
                    'actual':(actual_label if event.get('task') == 'task2' else actual_value) if is_current else None,
                    'actual_status':actual_row.get('outcome_status'),
                    'actual_finality':(actual_provenance.get('finality') or
                        ('final' if actual_row.get('outcome_status') == 'READY' else 'provisional')) if is_current and actual_evidence else None,
                    'actual_source':actual_provenance.get('source') or actual_evidence.get('actual_source'),
                    'actual_received_at':actual_provenance.get('received_at') or actual_evidence.get('actual_received_at')})
    history.sort(key=lambda row:(row.get('trade_date',''),row.get('round',''),row.get('task',''),
        row.get('symbol',''),row.get('revision_no',0)), reverse=True)
    timestamps = [stamp for row in history for stamp in (row.get('recorded_at'), row.get('candidate_at')) if stamp]
    return {'status':'ok', 'range':{'from':from_day,'through':through_day}, 'history':history,
        'source_updated_at':max(timestamps, default=None), 'selected_attempt_count':len(selected_attempts)}


def select_candidate(day, round_name, task, symbol, attempt_id, expected_revision, *, confirm=False, selected_by='user'):
    """Append a confirmed candidate change, guarded by a per-slot advisory lock and revision.

    selected_by is 'user' (a person chose it; automatic selection keeps it) or
    'auto' (the best-attempt rule chose it). Rows from before this column read as 'auto'."""
    if selected_by not in {'user','auto'}: raise ValueError('invalid candidate selected_by')
    parsed=date.fromisoformat(day)
    if parsed.isoformat()!=day or round_name not in {'morning','afternoon'} or task not in {'task2','task3'} or symbol not in {'ADVANC','KBANK'}:
        raise ValueError('invalid candidate slot')
    if confirm is not True: raise ValueError('candidate confirmation required')
    if type(expected_revision) is not int or expected_revision < 0: raise ValueError('invalid expected candidate revision')
    try: attempt_id=str(UUID(attempt_id))
    except (ValueError,TypeError,AttributeError) as error: raise ValueError('invalid candidate attempt id') from error
    event_id=str(uuid4())
    ensure_schema()
    slot_key=f'{day}/{round_name}/{task}/{symbol}'
    sql=("begin;\n"
        f"select pg_advisory_xact_lock(hashtextextended('cn340-candidate:{slot_key}',0));\n"
        "do $candidate$ declare current_revision integer; current_attempt uuid; current_by text; begin "
        f"select coalesce(max(revision_no),0) into current_revision from public.workbench_candidate_selection_events where trade_date='{day}' and round='{round_name}' and task='{task}' and symbol='{symbol}'; "
        f"if current_revision <> {expected_revision} then raise exception 'candidate_revision_conflict'; end if; "
        f"if not exists(select 1 from public.workbench_attempts where attempt_id='{attempt_id}' and status='PASS' "
        f"and slot->>'trade_date'='{day}' and slot->>'round'='{round_name}' and slot->>'task'='{task}' and slot->>'symbol'='{symbol}' "
        "and result->>'inference'='PASS' and jsonb_typeof(result->'output')='object') then "
        "raise exception 'candidate_attempt_not_found'; end if; "
        f"select attempt_id,coalesce(selected_by,'auto') into current_attempt,current_by from public.workbench_candidate_selection_events where trade_date='{day}' and round='{round_name}' and task='{task}' and symbol='{symbol}' order by revision_no desc limit 1; "
        f"if current_attempt is distinct from '{attempt_id}'::uuid or current_by is distinct from '{selected_by}' then "
        f"insert into public.workbench_candidate_selection_events(selection_event_id,trade_date,round,task,symbol,revision_no,attempt_id,selected_at,recorded_at,candidate_at,candidate_time_source,selected_by) "
        f"select '{event_id}','{day}','{round_name}','{task}','{symbol}',current_revision+1,'{attempt_id}',statement_timestamp(),statement_timestamp(),"
        "coalesce(nullif(result->>'prediction_output_at','')::timestamptz,nullif(result->>'attempt_finished_at','')::timestamptz,"
        "nullif(result->>'execution_finished_at','')::timestamptz),"
        "coalesce(result->>'prediction_time_source',case when result ? 'attempt_finished_at' then 'attempt_finished_at' "
        "when result ? 'execution_finished_at' then 'execution_finished_at' else 'recorded_at_fallback' end),"
        f"'{selected_by}' from public.workbench_attempts where attempt_id='{attempt_id}'; end if; end $candidate$;\n"
        "select json_build_object('trade_date',trade_date,'round',round,'task',task,'symbol',symbol,"
        "'revision_no',revision_no,'attempt_id',attempt_id,'selected_at',selected_at,'recorded_at',coalesce(recorded_at,selected_at),"
        "'candidate_at',candidate_at,'candidate_time_source',candidate_time_source,'selected_by',coalesce(selected_by,'auto')) "
        "from public.workbench_candidate_selection_events "
        f"where trade_date='{day}' and round='{round_name}' and task='{task}' and symbol='{symbol}' "
        "order by revision_no desc limit 1;\ncommit;")
    output=_psql(sql).splitlines()
    current=next((line for line in reversed(output) if line.startswith('{')),None)
    if current is None: raise RuntimeError('candidate selection readback failed')
    return json.loads(current)


# Data completeness of an attempt, from local_fallback.preflight's temporal_classification:
# made after the round's event cutoff (09:20 / 12:30) counts as complete.
COMPLETE_CLASSES = {'ROUND_AS_OF', 'LATE_ROUND_AS_OF', 'RETROSPECTIVE'}


def attempt_rank(attempt, deadline_at):
    """Sort key for the automatic choice: on time (before the deadline) first, then
    complete data over preliminary, then the newest."""
    made = attempt.get('prediction_output_at') or attempt.get('created_at') or ''
    try: on_time = datetime.fromisoformat(made) < datetime.fromisoformat(deadline_at)
    except (TypeError, ValueError): on_time = False
    complete = attempt.get('temporal_classification') in COMPLETE_CLASSES
    return (on_time, complete, made)


def describe_attempt(attempt, deadline_at):
    on_time, complete, made = attempt_rank(attempt, deadline_at)
    when = made[11:16] if len(made) >= 16 else '?'
    return f"{when} {'complete data' if complete else 'preliminary'}{'' if on_time else ', late'}"


def best_attempt(slot):
    attempts = [a for a in slot.get('attempts') or [] if a.get('output')]
    if not attempts: return None
    return max(attempts, key=lambda a: attempt_rank(a, slot['deadline_at']))


def auto_select_best(day, round_name='both'):
    """Make the best attempt the main prediction of every slot a person has not chosen.

    Best = made before the deadline, then complete data, then newest (attempt_rank).
    A person's choice (selected_by='user') is kept until they press Back to automatic.
    """
    from . import activity
    changes=[]
    for slot in candidate_choices(day, round_name)['slots']:
        current=slot['current']
        if current is not None and current.get('selected_by')=='user':
            continue
        best=best_attempt(slot)
        if best is None or (current is not None and current['attempt_id']==best['attempt_id']):
            continue
        try:
            changes.append(select_candidate(day, slot['round'], slot['task'], slot['symbol'], best['attempt_id'],
                                            current['revision_no'] if current else 0, confirm=True, selected_by='auto'))
            previous=next((a for a in slot['attempts'] if current and a['attempt_id']==current['attempt_id']),None)
            activity.log(f"Main prediction {activity.slot_label(slot)}: {describe_attempt(best, slot['deadline_at'])}"
                         + (f" (was {describe_attempt(previous, slot['deadline_at'])})" if previous else ""), 'ok')
        except Exception as error:  # e.g. a concurrent selection; report, keep the other slots
            changes.append({'round':slot['round'],'task':slot['task'],'symbol':slot['symbol'],
                            'error':str(error)[:200]})
    return changes


def restore_automatic(day, round_name, task, symbol):
    """Back to automatic: hand the slot back to the best-attempt rule now."""
    slot=next((row for row in candidate_choices(day, round_name)['slots']
               if row['task']==task and row['symbol']==symbol),None)
    if slot is None: raise ValueError('invalid candidate slot')
    best=best_attempt(slot)
    if best is None: raise ValueError('no successful prediction to select')
    current=slot['current']
    return select_candidate(day, round_name, task, symbol, best['attempt_id'],
                            current['revision_no'] if current else 0, confirm=True, selected_by='auto')


def mock_preview_readback(run_id):
    try: run_id=str(UUID(run_id))
    except (ValueError,TypeError,AttributeError) as error: raise ValueError('invalid run_id') from error
    rows=_psql("select json_build_object('delivery_id',d.delivery_id,'payload',d.payload,'payload_sha256',d.payload_sha256) "+
        "from public.workbench_delivery_outbox d join public.workbench_runs r on r.run_id=d.run_id "+
        f"where d.run_id='{run_id}' and d.source_mode='EXPERIMENTAL' and d.status='EXPERIMENTAL_HELD' and r.mode='PREVIEW'")
    items=[json.loads(line) for line in rows.splitlines() if line]
    if not items: raise ValueError('no selected experimental payloads for local mock readback')
    for item in items:
        payload=json.dumps(item['payload'],separators=(',',':'),sort_keys=True,allow_nan=False)
        _psql("insert into public.workbench_delivery_mock(delivery_id,payload,payload_sha256) values "+
              f"('{item['delivery_id']}','{_sql(payload)}'::jsonb,'{item['payload_sha256']}') on conflict(delivery_id) do nothing")
        observed=_psql(f"select payload_sha256 from public.workbench_delivery_mock where delivery_id='{item['delivery_id']}'")
        if observed!=item['payload_sha256']: raise RuntimeError('selected preview mock readback mismatch')
    return {'run_id':run_id,'mock_readback_count':len(items),'supabase_written':False}


def readiness(day,round_name,mode,tasks,symbols,input_policy='ROUND_AS_OF'):
    parsed=date.fromisoformat(day)
    if parsed.isoformat()!=day or round_name not in {'morning','afternoon','both'} or mode not in {'PREVIEW','HISTORICAL_REPLAY'}:
        raise ValueError('invalid readiness selection')
    if input_policy not in {'ROUND_AS_OF','LATEST_AVAILABLE'}: raise ValueError('invalid input policy')
    if (not isinstance(tasks,list) or not tasks or not all(isinstance(item,str) for item in tasks)
            or len(tasks)!=len(set(tasks)) or set(tasks)-{'task2','task3'}): raise ValueError('invalid task selection')
    if (not isinstance(symbols,list) or not symbols or not all(isinstance(item,str) for item in symbols)
            or len(symbols)!=len(set(symbols)) or set(symbols)-{'ADVANC','KBANK'}): raise ValueError('invalid symbol selection')
    selected_rounds=['morning','afternoon'] if round_name=='both' else [round_name]
    command=_preview_command(day,round_name,tasks,symbols,input_policy,mode,
                             datetime.now(THAI).isoformat(),readiness=True)
    try:
        results=_run_preview_command(command,day,round_name,tasks,symbols)
    except Exception as error:
        results=[_failed_slot(day,selected_round,task,symbol,str(error))
                 for selected_round in selected_rounds for task in tasks for symbol in symbols]
    for result in results:
        result['required_inputs']=result.get('required_inputs',[])
        diagnostics=result.get('input_diagnostics',[])
        result['readiness']=result.get('readiness') or (
            'BLOCKED' if result.get('inference')!='NOT_RUN' else
            'DEGRADED' if result.get('input_quality')=='DEGRADED' else 'GOOD')
        result['missing_inputs']=[item for item in diagnostics if item.get('status')!='READY'] or (
            result.get('reason') if result['readiness']=='BLOCKED' else None)
    return {'trade_date':day,'mode':mode,'slots':results,'counts':{key:sum(row.get('readiness')==key for row in results) for key in ('GOOD','DEGRADED','BLOCKED')},'verified_live_eligible':False}


def _insert_run(run_id, day, round_name, mode, tasks, symbols):
    return _psql("with inserted as (insert into public.workbench_runs(run_id,trade_date,round,mode,status,tasks,symbols) values "
          f"('{run_id}','{day}','{round_name}','{mode}','QUEUED','{json.dumps(tasks)}'::jsonb,'{json.dumps(symbols)}'::jsonb) on conflict(run_id) do nothing returning status) "
          f"select 'NEW:'||status from inserted union all select 'EXISTING:'||status "
          f"from public.workbench_runs where run_id='{run_id}' and not exists(select 1 from inserted)")


def _run(run_id, day, round_name, mode, tasks, symbols):
    if mode not in {'PREVIEW', 'HISTORICAL_REPLAY'}:
        raise LiveExecutionBlocked('LIVE runs are owned by their one-click coordinator')
    try:
        if _cancel_requested('workbench_runs','run_id',run_id):
            _psql(f"update public.workbench_runs set status='CANCELLED',finished_at=clock_timestamp() where run_id='{run_id}'")
            return
        if not _claim('workbench_runs','run_id',run_id):
            return
        run_started=datetime.now(THAI)
        local_policy=load_local_first_policy()
        model_slots={(slot.round,slot.task,slot.symbol):slot for slot in round_slots_for_date(
            date.fromisoformat(day),policy=load_round_policy())}
        _psql(f"update public.workbench_runs set started_at=coalesce(started_at,'{run_started.isoformat()}') where run_id='{run_id}'")
        existing=_psql("select coalesce(json_agg(json_build_array(slot->>'round',slot->>'task',slot->>'symbol')),'[]'::json) from public.workbench_attempts "+f"where run_id='{run_id}'")
        completed={tuple(item) for item in json.loads(existing or '[]')}
        cancelled=False
        persistence_errors=[]
        rounds = ['morning','afternoon'] if round_name == 'both' else [round_name]
        for selected_round in rounds:
            if _cancel_requested('workbench_runs','run_id',run_id):
                cancelled=True
                break
            pending=[(task,symbol) for task in tasks for symbol in symbols
                     if (selected_round,task,symbol) not in completed]
            if not pending:
                continue
            batch_started=datetime.now(THAI)
            batch_rows=[]
            batch_error=None
            try:
                # Normal runs prepare the selected slots together so shared input
                # history is loaded once for this round. Recovery keeps the old
                # per-slot execution behavior for already-partially-saved runs.
                if len(pending)==len(tasks)*len(symbols):
                    command=_preview_command(day,selected_round,tasks,symbols,'ROUND_AS_OF',mode,
                                             datetime.now(THAI).isoformat())
                    batch_rows=_run_preview_command(command,day,selected_round,tasks,symbols)
                else:
                    for task,symbol in pending:
                        command=_preview_command(day,selected_round,[task],[symbol],'ROUND_AS_OF',mode,
                                                 datetime.now(THAI).isoformat())
                        batch_rows.extend(_run_preview_command(command,day,selected_round,[task],[symbol]))
            except Exception as error:
                batch_error=str(error)
            batch_finished=datetime.now(THAI)
            for task,symbol in pending:
                key=(selected_round,task,symbol)
                row=next((item for item in batch_rows if item.get('round')==selected_round
                          and item.get('task')==task and item.get('symbol')==symbol),
                         _failed_slot(day,selected_round,task,symbol,
                                      batch_error or 'No diagnostics returned for this slot'))
                try:
                    attempt_started=datetime.fromisoformat(
                        row.get('execution_started_at','').replace('Z','+00:00')).astimezone(THAI)
                except (AttributeError,TypeError,ValueError):
                    attempt_started=batch_started
                try:
                    attempt_finished=datetime.fromisoformat(
                        row.get('execution_finished_at','').replace('Z','+00:00')).astimezone(THAI)
                except (AttributeError,TypeError,ValueError):
                    attempt_finished=batch_finished
                attempt_id=str(uuid5(UUID(run_id),f'{selected_round}/{task}/{symbol}'))
                deadline=local_policy.deadline_at(date.fromisoformat(day),selected_round)
                model_slot=model_slots.get(key)
                row.update(run_id=run_id,attempt_id=attempt_id,operational_policy_id=local_policy.policy_id,
                    run_started_at=run_started.isoformat(),attempt_started_at=attempt_started.isoformat(),
                    attempt_finished_at=attempt_finished.isoformat(),operational_deadline_at=deadline.isoformat(),
                    run_timing_status='ON_TIME' if attempt_started<deadline else 'LATE',
                    execution_mode='HISTORICAL_REPLAY' if mode=='HISTORICAL_REPLAY' else 'LOCAL_PREVIEW',
                    verified_live_eligible=False,hosted_delivery='NOT_SENT')
                if mode=='HISTORICAL_REPLAY': row['temporal_classification']='RETROSPECTIVE'
                elif model_slot and attempt_started>=deadline:
                    row['temporal_classification']='LATE_ROUND_AS_OF'
                _annotate_slot_execution(row)
                try:
                    _persist_preview_attempt(run_id,row,mode)
                    completed.add(key)
                except Exception as error:
                    persistence_errors.append(str(error)[:300])
            if _cancel_requested('workbench_runs','run_id',run_id):
                cancelled=True
                break
        final_status='CANCELLED' if cancelled or _cancel_requested('workbench_runs','run_id',run_id) else 'FAILED' if persistence_errors else 'COMPLETE'
        error_text=_sql('; '.join(persistence_errors)[:500]) if persistence_errors else ''
        _psql(f"update public.workbench_runs set status='{final_status}',finished_at=clock_timestamp(),error='{error_text}' where run_id='{run_id}'")
    except Exception as error:
        safe=str(error).replace("'","''")[:500]
        _psql(f"update public.workbench_runs set status='FAILED',finished_at=clock_timestamp(),error='{safe}' where run_id='{run_id}'")


def create(day, round_name, mode='PREVIEW', tasks=None, symbols=None, run_id=None):
    parsed=date.fromisoformat(day)
    if parsed.isoformat()!=day or round_name not in {'morning','afternoon','both'} or mode not in {'PREVIEW','HISTORICAL_REPLAY'}:
        raise ValueError('invalid workbench selection')
    tasks=['task2','task3'] if tasks is None else tasks
    symbols=['ADVANC','KBANK'] if symbols is None else symbols
    if (not isinstance(tasks,list) or not tasks or not all(isinstance(item,str) for item in tasks)
            or len(tasks)!=len(set(tasks))
            or set(tasks)-{'task2','task3'}): raise ValueError('invalid task selection')
    if (not isinstance(symbols,list) or not symbols or not all(isinstance(item,str) for item in symbols)
            or len(symbols)!=len(set(symbols))
            or set(symbols)-{'ADVANC','KBANK'}): raise ValueError('invalid symbol selection')
    if run_id is None:
        tasks=['task2','task3']
        symbols=['ADVANC','KBANK']
    try: run_id=str(UUID(run_id)) if run_id else str(uuid4())
    except (ValueError, TypeError, AttributeError) as error: raise ValueError('run_id must be a UUID') from error
    ensure_schema(); existing=_insert_run(run_id,day,round_name,mode,tasks,symbols)
    if existing.startswith('EXISTING:'):
        matches=_psql(f"select (trade_date='{day}' and round='{round_name}' and mode='{mode}' and tasks='{json.dumps(tasks)}'::jsonb and symbols='{json.dumps(symbols)}'::jsonb)::text from public.workbench_runs where run_id='{run_id}'")
        if matches!='true': raise ValueError('run_id already belongs to a different prediction request')
        status=existing.split(':',1)[1]
        if status in {'FAILED','INTERRUPTED','CANCELLED'}:
            _psql(f"update public.workbench_runs set status='QUEUED',finished_at=null,cancel_requested_at=null,recovery_note=concat_ws('; ',nullif(recovery_note,''),case when error is null then 'Retry requested' else 'Retry requested after: '||error end),error=null where run_id='{run_id}'")
            _submit('run',run_id,_run,run_id,day,round_name,mode,tasks,symbols)
            return {'run_id':run_id,'status':'QUEUED'}
        return {'run_id':run_id,'status':status}
    _submit('run',run_id,_run,run_id,day,round_name,mode,tasks,symbols)
    return {'run_id':run_id,'status':'QUEUED'}


def read(day=None, limit=100):
    if limit is not None and (type(limit) is not int or limit < 1): raise ValueError('invalid run history limit')
    where=f" where trade_date='{date.fromisoformat(day).isoformat()}'" if day else ''
    limit_sql=f' limit {limit}' if limit is not None else ''
    rows=_psql("select json_build_object('run_id',r.run_id,'trade_date',r.trade_date,'round',r.round,'mode',r.mode,'tasks',r.tasks,'symbols',r.symbols,'status',r.status,'created_at',r.created_at,'started_at',r.started_at,'finished_at',r.finished_at,'error',r.error,'recovery_note',r.recovery_note,'cancel_requested_at',r.cancel_requested_at,'attempts',coalesce((select json_agg(json_build_object('attempt_id',a.attempt_id,'slot',a.slot,'status',a.status,'result',a.result,'created_at',a.created_at) order by a.created_at) from public.workbench_attempts a where a.run_id=r.run_id),'[]'::json)) from public.workbench_runs r"+where+" order by created_at desc"+limit_sql)
    return [json.loads(line) for line in rows.splitlines() if line]


def cancel(kind, entity_id):
    if kind not in {'run','fetch','one-click'}: raise ValueError('unknown workbench job type')
    try: entity_id=str(UUID(entity_id))
    except (ValueError, TypeError, AttributeError) as error: raise ValueError('job id must be a UUID') from error
    table,key={'run':('workbench_runs','run_id'),'fetch':('workbench_data_jobs','job_id'),
              'one-click':('workbench_one_click_jobs','job_id')}[kind]
    ensure_schema()
    status=_psql(f"update public.{table} set cancel_requested_at=clock_timestamp(),status=case when status in ('QUEUED','RECOVERING') then 'CANCELLED' else 'CANCELLING' end,finished_at=case when status in ('QUEUED','RECOVERING') then clock_timestamp() else finished_at end where {key}='{entity_id}' and status in ('QUEUED','RECOVERING','RUNNING') returning status")
    if not status: raise ValueError('job is not cancellable in its current state')
    if kind=='one-click':
        children=_psql(f"select json_build_object('fetch_job_id',fetch_job_id,'run_id',run_id) from public.workbench_one_click_jobs where job_id='{entity_id}'")
        if children:
            child=json.loads(children)
            _psql(f"update public.workbench_data_jobs set cancel_requested_at=clock_timestamp() where job_id='{child['fetch_job_id']}' and status in ('QUEUED','RUNNING')")
            _psql(f"update public.workbench_runs set cancel_requested_at=clock_timestamp() where run_id='{child['run_id']}' and status in ('QUEUED','RUNNING')")
    return {'id':entity_id,'status':status}


def recover(*, startup=True):
    """Resume durable queued or interrupted jobs once per backend process."""
    ensure_schema()
    recovered={'runs':0,'fetch_jobs':0,'cancelled':0}
    for kind,table,key in (('run','workbench_runs','run_id'),('fetch','workbench_data_jobs','job_id')):
        child_guard=(" and not exists(select 1 from public.workbench_one_click_jobs c where c.run_id=workbench_runs.run_id and c.status in ('QUEUED','RUNNING'))" if kind=='run' else
                     " and not exists(select 1 from public.workbench_one_click_jobs c where c.fetch_job_id=workbench_data_jobs.job_id and c.status in ('QUEUED','RUNNING'))")
        rows=_psql(f"select json_build_object('id',{key},'status',status,'cancel_requested_at',cancel_requested_at) from public.{table} where status in ('QUEUED','RUNNING','RECOVERING','CANCELLING')"+child_guard+" order by created_at")
        for row in (json.loads(line) for line in rows.splitlines() if line):
            entity_id=row['id']
            with _LOCK: scheduled=(kind,entity_id) in _SCHEDULED
            if scheduled: continue
            if row['status'] in {'RUNNING','RECOVERING'} and not startup: continue
            if row['cancel_requested_at'] is not None or row['status']=='CANCELLING':
                _psql(f"update public.{table} set status='CANCELLED',finished_at=clock_timestamp(),recovery_note=concat_ws('; ',nullif(recovery_note,''),'Cancellation finalized during recovery') where {key}='{entity_id}'")
                recovered['cancelled']+=1
                continue
            if row['status'] in {'RUNNING','RECOVERING'}:
                _psql(f"update public.{table} set status='QUEUED',finished_at=null,recovery_note=concat_ws('; ',nullif(recovery_note,''),'Resumed after backend restart') where {key}='{entity_id}'")
            if kind=='run':
                payload=_psql(f"select json_build_object('trade_date',trade_date,'round',round,'mode',mode,'tasks',tasks,'symbols',symbols) from public.workbench_runs where run_id='{entity_id}'")
                data=json.loads(payload)
                if data['mode'] == 'LIVE':
                    # LIVE children never enter the experimental preview executor.
                    _psql(f"update public.workbench_runs set status='INTERRUPTED',recovery_note='LIVE coordinator failed; retry the original one-click job' where run_id='{entity_id}'")
                    continue
                if _submit('run',entity_id,_run,entity_id,data['trade_date'],data['round'],data['mode'],data['tasks'],data['symbols']): recovered['runs']+=1
            else:
                payload=_psql(f"select json_build_object('trade_date',trade_date,'round',round,'mode',mode,'tasks',tasks,'symbols',symbols,'sources',sources) from public.workbench_data_jobs where job_id='{entity_id}'")
                data=json.loads(payload)
                if _submit('fetch',entity_id,_fetch_data,entity_id,data['trade_date'],data['round'],data['mode'],data['tasks'],data['symbols'],data['sources']): recovered['fetch_jobs']+=1
    rows=_psql("select json_build_object('id',job_id,'status',status) from public.workbench_one_click_jobs where status in ('QUEUED','RUNNING') order by created_at")
    resumed=0
    for row in (json.loads(line) for line in rows.splitlines() if line):
        job_id=row['id']
        with _LOCK: scheduled=('one-click',job_id) in _SCHEDULED
        if scheduled: continue
        if row['status']=='RUNNING' and not startup: continue
        _psql(f"update public.workbench_one_click_jobs set status='QUEUED',stage='RECOVERING' where job_id='{job_id}' and status='RUNNING'")
        if _submit('one-click',job_id,_run_one_click,job_id): resumed+=1
    if resumed: recovered['one_click_jobs']=resumed
    return recovered


def health():
    try:
        recovery={}
        counts=json.loads(_psql("select json_build_object('runs_queued',(select count(*) from public.workbench_runs where status in ('QUEUED','RECOVERING')),'runs_running',(select count(*) from public.workbench_runs where status in ('RUNNING','CANCELLING')),'fetch_queued',(select count(*) from public.workbench_data_jobs where status in ('QUEUED','RECOVERING')),'fetch_running',(select count(*) from public.workbench_data_jobs where status in ('RUNNING','CANCELLING')),'runs_interrupted',(select count(*) from public.workbench_runs where status='INTERRUPTED'),'fetch_interrupted',(select count(*) from public.workbench_data_jobs where status='INTERRUPTED'))"))
        with _LOCK: active=[{'kind':kind,'id':entity_id} for kind,entity_id in sorted(_ACTIVE)]
        return {'backend':'AVAILABLE','database':'AVAILABLE','worker_active':active,'recovery':recovery,**counts}
    except Exception as error:
        return {'backend':'AVAILABLE','database':'UNAVAILABLE','reason':str(error)[:300]}


def export(day=None, format='json'):
    if format not in {'json','csv'}: raise ValueError('format must be json or csv')
    runs=read(day,limit=None);jobs=read_fetch(day,limit=None)
    if format=='json': return json.dumps({'runs':runs,'fetch_jobs':jobs},default=str,ensure_ascii=False,indent=2)
    output_stream=StringIO();writer=csv.writer(output_stream,quoting=csv.QUOTE_ALL,lineterminator='\n')
    writer.writerow(('run_id','attempt_id','trade_date','round','task','symbol','mode','run_status','inference_status','readiness','release_id','snapshot_id','output','warnings','source_provenance','required_inputs','result_json','created_at'))
    for run in runs:
        for attempt in run['attempts']:
            result=attempt['result'];slot=attempt['slot'];model_output=result.get('output') or {}
            writer.writerow((run['run_id'],attempt['attempt_id'],run['trade_date'],slot.get('round'),slot.get('task'),slot.get('symbol'),run['mode'],run['status'],attempt['status'],result.get('readiness') or result.get('input_quality'),result.get('release_id'),result.get('snapshot_id'),json.dumps(model_output,ensure_ascii=False),json.dumps([result.get('warning'),result.get('reason'),model_output.get('input_warning')],ensure_ascii=False),json.dumps(result.get('source_provenance'),ensure_ascii=False),json.dumps(result.get('required_inputs'),ensure_ascii=False),json.dumps(result,ensure_ascii=False),attempt['created_at']))
    return output_stream.getvalue()
