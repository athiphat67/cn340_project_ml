-- Versioned prediction contract for intraday and next-day runs.
-- This migration is repository-only until it is explicitly applied to Supabase.

begin;

-- `source` is a runtime identifier.  Providers can change without changing the
-- table contract.
alter table if exists public.observations
    drop constraint if exists observations_source_check;
alter table if exists public.candles_5m
    drop constraint if exists candles_5m_source_check;
alter table if exists public.candles_10m
    drop constraint if exists candles_10m_source_check;
alter table if exists public.candles_30m
    drop constraint if exists candles_30m_source_check;

alter table if exists public.observations
    drop constraint if exists observations_source_nonempty_check;
alter table if exists public.observations
    add constraint observations_source_nonempty_check check (length(trim(source)) > 0);
alter table if exists public.candles_5m
    drop constraint if exists candles_5m_source_nonempty_check;
alter table if exists public.candles_5m
    add constraint candles_5m_source_nonempty_check check (length(trim(source)) > 0);
alter table if exists public.candles_10m
    drop constraint if exists candles_10m_source_nonempty_check;
alter table if exists public.candles_10m
    add constraint candles_10m_source_nonempty_check check (length(trim(source)) > 0);
alter table if exists public.candles_30m
    drop constraint if exists candles_30m_source_nonempty_check;
alter table if exists public.candles_30m
    add constraint candles_30m_source_nonempty_check check (length(trim(source)) > 0);

-- Keep existing column names readable to old clients while making the new
-- contract names canonical for code written after this migration.
do $$
begin
    if exists (
        select 1 from information_schema.columns
        where table_schema = 'public' and table_name = 'predictions'
          and column_name = 'prediction_date'
    ) and not exists (
        select 1 from information_schema.columns
        where table_schema = 'public' and table_name = 'predictions'
          and column_name = 'target_trade_date'
    ) then
        alter table public.predictions rename column prediction_date to target_trade_date;
    end if;
    if exists (
        select 1 from information_schema.columns
        where table_schema = 'public' and table_name = 'predictions'
          and column_name = 'prediction_time'
    ) and not exists (
        select 1 from information_schema.columns
        where table_schema = 'public' and table_name = 'predictions'
          and column_name = 'issued_at'
    ) then
        alter table public.predictions rename column prediction_time to issued_at;
    end if;
    if exists (
        select 1 from information_schema.columns
        where table_schema = 'public' and table_name = 'predictions'
          and column_name = 'feature_cutoff'
    ) and not exists (
        select 1 from information_schema.columns
        where table_schema = 'public' and table_name = 'predictions'
          and column_name = 'feature_cutoff_at'
    ) then
        alter table public.predictions rename column feature_cutoff to feature_cutoff_at;
    end if;
    if exists (
        select 1 from information_schema.columns
        where table_schema = 'public' and table_name = 'predictions'
          and column_name = 'probability'
    ) and not exists (
        select 1 from information_schema.columns
        where table_schema = 'public' and table_name = 'predictions'
          and column_name = 'prediction_probability'
    ) then
        alter table public.predictions rename column probability to prediction_probability;
    end if;
    if exists (
        select 1 from information_schema.columns
        where table_schema = 'public' and table_name = 'daily_outcomes'
          and column_name = 'official_close'
    ) and not exists (
        select 1 from information_schema.columns
        where table_schema = 'public' and table_name = 'daily_outcomes'
          and column_name = 'close'
    ) then
        alter table public.daily_outcomes rename column official_close to close;
    end if;
    if exists (
        select 1 from information_schema.columns
        where table_schema = 'public' and table_name = 'daily_outcomes'
          and column_name = 'label_source'
    ) and not exists (
        select 1 from information_schema.columns
        where table_schema = 'public' and table_name = 'daily_outcomes'
          and column_name = 'source'
    ) then
        alter table public.daily_outcomes rename column label_source to source;
    end if;
end
$$;

alter table public.predictions
    add column if not exists source text not null default 'oanor_set';
alter table public.predictions
    drop constraint if exists predictions_source_nonempty_check;
alter table public.predictions
    add constraint predictions_source_nonempty_check check (length(trim(source)) > 0);

alter table public.predictions
    add column if not exists prediction_horizon text not null default 'intraday';
alter table public.predictions
    drop constraint if exists predictions_prediction_horizon_check;
alter table public.predictions
    add constraint predictions_prediction_horizon_check
    check (prediction_horizon in ('intraday', 'next_day'));
alter table public.predictions
    add column if not exists revision_no integer not null default 0
        check (revision_no >= 0);
alter table public.predictions
    add column if not exists supersedes_prediction_id uuid
        references public.predictions(prediction_id);
alter table public.predictions
    add column if not exists scheduled_at timestamptz;
alter table public.predictions
    add column if not exists deadline_at timestamptz;

update public.predictions
set scheduled_at = coalesce(scheduled_at, feature_cutoff_at, issued_at),
    deadline_at = coalesce(
        deadline_at,
        ((target_trade_date::timestamp + time '16:00') at time zone 'Asia/Bangkok')
    )
where scheduled_at is null or deadline_at is null;

alter table public.predictions
    alter column scheduled_at set not null;
alter table public.predictions
    alter column deadline_at set not null;

alter table public.predictions
    drop constraint if exists predictions_input_interval_check;
alter table public.predictions
    add constraint predictions_input_interval_check
    check (input_interval in ('1m', '5m', '10m', '30m'));

alter table public.predictions
    drop constraint if exists predictions_status_check;
-- The legacy table-level check only allowed missing output for status ERROR.
-- Drop it before ERROR is renamed to FAILED, then require output only when a
-- prediction was actually produced.
alter table public.predictions
    drop constraint if exists predictions_check;
update public.predictions
set status = case status
    when 'OK' then 'PREDICTED'
    when 'FALLBACK' then 'PREDICTED_DEGRADED'
    when 'ERROR' then 'FAILED'
    else status
end;
alter table public.predictions
    add constraint predictions_status_check check (
        status in ('PREDICTED', 'PREDICTED_DEGRADED', 'FAILED', 'BLOCKED', 'LATE')
    );
alter table public.predictions
    add constraint predictions_output_required_check check (
        status not in ('PREDICTED', 'PREDICTED_DEGRADED')
        or prediction_label is not null
        or prediction_value is not null
    );

drop index if exists public.predictions_symbol_task_time_idx;
create unique index if not exists predictions_identity_idx
    on public.predictions (symbol, task, target_trade_date, prediction_horizon, revision_no);

create table if not exists public.prediction_audit (
    prediction_id uuid primary key references public.predictions(prediction_id),
    quality_status text not null check (quality_status in ('PASS', 'DEGRADED', 'FAILED')),
    fallback_used boolean not null default false,
    fallback_reason text,
    attempt_no integer not null default 1 check (attempt_no >= 1),
    latency_ms integer check (latency_ms is null or latency_ms >= 0),
    deadline_met boolean not null,
    feature_schema_version text,
    error_message text,
    created_at timestamptz not null default now()
);

alter table public.daily_outcomes
    drop constraint if exists daily_outcomes_source_nonempty_check;
alter table public.daily_outcomes
    add constraint daily_outcomes_source_nonempty_check check (length(trim(source)) > 0);

-- Keep one observed outcome per source so a later source can be compared without
-- overwriting the value used by an earlier evaluation.
alter table public.daily_outcomes
    drop constraint if exists daily_outcomes_pkey;
alter table public.daily_outcomes
    add constraint daily_outcomes_pkey primary key (symbol, trade_date, source);

create index if not exists predictions_target_date_idx
    on public.predictions (target_trade_date, prediction_horizon, issued_at desc);

alter table public.prediction_audit enable row level security;
revoke all on table public.prediction_audit from public, anon, authenticated;
revoke update, delete on table public.predictions from service_role;
revoke update, delete on table public.prediction_audit from service_role;
revoke update, delete on table public.daily_outcomes from service_role;
grant select, insert on table public.predictions to service_role;
grant select, insert on table public.prediction_audit to service_role;
grant select, insert on table public.daily_outcomes to service_role;

commit;
