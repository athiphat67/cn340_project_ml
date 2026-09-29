-- Persist polling-candle quality and distinguish model, baseline, and fallback outputs.
-- Additive live-quality and prediction provenance fields; legacy rows remain identifiable.

begin;

do $$
declare
    table_name text;
    interval_minutes integer;
begin
    foreach table_name in array array['candles_5m', 'candles_10m', 'candles_30m'] loop
        interval_minutes := substring(table_name from 'candles_([0-9]+)m')::integer;
        execute format('alter table public.%I drop constraint if exists %I',
                       table_name, table_name || '_is_complete_check');
        execute format('alter table public.%I alter column volume drop not null', table_name);
        execute format('alter table public.%I add column if not exists health text not null default ''healthy''', table_name);
        execute format('alter table public.%I add column if not exists expected_observations integer not null default %s', table_name, interval_minutes);
        execute format('alter table public.%I add column if not exists actual_observations integer not null default %s', table_name, interval_minutes);
        execute format('alter table public.%I add column if not exists missing_observations integer not null default 0', table_name);
        execute format('alter table public.%I add column if not exists coverage_ratio numeric not null default 1', table_name);
        execute format('alter table public.%I add column if not exists gap_timestamps timestamptz[] not null default ''{}''', table_name);
        execute format('alter table public.%I add column if not exists is_imputed boolean not null default false', table_name);
        execute format('alter table public.%I add column if not exists imputation_method text', table_name);
        execute format('alter table public.%I add column if not exists quality_flags text[] not null default ''{}''', table_name);
        execute format('alter table public.%I drop constraint if exists %I',
                       table_name, table_name || '_health_check');
        execute format('alter table public.%I add constraint %I check (health in (''healthy'', ''degraded'', ''invalid''))',
                       table_name, table_name || '_health_check');
        execute format('alter table public.%I drop constraint if exists %I',
                       table_name, table_name || '_completeness_health_check');
        execute format('alter table public.%I add constraint %I check (is_complete = (health = ''healthy''))',
                       table_name, table_name || '_completeness_health_check');
        execute format('alter table public.%I drop constraint if exists %I',
                       table_name, table_name || '_coverage_check');
        execute format('alter table public.%I add constraint %I check (expected_observations > 0 and actual_observations >= 0 and coverage_ratio >= 0 and coverage_ratio <= 1 and actual_observations <= expected_observations and missing_observations = expected_observations - actual_observations)',
                       table_name, table_name || '_coverage_check');
        execute format('alter table public.%I drop constraint if exists %I',
                       table_name, table_name || '_imputation_check');
        execute format('alter table public.%I add constraint %I check ((is_imputed and imputation_method is not null) or (not is_imputed and imputation_method is null))',
                       table_name, table_name || '_imputation_check');
        execute format('comment on table public.%I is %L', table_name,
            'Polling-derived candle approximation; health/coverage fields describe observation gaps. Never treat as official minute OHLCV.');
    end loop;
end
$$;

alter table public.predictions
    -- Existing rows were not classified by the live adapter. Preserve their
    -- meaning instead of retroactively counting them as model predictions.
    add column if not exists prediction_source text not null default 'legacy_unknown';
alter table public.predictions
    add column if not exists input_quality text not null default 'unknown';
alter table public.predictions
    add column if not exists input_quality_details jsonb not null default '{}'::jsonb;
alter table public.predictions
    drop constraint if exists predictions_prediction_source_check;
alter table public.predictions
    add constraint predictions_prediction_source_check
    check (prediction_source in ('peer_model', 'baseline', 'fallback', 'legacy_unknown'));
alter table public.predictions
    drop constraint if exists predictions_input_quality_check;
alter table public.predictions
    add constraint predictions_input_quality_check
    check (input_quality in ('healthy', 'degraded', 'invalid', 'unknown'));

commit;
