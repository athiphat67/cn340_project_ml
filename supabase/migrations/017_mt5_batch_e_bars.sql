-- Separate historical MT5 observations and explicitly marked derived gap fills.
begin;
create table public.mt5_batch_e_bars (
    dataset_id text not null check (dataset_id ~ '^[0-9a-f]{64}$'),
    symbol text not null check (symbol in ('ADVANC','KBANK','BBL','KTB','SCB','TTB','KKP','TISCO','S50F27')),
    interval text not null check (interval in ('1m','30m')),
    timestamp timestamptz not null,
    bar_end timestamptz not null,
    trade_date date not null,
    open numeric not null check (open > 0 and open < 'Infinity'::numeric),
    high numeric not null check (high > 0 and high < 'Infinity'::numeric),
    low numeric not null check (low > 0 and low < 'Infinity'::numeric),
    close numeric not null check (close > 0 and close < 'Infinity'::numeric),
    volume numeric not null check (volume >= 0 and volume < 'Infinity'::numeric),
    tick_volume numeric not null check (tick_volume >= 0 and tick_volume < 'Infinity'::numeric),
    spread numeric not null check (spread >= 0 and spread < 'Infinity'::numeric),
    session text not null check (session in ('preopen','morning','intermission','afternoon','auction','outside','futures')),
    is_imputed boolean not null,
    is_complete boolean not null,
    origin_timestamp timestamptz not null,
    raw_file text not null,
    raw_sha256 text not null check (raw_sha256 ~ '^[0-9a-f]{64}$'),
    source_row_number integer not null check (source_row_number >= 2),
    source_timezone text not null check (source_timezone='Asia/Bangkok'),
    timezone_verified boolean not null default false check (not timezone_verified),
    received_at timestamptz not null,
    recorded_at timestamptz not null default clock_timestamp(),
    primary key (dataset_id,symbol,interval,timestamp),
    check (trade_date=(timestamp at time zone 'Asia/Bangkok')::date),
    check (bar_end=timestamp+case interval when '1m' then interval '1 minute' else interval '30 minutes' end),
    check (date_trunc('minute',timestamp)=timestamp),
    check (bar_end<=received_at),
    check (high>=greatest(open,low,close) and low<=least(open,high,close)),
    check ((not is_imputed and origin_timestamp=timestamp) or
           (is_imputed and interval='1m' and origin_timestamp<timestamp and volume=0 and tick_volume=0
            and spread=0 and open=close and high=close and low=close))
);
create index mt5_batch_e_lookup_idx on public.mt5_batch_e_bars(dataset_id,symbol,trade_date,timestamp);
alter table public.mt5_batch_e_bars enable row level security;
revoke all on public.mt5_batch_e_bars from public,anon,authenticated;
grant select,insert on public.mt5_batch_e_bars to service_role;
create policy mt5_batch_e_service_read on public.mt5_batch_e_bars for select to service_role using (true);
create policy mt5_batch_e_service_insert on public.mt5_batch_e_bars for insert to service_role with check (true);
create view public.mt5_batch_e_model_bars with (security_invoker=true) as
select * from public.mt5_batch_e_bars
where interval='1m' and session in ('morning','afternoon') and is_complete;
revoke all on public.mt5_batch_e_model_bars from public,anon,authenticated;
grant select on public.mt5_batch_e_model_bars to service_role;
comment on table public.mt5_batch_e_bars is 'Historical MT5 export and separately flagged derived fills; receipt is not historical point-in-time evidence.';
commit;
