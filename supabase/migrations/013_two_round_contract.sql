-- Additive two-round ledger. Repository-only until separately approved for application.
begin;

-- Keep provider retrieval distinct from when the row was recorded in this database.
alter table public.daily_market_history
    add column if not exists recorded_at timestamptz not null default clock_timestamp();

create table public.prediction_round_slots (
    contract_version text not null,
    trade_date date not null,
    symbol text not null check (symbol in ('ADVANC','KBANK')),
    task text not null check (task in ('task2','task3')),
    round text not null check (round in ('morning','afternoon')),
    target_definition_id text not null,
    calendar_version text not null,
    readiness_state text not null check (readiness_state in ('READY','PENDING_HANDOFF','BLOCKED')),
    readiness_reason text,
    updated_at timestamptz not null default clock_timestamp(),
    primary key (contract_version,trade_date,symbol,task,round),
    check ((readiness_state='READY' and readiness_reason is null)
        or (readiness_state in ('PENDING_HANDOFF','BLOCKED')
            and readiness_reason is not null and length(trim(readiness_reason))>0)),
    check (target_definition_id=case task||'/'||round
        when 'task2/morning' then 'task2-morning-open-to-morning-close-v1'
        when 'task2/afternoon' then 'task2-afternoon-open-to-official-close-v1'
        when 'task3/morning' then 'task3-morning-close-1230-thb-v1'
        when 'task3/afternoon' then 'task3-official-daily-close-thb-v1' end)
);

create table public.prediction_round_attempts (
    attempt_id uuid primary key,
    request_key uuid not null unique,
    request_payload jsonb not null,
    contract_version text not null,
    trade_date date not null,
    symbol text not null,
    task text not null,
    round text not null,
    revision_no integer not null check (revision_no >= 0),
    supersedes_attempt_id uuid,
    release_id text,
    release_state text not null check (release_state in ('READY','PENDING_HANDOFF','BLOCKED')),
    release_reason text,
    input_state text not null check (input_state in ('READY','PENDING','BLOCKED','UNKNOWN')),
    execution_status text not null check (execution_status in
        ('SCHEDULED','SUCCEEDED','FAILED','DEADLINE_MISSED','LATE')),
    execution_mode text not null check (execution_mode in ('LIVE','REPLAY','MANUAL_RECOVERY')),
    event_cutoff_at timestamptz not null,
    receipt_cutoff_at timestamptz not null,
    inference_start_at timestamptz not null,
    deadline_at timestamptz not null,
    issued_at timestamptz not null,
    input_snapshot_id text,
    audit jsonb not null,
    prediction_label text,
    probability_up double precision,
    predicted_close numeric,
    created_at timestamptz not null default clock_timestamp(),
    unique(contract_version,trade_date,symbol,task,round,revision_no),
    unique(contract_version,trade_date,symbol,task,round,attempt_id),
    foreign key(contract_version,trade_date,symbol,task,round)
        references public.prediction_round_slots,
    foreign key(contract_version,trade_date,symbol,task,round,supersedes_attempt_id)
        references public.prediction_round_attempts(contract_version,trade_date,symbol,task,round,attempt_id),
    check (event_cutoff_at <= receipt_cutoff_at and receipt_cutoff_at < deadline_at
        and inference_start_at < deadline_at
        and (execution_status<>'SUCCEEDED' or (issued_at>=inference_start_at and issued_at<deadline_at))
        and (execution_status<>'LATE' or issued_at>=deadline_at)),
    check (date(event_cutoff_at at time zone 'Asia/Bangkok')=trade_date
        and date(receipt_cutoff_at at time zone 'Asia/Bangkok')=trade_date
        and date(inference_start_at at time zone 'Asia/Bangkok')=trade_date
        and date(deadline_at at time zone 'Asia/Bangkok')=trade_date
        and (round<>'morning' or ((event_cutoff_at at time zone 'Asia/Bangkok')::time <= time '09:20'
          and (receipt_cutoff_at at time zone 'Asia/Bangkok')::time <= time '09:20'
          and (inference_start_at at time zone 'Asia/Bangkok')::time = time '09:22'
          and (deadline_at at time zone 'Asia/Bangkok')::time = time '09:30'))
        and (round<>'afternoon' or ((event_cutoff_at at time zone 'Asia/Bangkok')::time <= time '12:30'
          and (receipt_cutoff_at at time zone 'Asia/Bangkok')::time <= time '12:50'
          and (inference_start_at at time zone 'Asia/Bangkok')::time = time '12:52'
          and (deadline_at at time zone 'Asia/Bangkok')::time = time '13:00'))),
    check (jsonb_typeof(audit)='object'
        and audit ?& array['snapshot_id','coverage','source_provenance','execution_mode']
        and audit->>'execution_mode'=execution_mode
        and jsonb_typeof(audit->'coverage')='array'
        and jsonb_typeof(audit->'source_provenance')='array'),
    check (execution_status<>'SUCCEEDED' or (release_state='READY' and input_state='READY'
        and release_id is not null and length(trim(release_id))>0
        and input_snapshot_id is not null and length(trim(input_snapshot_id))>0
        and audit->>'snapshot_id' is not distinct from input_snapshot_id)),
    check ((execution_status='SUCCEEDED' and
          ((task='task2' and prediction_label is not null and prediction_label in ('Up','Not Up') and
              (probability_up is null or (probability_up >= 0 and probability_up <= 1 and probability_up < 'Infinity'::float8))
              and predicted_close is null)
           or (task='task3' and prediction_label is null and probability_up is null
              and predicted_close is not null and predicted_close > 0 and predicted_close < 'Infinity'::numeric)))
        or (execution_status<>'SUCCEEDED' and prediction_label is null
            and probability_up is null and predicted_close is null)),
    check (supersedes_attempt_id is null or supersedes_attempt_id<>attempt_id)
);

create table public.prediction_round_outcomes (
    contract_version text not null,
    trade_date date not null,
    symbol text not null check (symbol in ('ADVANC','KBANK')),
    task text not null check (task in ('task2','task3')),
    round text not null check (round in ('morning','afternoon')),
    target_definition_id text not null,
    outcome_kind text not null,
    value_label text,
    value_numeric numeric,
    actual_value numeric not null check (actual_value>0 and actual_value<'Infinity'::numeric),
    reference_kind text,
    reference_value numeric,
    provenance jsonb not null check (jsonb_typeof(provenance)='object'
        and provenance ?& array['source','received_at','content_hash','finality','policy_version']
        and coalesce(provenance->>'source','')<>''
        and coalesce(provenance->>'content_hash','') ~ '^[A-Fa-f0-9]{64}$'
        and provenance->>'policy_version' is not distinct from 'cn340-two-round-v1'
        and provenance->>'finality' is not distinct from 'final'
        and provenance->'actual_approved' is not distinct from 'true'::jsonb
        and coalesce(provenance->>'received_at','') ~ '([Zz]|[+-][0-9]{2}:[0-9]{2})$'),
    created_at timestamptz not null default clock_timestamp(),
    primary key(contract_version,trade_date,symbol,task,round),
    foreign key(contract_version,trade_date,symbol,task,round)
        references public.prediction_round_slots,
    check ((task='task2' and value_label is not null and value_label in ('Up','Not Up') and value_numeric is null
            and reference_kind=case round when 'morning' then 'first_eligible_morning_open'
                when 'afternoon' then 'approved_afternoon_open' end
            and reference_value is not null
            and provenance->'reference_approved' is not distinct from 'true'::jsonb
            and coalesce(provenance->>'reference_source','')<>''
            and coalesce(provenance->>'reference_content_hash','') ~ '^[A-Fa-f0-9]{64}$'
            and value_label=case when actual_value>reference_value then 'Up' else 'Not Up' end)
        or (task='task3' and value_label is null and value_numeric=actual_value and value_numeric>0
            and reference_kind is null and reference_value is null)),
    check (reference_value is null or (reference_value>0 and reference_value<'Infinity'::numeric)),
    check (provenance->>'finality' is not null and provenance->>'finality'='final')
);

create index prediction_round_attempt_history_idx on public.prediction_round_attempts
    (contract_version,trade_date,symbol,task,round,revision_no desc);
create index prediction_round_outcome_date_idx on public.prediction_round_outcomes
    (contract_version,trade_date,symbol,task,round);

alter table public.prediction_round_slots enable row level security;
alter table public.prediction_round_attempts enable row level security;
alter table public.prediction_round_outcomes enable row level security;
create policy prediction_round_slots_service_read on public.prediction_round_slots
    for select to service_role using (true);
create policy prediction_round_attempts_service_read on public.prediction_round_attempts
    for select to service_role using (true);
create policy prediction_round_outcomes_service_read on public.prediction_round_outcomes
    for select to service_role using (true);
revoke all on public.prediction_round_slots, public.prediction_round_attempts,
    public.prediction_round_outcomes from public,anon,authenticated;
grant select on public.prediction_round_slots, public.prediction_round_attempts,
    public.prediction_round_outcomes to service_role;

create or replace function public.record_prediction_round_attempt(p_request jsonb)
returns jsonb language plpgsql security definer set search_path=pg_catalog,public as $$
declare
    r record;
    a record;
    found_request public.prediction_round_attempts%rowtype;
    next_revision integer;
    saved public.prediction_round_attempts%rowtype;
begin
    if jsonb_typeof(p_request)<>'object' or not (p_request ?& array['request_key','attempt_id','slot','attempt'])
       or jsonb_typeof(p_request->'slot')<>'object' or jsonb_typeof(p_request->'attempt')<>'object' then
        raise exception 'invalid round attempt request' using errcode='22023';
    end if;
    if (p_request->>'request_key') !~* '^[0-9a-f-]{36}$' or (p_request->>'attempt_id') !~* '^[0-9a-f-]{36}$' then
        raise exception 'invalid request UUID' using errcode='22023';
    end if;
    if jsonb_typeof(p_request->'attempt'->'audit')<>'object'
       or jsonb_typeof(p_request->'attempt'->'audit'->'coverage')<>'array'
       or jsonb_typeof(p_request->'attempt'->'audit'->'source_provenance')<>'array'
       or (p_request->'attempt'->'audit'->>'execution_mode') is distinct from p_request->'attempt'->>'execution_mode' then
        raise exception 'invalid round audit' using errcode='22023';
    end if;
    select s.* into r from jsonb_to_record(p_request->'slot') as s(
        contract_version text, trade_date date, symbol text, task text, round text,
        target_definition_id text, calendar_version text, readiness_state text, readiness_reason text);
    if r.contract_version<>'cn340-two-round-v1' or r.trade_date is null or r.symbol not in ('ADVANC','KBANK')
       or r.task not in ('task2','task3') or r.round not in ('morning','afternoon') then
        raise exception 'invalid round slot identity' using errcode='22023';
    end if;
    if r.readiness_state is distinct from p_request->'attempt'->>'release_state'
       or r.readiness_reason is distinct from p_request->'attempt'->>'release_reason' then
        raise exception 'slot and attempt readiness disagree' using errcode='23514';
    end if;
    perform pg_advisory_xact_lock(hashtextextended(concat_ws('|',r.contract_version,r.trade_date,r.symbol,r.task,r.round),0));
    select * into found_request from public.prediction_round_attempts where request_key=(p_request->>'request_key')::uuid;
    if found_request.attempt_id is not null then
        if found_request.request_payload<>p_request then
            raise exception 'request key reused for another slot' using errcode='23505';
        end if;
        return to_jsonb(found_request);
    end if;
    insert into public.prediction_round_slots(contract_version,trade_date,symbol,task,round,
        target_definition_id,calendar_version,readiness_state,readiness_reason)
    values(r.contract_version,r.trade_date,r.symbol,r.task,r.round,r.target_definition_id,
        r.calendar_version,r.readiness_state,r.readiness_reason)
    on conflict(contract_version,trade_date,symbol,task,round) do update set
        readiness_state=excluded.readiness_state,readiness_reason=excluded.readiness_reason,updated_at=clock_timestamp()
    where prediction_round_slots.target_definition_id=excluded.target_definition_id
      and prediction_round_slots.calendar_version=excluded.calendar_version;
    if not found then raise exception 'slot contract changed' using errcode='23514'; end if;
    select coalesce(max(revision_no)+1,0) into next_revision from public.prediction_round_attempts
      where contract_version=r.contract_version and trade_date=r.trade_date and symbol=r.symbol and task=r.task and round=r.round;
    select * into a from jsonb_to_record(p_request->'attempt') as a(
        release_id text,release_state text,release_reason text,input_state text,execution_status text,
        execution_mode text,event_cutoff_at timestamptz,receipt_cutoff_at timestamptz,
        inference_start_at timestamptz,deadline_at timestamptz,issued_at timestamptz,input_snapshot_id text,
        audit jsonb,prediction_label text,probability_up double precision,predicted_close numeric);
    insert into public.prediction_round_attempts(attempt_id,request_key,request_payload,contract_version,trade_date,symbol,task,round,
        revision_no,supersedes_attempt_id,release_id,release_state,release_reason,input_state,execution_status,
        execution_mode,event_cutoff_at,receipt_cutoff_at,inference_start_at,deadline_at,issued_at,input_snapshot_id,
        audit,prediction_label,probability_up,predicted_close)
    values((p_request->>'attempt_id')::uuid,(p_request->>'request_key')::uuid,p_request,r.contract_version,r.trade_date,
        r.symbol,r.task,r.round,next_revision,
        (select attempt_id from public.prediction_round_attempts where contract_version=r.contract_version
          and trade_date=r.trade_date and symbol=r.symbol and task=r.task and round=r.round
          order by revision_no desc limit 1), a.release_id,a.release_state,a.release_reason,
        a.input_state,a.execution_status,a.execution_mode,a.event_cutoff_at,a.receipt_cutoff_at,
        a.inference_start_at,a.deadline_at,a.issued_at,a.input_snapshot_id,a.audit,
        a.prediction_label,a.probability_up,a.predicted_close) returning * into saved;
    return to_jsonb(saved);
end $$;
revoke all on function public.record_prediction_round_attempt(jsonb) from public,anon,authenticated;
revoke all on function public.record_prediction_round_attempt(jsonb) from service_role;
grant execute on function public.record_prediction_round_attempt(jsonb) to service_role;

create or replace function public.record_prediction_round_outcome(p_outcome jsonb)
returns jsonb language plpgsql security definer set search_path=pg_catalog,public as $$
declare
    o public.prediction_round_outcomes%rowtype;
    existing public.prediction_round_outcomes%rowtype;
begin
    if jsonb_typeof(p_outcome)<>'object' or not (p_outcome ?& array[
        'contract_version','trade_date','symbol','task','round','target_definition_id','outcome_kind',
        'actual_value','value_label','value_numeric','reference_kind','reference_value','provenance']) then
        raise exception 'invalid round outcome request' using errcode='22023';
    end if;
    select * into o from jsonb_populate_record(null::public.prediction_round_outcomes,p_outcome);
    if o.contract_version is distinct from 'cn340-two-round-v1'
       or o.target_definition_id is distinct from (case o.task||'/'||o.round
          when 'task2/morning' then 'task2-morning-open-to-morning-close-v1'
          when 'task2/afternoon' then 'task2-afternoon-open-to-official-close-v1'
          when 'task3/morning' then 'task3-morning-close-1230-thb-v1'
          when 'task3/afternoon' then 'task3-official-daily-close-thb-v1' else null end)
       or o.outcome_kind is distinct from (case o.task||'/'||o.round
          when 'task2/morning' then 'morning_terminal_close_1230'
          when 'task2/afternoon' then 'official_daily_close_including_auction'
          when 'task3/morning' then 'morning_terminal_close_1230'
          when 'task3/afternoon' then 'official_daily_close_including_auction' else null end)
       or o.provenance->>'finality' is distinct from 'final'
       or o.provenance->>'policy_version' is distinct from o.contract_version
       or o.provenance->'actual_approved' is distinct from 'true'::jsonb
       or (o.task='task2' and (o.provenance->'reference_approved' is distinct from 'true'::jsonb
           or coalesce(o.provenance->>'reference_source','')=''
           or coalesce(o.provenance->>'reference_content_hash','') !~ '^[A-Fa-f0-9]{64}$'
           or coalesce(o.provenance->>'reference_received_at','')=''
           or o.provenance->>'reference_received_at' !~ '([Zz]|[+-][0-9]{2}:[0-9]{2})$'
           or (o.provenance->>'reference_received_at')::timestamptz >
              ((o.trade_date + case when o.round='morning' then time '09:20' else time '12:50' end)
               at time zone 'Asia/Bangkok')))
       or extract(year from o.trade_date)<>2026
       or extract(isodow from o.trade_date) in (6,7)
       or o.trade_date=any(array[date '2026-01-01',date '2026-01-02',date '2026-03-03',
          date '2026-04-06',date '2026-04-13',date '2026-04-14',date '2026-04-15',
          date '2026-05-01',date '2026-05-04',date '2026-06-01',date '2026-06-03',
          date '2026-07-28',date '2026-07-29',date '2026-08-12',date '2026-10-13',
          date '2026-10-16',date '2026-10-23',date '2026-12-07',date '2026-12-10',date '2026-12-31'])
       or coalesce(o.provenance->>'source','')=''
       or coalesce(o.provenance->>'content_hash','') !~ '^[A-Fa-f0-9]{64}$'
       or coalesce(o.provenance->>'received_at','') !~ '([Zz]|[+-][0-9]{2}:[0-9]{2})$'
       or not (o.provenance ?& array['source','received_at','content_hash','finality','policy_version'])
       or (o.provenance->>'received_at')::timestamptz <=
            ((o.trade_date + case when o.outcome_kind='morning_terminal_close_1230'
                then time '12:30' else time '16:30' end) at time zone 'Asia/Bangkok') then
        raise exception 'round outcome violates target or provenance contract' using errcode='23514';
    end if;
    insert into public.prediction_round_slots(contract_version,trade_date,symbol,task,round,
        target_definition_id,calendar_version,readiness_state,readiness_reason)
    values(o.contract_version,o.trade_date,o.symbol,o.task,o.round,o.target_definition_id,
        'set-reviewed-2026-11-08','PENDING_HANDOFF','model_handoff_missing')
    on conflict(contract_version,trade_date,symbol,task,round) do nothing;
    if not exists (select 1 from public.prediction_round_slots s where
       (s.contract_version,s.trade_date,s.symbol,s.task,s.round)=(o.contract_version,o.trade_date,o.symbol,o.task,o.round)
       and s.target_definition_id=o.target_definition_id and s.calendar_version='set-reviewed-2026-11-08') then
        raise exception 'round outcome has no matching slot' using errcode='23503';
    end if;
    insert into public.prediction_round_outcomes(contract_version,trade_date,symbol,task,round,target_definition_id,
        outcome_kind,value_label,value_numeric,actual_value,reference_kind,reference_value,provenance)
    values(o.contract_version,o.trade_date,o.symbol,o.task,o.round,o.target_definition_id,o.outcome_kind,
        o.value_label,o.value_numeric,o.actual_value,o.reference_kind,o.reference_value,o.provenance)
    on conflict(contract_version,trade_date,symbol,task,round) do nothing;
    select * into existing from public.prediction_round_outcomes where
      (contract_version,trade_date,symbol,task,round)=(o.contract_version,o.trade_date,o.symbol,o.task,o.round);
    if (existing.target_definition_id,existing.outcome_kind,existing.value_label,existing.value_numeric,
        existing.actual_value,existing.reference_kind,existing.reference_value,existing.provenance)
       is distinct from (o.target_definition_id,o.outcome_kind,o.value_label,o.value_numeric,
        o.actual_value,o.reference_kind,o.reference_value,o.provenance) then
        raise exception 'conflicting final round outcome already exists' using errcode='23505';
    end if;
    return jsonb_build_object('contract_version',existing.contract_version,'trade_date',existing.trade_date,
        'symbol',existing.symbol,'task',existing.task,'round',existing.round,'status','recorded');
end $$;
revoke all on function public.record_prediction_round_outcome(jsonb) from public,anon,authenticated;
revoke all on function public.record_prediction_round_outcome(jsonb) from service_role;
grant execute on function public.record_prediction_round_outcome(jsonb) to service_role;

commit;
