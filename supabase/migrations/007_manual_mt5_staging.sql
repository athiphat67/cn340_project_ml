-- Additive staging only: MT5 bars remain distinct from polling-derived candles.
-- Do not use these rows as official SET daily closes without separate evidence.

begin;

create table if not exists public.manual_market_bars (
    provider text not null check (length(trim(provider)) > 0),
    source_type text not null check (source_type in ('manual_import', 'historical_bar')),
    is_live boolean not null default false check (is_live = false),
    timestamp timestamptz not null,
    bar_end timestamptz not null,
    trade_date date not null,
    symbol text not null check (symbol in ('ADVANC', 'KBANK', 'BBL', 'KTB', 'SCB', 'TRUE', 'TTB')),
    source_symbol text not null,
    market text not null default 'SET',
    currency text not null default 'THB',
    interval text not null check (interval in ('1m', '30m')),
    open numeric not null check (open > 0),
    high numeric not null check (high > 0),
    low numeric not null check (low > 0),
    close numeric not null check (close > 0),
    volume numeric not null check (volume >= 0),
    tick_volume numeric check (tick_volume is null or tick_volume >= 0),
    session text not null check (session in ('morning', 'afternoon', 'outside_session')),
    is_set_trading_window boolean not null,
    is_complete boolean not null,
    timezone_verified boolean not null,
    source_timezone text,
    raw_file text not null,
    raw_sha256 text not null check (raw_sha256 ~ '^[0-9a-f]{64}$'),
    source_row_number integer not null check (source_row_number > 0),
    raw_record_id text not null,
    quality_flags text[] not null default '{}',
    imported_at timestamptz not null default now(),
    primary key (provider, symbol, interval, timestamp),
    unique (provider, raw_sha256, source_row_number),
    check (bar_end = timestamp + case interval when '1m' then interval '1 minute' else interval '30 minutes' end),
    check (trade_date = (timestamp at time zone 'Asia/Bangkok')::date),
    check (high >= greatest(open, close, low)),
    check (low <= least(open, close, high))
);

create index if not exists manual_market_bars_lookup_idx
    on public.manual_market_bars (provider, symbol, interval, trade_date, bar_end desc);

comment on table public.manual_market_bars is
    'Manual MT5 staging bars. They are non-live and are never an official SET close source by default.';

alter table public.manual_market_bars enable row level security;
revoke all on public.manual_market_bars from public, anon, authenticated;
grant select, insert, update on public.manual_market_bars to service_role;

commit;
