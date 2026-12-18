-- Persistent live Oanor snapshots and polling-derived 10-minute candles.
-- Safe to re-run: tables, indexes, comments, grants, and RLS changes are idempotent.

create table if not exists public.observations (
    batch_id uuid not null,
    symbol text not null check (symbol in ('ADVANC', 'KBANK')),
    source text not null default 'oanor_set' check (source = 'oanor_set'),
    source_symbol text not null,

    request_time timestamptz not null,
    received_time timestamptz,
    source_data_time timestamptz,
    observation_time timestamptz,

    market text not null default 'SET' check (market = 'SET'),
    currency text not null default 'THB' check (currency = 'THB'),
    price numeric,
    source_volume numeric,
    volume_delta numeric,

    latency_ms integer check (latency_ms is null or latency_ms >= 0),
    data_delay_seconds numeric,
    response_hash text check (
        response_hash is null or response_hash ~ '^[0-9a-f]{64}$'
    ),
    status text not null check (
        status in ('OK', 'ERROR', 'NO_DATA', 'UNSUPPORTED_ENTITLEMENT')
    ),
    error_message text,

    primary key (batch_id, symbol),
    unique (symbol, observation_time),
    check (source_volume is null or source_volume >= 0),
    check (volume_delta is null or volume_delta >= 0),
    check (
        status <> 'OK'
        or (
            received_time is not null
            and source_data_time is not null
            and observation_time is not null
            and price is not null
            and price > 0
            and source_volume is not null
        )
    )
);

create index if not exists observations_symbol_time_idx
    on public.observations (symbol, observation_time desc)
    where observation_time is not null;

create index if not exists observations_request_time_idx
    on public.observations (request_time desc);

create table if not exists public.candles_10m (
    timestamp timestamptz not null,
    bar_end timestamptz not null,
    trade_date date not null,

    symbol text not null check (symbol in ('ADVANC', 'KBANK')),
    source text not null default 'oanor_set' check (source = 'oanor_set'),
    source_symbol text not null,
    market text not null default 'SET' check (market = 'SET'),
    currency text not null default 'THB' check (currency = 'THB'),
    interval text not null default '10m' check (interval = '10m'),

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
    raw_sha256 text check (
        raw_sha256 is null or raw_sha256 ~ '^[0-9a-f]{64}$'
    ),

    primary key (symbol, interval, timestamp),
    check (bar_end = timestamp + interval '10 minutes'),
    check (trade_date = (timestamp at time zone 'Asia/Bangkok')::date),
    check (high >= greatest(open, close, low)),
    check (low <= least(open, close, high))
);

create index if not exists candles_10m_symbol_bar_end_idx
    on public.candles_10m (symbol, bar_end desc);

comment on table public.observations is
    'One persisted Oanor polling snapshot per symbol; successful rows are the 1-minute source grain and unique by source minute.';

comment on table public.candles_10m is
    'Complete polling-derived 10-minute approximations; not official SET minute OHLCV.';

alter table public.observations enable row level security;
alter table public.candles_10m enable row level security;

revoke all on table public.observations from public, anon, authenticated;
revoke all on table public.candles_10m from public, anon, authenticated;
grant select, insert, update, delete on table public.observations to service_role;
grant select, insert, update, delete on table public.candles_10m to service_role;
