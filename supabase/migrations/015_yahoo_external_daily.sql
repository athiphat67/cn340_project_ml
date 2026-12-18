-- Separate Yahoo international market history from official SET history.
begin;
create table public.yahoo_external_daily (
  symbol text not null check (symbol in ('^GSPC','^IXIC','^VIX','THD','THB=X','^N225','^HSI')),
  trade_date date not null,
  open double precision not null check (open > 0 and open < 'Infinity'::float8),
  high double precision not null check (high > 0 and high < 'Infinity'::float8),
  low double precision not null check (low > 0 and low < 'Infinity'::float8),
  close double precision not null check (close > 0 and close < 'Infinity'::float8),
  volume double precision check (volume >= 0 and volume < 'Infinity'::float8),
  source text not null default 'yahoo_finance' check (source = 'yahoo_finance'),
  retrieved_at timestamptz not null,
  file_sha256 text not null check (file_sha256 ~ '^[0-9a-f]{64}$'),
  check (high >= greatest(open,close,low) and low <= least(open,close,high)),
  primary key (symbol,trade_date,retrieved_at)
);
alter table public.yahoo_external_daily enable row level security;
revoke all on public.yahoo_external_daily from public, anon, authenticated;
grant select, insert on public.yahoo_external_daily to service_role;
create policy yahoo_external_daily_service_read on public.yahoo_external_daily for select to service_role using (true);
commit;
