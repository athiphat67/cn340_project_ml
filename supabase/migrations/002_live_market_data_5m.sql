-- Additional polling-derived 5-minute candles.  Observations remain shared.

create table if not exists public.candles_5m (
    timestamp timestamptz not null,
    bar_end timestamptz not null,
    trade_date date not null,

    symbol text not null check (symbol in ('ADVANC', 'KBANK')),
    source text not null default 'oanor_set' check (source = 'oanor_set'),
    source_symbol text not null,
    market text not null default 'SET' check (market = 'SET'),
    currency text not null default 'THB' check (currency = 'THB'),
    interval text not null default '5m' check (interval = '5m'),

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
    check (bar_end = timestamp + interval '5 minutes'),
    check (trade_date = (timestamp at time zone 'Asia/Bangkok')::date),
    check (high >= greatest(open, close, low)),
    check (low <= least(open, close, high))
);

create index if not exists candles_5m_symbol_bar_end_idx
    on public.candles_5m (symbol, bar_end desc);

comment on table public.candles_5m is
    'Complete polling-derived 5-minute approximations; not official SET minute OHLCV.';

alter table public.candles_5m enable row level security;
revoke all on table public.candles_5m from public, anon, authenticated;
grant select, insert, update, delete on table public.candles_5m to service_role;
