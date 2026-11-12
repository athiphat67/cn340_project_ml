-- Additive mirror for immutable Local-First history. Does not alter LIVE ledgers.
begin;

create table if not exists public.local_first_sync_envelopes (
    sync_id uuid primary key,
    trade_date date not null,
    source_mode text not null,
    payload jsonb not null,
    payload_sha256 text not null check (payload_sha256 ~ '^[0-9a-f]{64}$'),
    server_received_at timestamptz not null default clock_timestamp()
);
create table if not exists public.local_first_prediction_runs (
    run_id uuid primary key,
    trade_date date not null,
    payload jsonb not null,
    server_received_at timestamptz not null default clock_timestamp()
);
create table if not exists public.local_first_prediction_attempts (
    attempt_id uuid primary key,
    run_id uuid not null references public.local_first_prediction_runs(run_id),
    payload jsonb not null,
    server_received_at timestamptz not null default clock_timestamp()
);
create table if not exists public.local_first_candidate_events (
    selection_event_id uuid primary key,
    trade_date date not null,
    round text not null check (round in ('morning','afternoon')),
    task text not null check (task in ('task2','task3')),
    symbol text not null check (symbol in ('ADVANC','KBANK')),
    revision_no integer not null check (revision_no > 0),
    attempt_id uuid not null references public.local_first_prediction_attempts(attempt_id),
    payload jsonb not null,
    server_received_at timestamptz not null default clock_timestamp(),
    unique(trade_date,round,task,symbol,revision_no)
);

alter table public.local_first_sync_envelopes enable row level security;
revoke all on public.local_first_sync_envelopes from public, anon, authenticated, service_role;
alter table public.local_first_prediction_runs enable row level security;
alter table public.local_first_prediction_attempts enable row level security;
alter table public.local_first_candidate_events enable row level security;
revoke all on public.local_first_prediction_runs, public.local_first_prediction_attempts,
    public.local_first_candidate_events from public, anon, authenticated, service_role;

create or replace function public.sync_local_first_envelope(
    p_sync_id uuid, p_trade_date date, p_source_mode text, p_payload jsonb, p_payload_sha256 text)
returns jsonb language plpgsql security definer set search_path=pg_catalog,public as $$
declare saved public.local_first_sync_envelopes%rowtype; item jsonb; existing jsonb;
begin
    if p_sync_id is null or p_trade_date is null or p_source_mode is null
       or p_source_mode not in ('PREVIEW','HISTORICAL_REPLAY','LIVE','MIXED') or p_payload is null
       or p_payload_sha256 is null or p_payload_sha256 !~ '^[0-9a-f]{64}$' then
        raise exception 'invalid local-first sync envelope' using errcode='22023';
    end if;
    insert into public.local_first_sync_envelopes(sync_id,trade_date,source_mode,payload,payload_sha256)
      values(p_sync_id,p_trade_date,p_source_mode,p_payload,p_payload_sha256)
      on conflict(sync_id) do nothing;
    select * into saved from public.local_first_sync_envelopes where sync_id=p_sync_id for share;
    if saved.trade_date<>p_trade_date or saved.source_mode<>p_source_mode
       or saved.payload_sha256<>p_payload_sha256 or saved.payload<>p_payload then
        raise exception 'local-first sync identity payload conflict' using errcode='23505';
    end if;
    for item in select value from jsonb_array_elements(coalesce(p_payload->'runs','[]'::jsonb)) loop
      insert into public.local_first_prediction_runs(run_id,trade_date,payload)
        values((item->>'run_id')::uuid,(item->>'trade_date')::date,item) on conflict(run_id) do nothing;
      select payload into existing from public.local_first_prediction_runs where run_id=(item->>'run_id')::uuid;
      if existing<>item then raise exception 'local-first run payload conflict' using errcode='23505'; end if;
    end loop;
    for item in select value from jsonb_array_elements(coalesce(p_payload->'attempts','[]'::jsonb)) loop
      insert into public.local_first_prediction_attempts(attempt_id,run_id,payload)
        values((item->>'attempt_id')::uuid,(item->>'run_id')::uuid,item) on conflict(attempt_id) do nothing;
      select payload into existing from public.local_first_prediction_attempts where attempt_id=(item->>'attempt_id')::uuid;
      if existing<>item then raise exception 'local-first attempt payload conflict' using errcode='23505'; end if;
    end loop;
    for item in select value from jsonb_array_elements(coalesce(p_payload->'selection_events','[]'::jsonb)) loop
      insert into public.local_first_candidate_events(selection_event_id,trade_date,round,task,symbol,revision_no,attempt_id,payload)
        values((item->>'selection_event_id')::uuid,(item->>'trade_date')::date,item->>'round',item->>'task',
          item->>'symbol',(item->>'revision_no')::integer,(item->>'attempt_id')::uuid,item)
        on conflict(selection_event_id) do nothing;
      select payload into existing from public.local_first_candidate_events where selection_event_id=(item->>'selection_event_id')::uuid;
      if existing<>item then raise exception 'local-first candidate payload conflict' using errcode='23505'; end if;
    end loop;
    return jsonb_build_object('sync_id',saved.sync_id,'trade_date',saved.trade_date,
      'source_mode',saved.source_mode,'payload',saved.payload,'payload_sha256',saved.payload_sha256,
      'server_received_at',saved.server_received_at);
end $$;

revoke all on function public.sync_local_first_envelope(uuid,date,text,jsonb,text) from public, anon, authenticated;
grant execute on function public.sync_local_first_envelope(uuid,date,text,jsonb,text) to service_role;

commit;
