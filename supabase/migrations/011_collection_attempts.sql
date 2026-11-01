-- Appendable, restart-persistent collector execution evidence.
begin;

create table public.market_collection_attempts (
    job_id text not null check (length(job_id) between 1 and 128),
    source text not null check (source in ('yahoo_chart_1m', 'settrade_web', 'hybrid')),
    symbol text not null check (symbol in ('ADVANC','KBANK','BBL','KTB','SCB','TRUE','TTB')),
    scheduled_at timestamptz not null,
    started_at timestamptz,
    finished_at timestamptz,
    last_success_at timestamptz,
    status text not null check (status in ('NO_ATTEMPT','SUCCESS','SUCCESS_ZERO_RECORDS','FAILED','SKIPPED')),
    records_written integer not null default 0 check (records_written >= 0),
    error_details jsonb not null default '{}'::jsonb check (jsonb_typeof(error_details) = 'object'),
    recorded_at timestamptz not null default clock_timestamp(),
    primary key (job_id, source, symbol, scheduled_at),
    check (finished_at is null or started_at is null or finished_at >= started_at),
    check (last_success_at is null or finished_at is null or last_success_at <= finished_at)
);

create index market_collection_attempts_recent_idx
    on public.market_collection_attempts (job_id, scheduled_at desc);

alter table public.market_collection_attempts enable row level security;
revoke all on public.market_collection_attempts from public, anon, authenticated;
grant select, insert, update on public.market_collection_attempts to service_role;

comment on table public.market_collection_attempts is
    'Private, idempotent per-symbol collector execution summaries. Error details are sanitized categories only; records_written counts rows in successful upsert payloads, not guaranteed new inserts.';

commit;
