-- Global, fenced writer lease for the two-round prediction and outcome ledgers.
-- Apply only to an isolated project until the local acceptance checks pass.
begin;

create table public.prediction_execution_lease (
    singleton boolean primary key default true check (singleton),
    owner_id uuid,
    fence bigint not null default 0 check (fence >= 0),
    expires_at timestamptz not null default '-infinity',
    updated_at timestamptz not null default clock_timestamp()
);

insert into public.prediction_execution_lease(singleton) values (true);
alter table public.prediction_execution_lease enable row level security;
revoke all on public.prediction_execution_lease from public, anon, authenticated, service_role;

create or replace function public.acquire_prediction_execution_lease(p_owner_id uuid, p_ttl_seconds integer default 90)
returns jsonb language plpgsql security definer set search_path=pg_catalog,public as $$
declare current_row public.prediction_execution_lease%rowtype;
begin
    if p_owner_id is null or p_ttl_seconds not between 30 and 300 then
        raise exception 'invalid execution lease request' using errcode='22023';
    end if;
    select * into current_row from public.prediction_execution_lease where singleton=true for update;
    if current_row.expires_at > clock_timestamp() and current_row.owner_id <> p_owner_id then
        return jsonb_build_object('acquired',false,'expires_at',current_row.expires_at,
                                  'fence',current_row.fence);
    end if;
    if current_row.expires_at <= clock_timestamp() then
        current_row.fence := current_row.fence + 1;
    end if;
    update public.prediction_execution_lease set owner_id=p_owner_id, fence=current_row.fence,
        expires_at=clock_timestamp()+make_interval(secs=>p_ttl_seconds), updated_at=clock_timestamp()
        where singleton=true returning * into current_row;
    return jsonb_build_object('acquired',true,'owner_id',current_row.owner_id,
                              'fence',current_row.fence,'expires_at',current_row.expires_at);
end $$;

create or replace function public.renew_prediction_execution_lease(p_owner_id uuid, p_fence bigint,
                                                                      p_ttl_seconds integer default 90)
returns jsonb language plpgsql security definer set search_path=pg_catalog,public as $$
declare current_row public.prediction_execution_lease%rowtype;
begin
    if p_owner_id is null or p_fence < 1 or p_ttl_seconds not between 30 and 300 then
        raise exception 'invalid execution lease renewal' using errcode='22023';
    end if;
    update public.prediction_execution_lease set expires_at=clock_timestamp()+make_interval(secs=>p_ttl_seconds),
        updated_at=clock_timestamp() where singleton=true and owner_id=p_owner_id and fence=p_fence
        and expires_at > clock_timestamp() returning * into current_row;
    if not found then return jsonb_build_object('renewed',false); end if;
    return jsonb_build_object('renewed',true,'owner_id',current_row.owner_id,
                              'fence',current_row.fence,'expires_at',current_row.expires_at);
end $$;

create or replace function public.release_prediction_execution_lease(p_owner_id uuid, p_fence bigint)
returns jsonb language plpgsql security definer set search_path=pg_catalog,public as $$
declare changed integer;
begin
    update public.prediction_execution_lease set expires_at=clock_timestamp(), updated_at=clock_timestamp()
        where singleton=true and owner_id=p_owner_id and fence=p_fence and expires_at > clock_timestamp();
    get diagnostics changed = row_count;
    return jsonb_build_object('released',changed=1);
end $$;

create or replace function public.assert_prediction_execution_lease(p_owner_id uuid, p_fence bigint)
returns void language plpgsql security definer set search_path=pg_catalog,public as $$
declare current_row public.prediction_execution_lease%rowtype;
begin
    select * into current_row from public.prediction_execution_lease where singleton=true for share;
    if current_row.owner_id is distinct from p_owner_id or current_row.fence is distinct from p_fence
       or current_row.expires_at <= clock_timestamp() then
        raise exception 'prediction execution lease is absent, expired, or fenced' using errcode='55000';
    end if;
end $$;

create or replace function public.record_prediction_round_attempt_owned(
    p_request jsonb, p_owner_id uuid, p_fence bigint)
returns jsonb language plpgsql security definer set search_path=pg_catalog,public as $$
begin
    perform public.assert_prediction_execution_lease(p_owner_id,p_fence);
    return public.record_prediction_round_attempt(p_request);
end $$;

create or replace function public.record_prediction_round_outcome_owned(
    p_outcome jsonb, p_owner_id uuid, p_fence bigint)
returns jsonb language plpgsql security definer set search_path=pg_catalog,public as $$
begin
    perform public.assert_prediction_execution_lease(p_owner_id,p_fence);
    return public.record_prediction_round_outcome(p_outcome);
end $$;

revoke all on function public.acquire_prediction_execution_lease(uuid,integer) from public, anon, authenticated;
revoke all on function public.renew_prediction_execution_lease(uuid,bigint,integer) from public, anon, authenticated;
revoke all on function public.release_prediction_execution_lease(uuid,bigint) from public, anon, authenticated;
revoke all on function public.assert_prediction_execution_lease(uuid,bigint) from public, anon, authenticated, service_role;
revoke all on function public.record_prediction_round_attempt(jsonb) from public, anon, authenticated, service_role;
revoke all on function public.record_prediction_round_outcome(jsonb) from public, anon, authenticated, service_role;
revoke all on function public.record_prediction_round_attempt_owned(jsonb,uuid,bigint) from public, anon, authenticated;
revoke all on function public.record_prediction_round_outcome_owned(jsonb,uuid,bigint) from public, anon, authenticated;
grant execute on function public.acquire_prediction_execution_lease(uuid,integer) to service_role;
grant execute on function public.renew_prediction_execution_lease(uuid,bigint,integer) to service_role;
grant execute on function public.release_prediction_execution_lease(uuid,bigint) to service_role;
grant execute on function public.record_prediction_round_attempt_owned(jsonb,uuid,bigint) to service_role;
grant execute on function public.record_prediction_round_outcome_owned(jsonb,uuid,bigint) to service_role;

commit;
