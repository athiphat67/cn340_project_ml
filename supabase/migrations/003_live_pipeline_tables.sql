-- Add the 30-minute collection grain and prediction/evaluation ledgers.
-- Derived candles remain polling-based approximations, not official SET OHLCV.

create table if not exists public.candles_30m (
    timestamp timestamptz not null,
    bar_end timestamptz not null,
    trade_date date not null,
    symbol text not null check (symbol in ('ADVANC', 'KBANK')),
    source text not null default 'oanor_set' check (source = 'oanor_set'),
    source_symbol text not null,
    market text not null default 'SET' check (market = 'SET'),
    currency text not null default 'THB' check (currency = 'THB'),
    interval text not null default '30m' check (interval = '30m'),
    open numeric not null check (open > 0),
    high numeric not null check (high > 0),
    low numeric not null check (low > 0),
    close numeric not null check (close > 0),
    volume numeric not null check (volume >= 0),
    tick_volume numeric,
    spread numeric,
    session text not null check (session in ('morning', 'afternoon', 'outside_session')),
    is_set_trading_window boolean not null,
    is_complete boolean not null default true check (is_complete),
    timezone_verified boolean not null,
    session_verified boolean not null,
    source_timezone text,
    retrieved_at timestamptz not null,
    raw_record_id text not null,
    raw_file text,
    raw_sha256 text check (raw_sha256 is null or raw_sha256 ~ '^[0-9a-f]{64}$'),
    primary key (symbol, interval, timestamp),
    check (bar_end = timestamp + interval '30 minutes'),
    check (trade_date = (timestamp at time zone 'Asia/Bangkok')::date),
    check (high >= greatest(open, close, low)),
    check (low <= least(open, close, high))
);

create index if not exists candles_30m_symbol_bar_end_idx
    on public.candles_30m (symbol, bar_end desc);

comment on table public.candles_30m is
    'Complete polling-derived 30-minute approximations; not official SET minute OHLCV.';

create table if not exists public.predictions (
    prediction_id uuid primary key,
    symbol text not null check (symbol in ('ADVANC', 'KBANK')),
    task text not null check (task in ('task1', 'task2', 'task3')),
    prediction_date date not null,
    prediction_time timestamptz not null,
    feature_cutoff timestamptz not null,
    model_version text not null,
    input_interval text not null check (input_interval in ('5m', '10m', '30m')),
    prediction_label text,
    prediction_value numeric,
    probability numeric check (probability is null or probability between 0 and 1),
    status text not null check (status in ('OK', 'FALLBACK', 'ERROR')),
    input_snapshot_id text,
    error_message text,
    created_at timestamptz not null default now(),
    check (prediction_label is not null or prediction_value is not null or status = 'ERROR')
);

create unique index if not exists predictions_symbol_task_time_idx
    on public.predictions (symbol, task, prediction_date, prediction_time);

create table if not exists public.daily_outcomes (
    symbol text not null check (symbol in ('ADVANC', 'KBANK')),
    trade_date date not null,
    official_close numeric not null check (official_close > 0),
    previous_close numeric check (previous_close is null or previous_close > 0),
    task1_label text check (task1_label is null or task1_label in ('Even', 'Odd')),
    task2_label text check (task2_label is null or task2_label in ('Up', 'Not Up')),
    label_source text not null,
    retrieved_at timestamptz not null,
    primary key (symbol, trade_date)
);

alter table public.candles_30m enable row level security;
alter table public.predictions enable row level security;
alter table public.daily_outcomes enable row level security;

revoke all on table public.candles_30m from public, anon, authenticated;
revoke all on table public.predictions from public, anon, authenticated;
revoke all on table public.daily_outcomes from public, anon, authenticated;
grant select, insert, update, delete on table public.candles_30m to service_role;
grant select, insert, update, delete on table public.predictions to service_role;
grant select, insert, update, delete on table public.daily_outcomes to service_role;
