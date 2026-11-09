-- Tighten the Task 2 Morning reference to the handoff training entry at 10:00.
begin;

do $$
begin
    if not exists (select 1 from pg_proc p join pg_namespace n on n.oid=p.pronamespace
        where n.nspname='public' and p.oid='public.record_prediction_round_outcome(jsonb)'::regprocedure
          and position('not between time ''09:55'' and time ''10:00''' in p.prosrc)>0) then
        raise exception 'outcome RPC is not the reviewed 013/016 implementation';
    end if;
end $$;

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
           or o.provenance->>'reference_field' is distinct from 'open'
           or coalesce(o.provenance->>'reference_bar_start','') !~ '([Zz]|[+-][0-9]{2}:[0-9]{2})$'
           or (o.provenance->>'reference_received_at')::timestamptz < (o.provenance->>'reference_bar_start')::timestamptz
           or ((o.provenance->>'reference_bar_start')::timestamptz at time zone 'Asia/Bangkok')::date <> o.trade_date
           or date_trunc('minute', (o.provenance->>'reference_bar_start')::timestamptz) <> (o.provenance->>'reference_bar_start')::timestamptz
           or (o.round='morning' and ((o.provenance->>'reference_bar_start')::timestamptz at time zone 'Asia/Bangkok')::time <> time '10:00')
           or (o.round='afternoon' and (((o.provenance->>'reference_bar_start')::timestamptz at time zone 'Asia/Bangkok')::time < time '13:55'
               or ((o.provenance->>'reference_bar_start')::timestamptz at time zone 'Asia/Bangkok')::time >= time '16:30'))))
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

commit;
