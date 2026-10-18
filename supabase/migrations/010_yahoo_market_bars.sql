-- Optional hybrid collector storage. Applying this file is a separate operation.
begin;

create table public.market_bars_1m (
    source text not null check (source = 'yahoo_chart_1m'),
    symbol text not null check (symbol in ('ADVANC','KBANK','BBL','KTB','SCB','TRUE','TTB')),
    source_symbol text not null check (source_symbol = symbol || '.BK'),
    timestamp timestamptz not null,
    bar_end timestamptz not null,
    trade_date date not null,
    open numeric not null check (open > 0 and open < 'Infinity'::numeric),
    high numeric not null check (high > 0 and high < 'Infinity'::numeric),
    low numeric not null check (low > 0 and low < 'Infinity'::numeric),
    close numeric not null check (close > 0 and close < 'Infinity'::numeric),
    volume numeric not null check (volume >= 0 and volume < 'Infinity'::numeric),
    received_at timestamptz not null,
    recorded_at timestamptz not null default clock_timestamp(),
    content_hash text not null check (content_hash ~ '^[0-9a-f]{64}$'),
    data_kind text not null check (data_kind = 'provider_1m_bar'),
    quality text not null check (quality = 'degraded'),
    is_complete boolean not null check (is_complete),
    primary key (source, symbol, timestamp, received_at),
    check (bar_end = timestamp + interval '1 minute'),
    check (date_trunc('minute', timestamp) = timestamp),
    check (trade_date = (timestamp at time zone 'Asia/Bangkok')::date),
    check (bar_end <= received_at),
    check (high >= greatest(open, low, close) and low <= least(open, high, close))
);
create index market_bars_latest_idx on public.market_bars_1m (source, symbol, timestamp desc, received_at desc);
alter table public.market_bars_1m enable row level security;
revoke all on public.market_bars_1m from public, anon, authenticated;
grant select, insert on public.market_bars_1m to service_role;
revoke update, delete on public.market_bars_1m from service_role;

create view public.market_bars_1m_latest with (security_invoker = true) as
select distinct on (source, symbol, timestamp) *
from public.market_bars_1m
order by source, symbol, timestamp, received_at desc, recorded_at desc;
revoke all on public.market_bars_1m_latest from public, anon, authenticated;
grant select on public.market_bars_1m_latest to service_role;

comment on table public.market_bars_1m is
    'Append-only Yahoo provider bars, including changed revisions. Elapsed intervals are not verified official completeness or eligible ML inputs.';
commit;
