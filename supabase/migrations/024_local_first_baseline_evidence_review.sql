-- Include retrospective baseline evidence in the protected Local-First review read.
begin;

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
        from public.local_first_outcomes where trade_date between p_from and p_through),'[]'::jsonb),
      'baseline_evidence',coalesce((
        select jsonb_agg(expanded.evidence order by expanded.evidence->>'trade_date',
          expanded.evidence->>'round',expanded.evidence->>'symbol',expanded.evidence->>'attempt_id',
          (expanded.evidence->>'revision_no')::integer)
        from (
          select element.evidence
          from (
            select distinct on (trade_date) trade_date,payload
            from public.local_first_sync_envelopes
            where trade_date between p_from and p_through
            order by trade_date,server_received_at desc,sync_id desc
          ) envelope
          cross join lateral jsonb_array_elements(case
              when jsonb_typeof(envelope.payload->'baseline_evidence')='array'
                then envelope.payload->'baseline_evidence'
              else '[]'::jsonb end) as element(evidence)
        ) expanded
      ),'[]'::jsonb));
end $$;

revoke all on function public.read_local_first_review(date,date) from public,anon,authenticated;
grant execute on function public.read_local_first_review(date,date) to service_role;
notify pgrst,'reload schema';

commit;
