-- Keep official daily OHLC separate from live quote snapshots and prediction outcomes.
begin;

create table if not exists public.daily_market_history (
    source text not null default 'set_web_daily' check (source = 'set_web_daily'),
    symbol text not null check (symbol in ('ADVANC', 'KBANK')),
    source_symbol text not null,
    market text not null default 'SET' check (market = 'SET'),
    currency text not null default 'THB' check (currency = 'THB'),
    interval text not null default '1d' check (interval = '1d'),
    trade_date date not null,
    open numeric not null check (open > 0),
    high numeric not null check (high > 0),
    low numeric not null check (low > 0),
    close numeric not null check (close > 0),
    volume numeric not null check (volume >= 0),
    price_basis text not null default 'as_published' check (price_basis = 'as_published'),
    retrieved_at timestamptz not null,
    raw_sha256 text not null check (raw_sha256 ~ '^[0-9a-f]{64}$'),
    primary key (source, symbol, trade_date),
    check (high >= greatest(open, close, low)),
    check (low <= least(open, close, high))
);

create index if not exists daily_market_history_chart_idx
    on public.daily_market_history (source, symbol, trade_date asc);

alter table public.daily_market_history enable row level security;
revoke all on table public.daily_market_history from public, anon, authenticated;
grant select, insert, update, delete on table public.daily_market_history to service_role;

comment on table public.daily_market_history is
    'Source-isolated daily OHLC copied from visible SET public historical-trading pages; separate from Settrade quote snapshots.';

commit;
