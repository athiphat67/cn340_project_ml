-- Append-only Actual revisions for the Local-First read model.
begin;

create table if not exists public.local_first_outcomes (
    outcome_id uuid primary key,
    resolution_key text not null unique,
    trade_date date not null,
    payload jsonb not null,
    server_received_at timestamptz not null default clock_timestamp()
);
create index if not exists local_first_outcomes_date_idx
    on public.local_first_outcomes(trade_date, outcome_id);
alter table public.local_first_outcomes enable row level security;
revoke all on public.local_first_outcomes from public, anon, authenticated, service_role;
grant select on public.local_first_outcomes to service_role;

create or replace function public.mirror_local_first_outcomes()
returns trigger language plpgsql security definer set search_path=pg_catalog,public as $$
declare item jsonb; existing jsonb;
begin
    for item in select value from jsonb_array_elements(coalesce(new.payload->'outcomes','[]'::jsonb)) loop
        insert into public.local_first_outcomes(outcome_id,resolution_key,trade_date,payload)
        values((item->>'outcome_id')::uuid,item->>'resolution_key',
               (item->>'trade_date')::date,item)
        on conflict(outcome_id) do nothing;
        select payload into existing from public.local_first_outcomes
        where outcome_id=(item->>'outcome_id')::uuid;
        if existing<>item then
            raise exception 'local-first outcome payload conflict' using errcode='23505';
        end if;
        if exists (select 1 from public.local_first_outcomes
                   where resolution_key=item->>'resolution_key'
                     and outcome_id<>(item->>'outcome_id')::uuid) then
            raise exception 'local-first outcome resolution conflict' using errcode='23505';
        end if;
    end loop;
    return new;
end $$;

drop trigger if exists local_first_sync_outcomes on public.local_first_sync_envelopes;
create trigger local_first_sync_outcomes
after insert on public.local_first_sync_envelopes
for each row execute function public.mirror_local_first_outcomes();

revoke all on function public.mirror_local_first_outcomes() from public,anon,authenticated,service_role;

create or replace function public.read_local_first_review(p_from date, p_through date)
returns jsonb language plpgsql stable security definer set search_path=pg_catalog,public as $$
begin
    if p_from is null or p_through is null or p_from>p_through or p_through-p_from>366 then
        raise exception 'invalid Local-First review range' using errcode='22023';
    end if;
    return jsonb_build_object(
      'from',p_from,'through',p_through,
      'runs',coalesce((select jsonb_agg(payload order by trade_date,run_id)
        from public.local_first_prediction_runs where trade_date between p_from and p_through),'[]'::jsonb),
      'attempts',coalesce((select jsonb_agg(a.payload order by a.run_id,a.attempt_id)
        from public.local_first_prediction_attempts a join public.local_first_prediction_runs r using(run_id)
        where r.trade_date between p_from and p_through),'[]'::jsonb),
      'selection_events',coalesce((select jsonb_agg(payload order by trade_date,round,task,symbol,revision_no)
        from public.local_first_candidate_events where trade_date between p_from and p_through),'[]'::jsonb),
      'outcomes',coalesce((select jsonb_agg(payload order by trade_date,payload->>'created_at',outcome_id)
        from public.local_first_outcomes where trade_date between p_from and p_through),'[]'::jsonb));
end $$;
revoke all on function public.read_local_first_review(date,date) from public,anon,authenticated;
grant execute on function public.read_local_first_review(date,date) to service_role;
commit;
