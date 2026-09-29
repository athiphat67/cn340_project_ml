-- Scope live market-data identities by provider and prediction revisions by
-- their persisted logical slot. Historical predictions keep a nullable origin.

begin;

alter table public.observations
    drop constraint if exists observations_symbol_observation_time_key;
create unique index if not exists observations_source_symbol_time_idx
    on public.observations (source, symbol, observation_time);
alter table public.observations
    drop constraint if exists observations_source_check;
alter table public.observations
    drop constraint if exists observations_source_nonempty_check;
alter table public.observations
    add constraint observations_source_nonempty_check check (length(trim(source)) > 0);

do $$
declare
    table_name text;
begin
    foreach table_name in array array['candles_5m', 'candles_10m', 'candles_30m'] loop
        execute format('alter table public.%I drop constraint if exists %I',
                       table_name, table_name || '_pkey');
        execute format('alter table public.%I add constraint %I primary key (source, symbol, interval, timestamp)',
                       table_name, table_name || '_pkey');
        execute format('alter table public.%I drop constraint if exists %I',
                       table_name, table_name || '_source_check');
        execute format('alter table public.%I drop constraint if exists %I',
                       table_name, table_name || '_source_nonempty_check');
        execute format('alter table public.%I add constraint %I check (length(trim(source)) > 0)',
                       table_name, table_name || '_source_nonempty_check');
        execute format('create index if not exists %I on public.%I (source, symbol, bar_end desc)',
                       table_name || '_source_symbol_bar_end_idx', table_name);
    end loop;
end
$$;

alter table public.predictions
    add column if not exists origin_trade_date date;
comment on column public.predictions.origin_trade_date is
    'Logical schedule date that generated this slot; nullable for historical rows whose origin was not recorded.';

drop index if exists public.predictions_identity_idx;
create unique index if not exists predictions_source_slot_revision_idx
    on public.predictions (source, task, prediction_horizon, symbol, origin_trade_date, revision_no)
    where origin_trade_date is not null;
create index if not exists predictions_source_fallback_lookup_idx
    on public.predictions (source, symbol, task, prediction_horizon, issued_at desc);

commit;
