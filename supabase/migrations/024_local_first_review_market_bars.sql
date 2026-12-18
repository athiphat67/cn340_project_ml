-- Immutable, provenance-preserving bars required by the Review Overview/Stocks pages.
begin;

create table if not exists public.local_first_market_bars (
    dataset_id text not null check (dataset_id ~ '^[0-9a-f]{64}$'),
    symbol text not null check (symbol in ('ADVANC','KBANK','BBL','KTB','SCB','TTB','KKP','TISCO')),
    interval text not null check (interval in ('1m','1d')),
    bar_at timestamptz not null,
    trade_date date not null,
    payload jsonb not null,
    server_received_at timestamptz not null default clock_timestamp(),
    primary key(dataset_id,symbol,interval,bar_at)
);
create index if not exists local_first_market_bars_lookup_idx
    on public.local_first_market_bars(trade_date,symbol,interval,bar_at);
alter table public.local_first_market_bars enable row level security;
revoke all on public.local_first_market_bars from public,anon,authenticated,service_role;

create or replace function public.mirror_local_first_market_bars()
returns trigger language plpgsql security definer set search_path=pg_catalog,public as $$
declare item jsonb; existing jsonb;
begin
    for item in select value from jsonb_array_elements(coalesce(new.payload->'market_bars','[]'::jsonb)) loop
        if item->>'source'<>'pi_securities_mt5' or coalesce((item->>'is_imputed')::boolean,true)
            or (item->>'trade_date')::date<>new.trade_date then
            raise exception 'invalid Local-First market bar' using errcode='22023';
        end if;
        insert into public.local_first_market_bars(dataset_id,symbol,interval,bar_at,trade_date,payload)
        values(item->>'dataset_id',item->>'symbol',item->>'interval',
            (item->>'timestamp')::timestamptz,(item->>'trade_date')::date,item)
        on conflict(dataset_id,symbol,interval,bar_at) do nothing;
        select payload into existing from public.local_first_market_bars
        where dataset_id=item->>'dataset_id' and symbol=item->>'symbol'
            and interval=item->>'interval' and bar_at=(item->>'timestamp')::timestamptz;
        if existing<>item then
            raise exception 'Local-First market bar payload conflict' using errcode='23505';
        end if;
    end loop;
    return new;
end $$;
drop trigger if exists local_first_sync_market_bars on public.local_first_sync_envelopes;
create trigger local_first_sync_market_bars after insert on public.local_first_sync_envelopes
for each row execute function public.mirror_local_first_market_bars();
revoke all on function public.mirror_local_first_market_bars() from public,anon,authenticated,service_role;

create or replace function public.read_local_first_market_bars(p_trade_date date,p_symbol text,p_interval text)
returns jsonb language plpgsql stable security definer set search_path=pg_catalog,public as $$
begin
    if p_trade_date is null or p_trade_date>current_date+1
       or p_symbol not in ('ADVANC','KBANK','BBL','KTB','SCB','TTB','KKP','TISCO')
       or p_interval not in ('1m','1d') then
        raise exception 'invalid Local-First market bar query' using errcode='22023';
    end if;
    return coalesce((select jsonb_agg(payload order by bar_at)
      from (select distinct on (bar_at) bar_at,payload
        from public.local_first_market_bars where trade_date=p_trade_date
          and symbol=p_symbol and interval=p_interval
          and (p_interval='1d' or payload->>'is_complete'='true')
        order by bar_at, (payload->>'received_at')::timestamptz desc,
          (payload->>'recorded_at')::timestamptz desc,dataset_id desc) latest),'[]'::jsonb);
end $$;
revoke all on function public.read_local_first_market_bars(date,text,text) from public,anon,authenticated;
grant execute on function public.read_local_first_market_bars(date,text,text) to service_role;
commit;
