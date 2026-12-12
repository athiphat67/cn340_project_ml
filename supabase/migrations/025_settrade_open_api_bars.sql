-- Store Settrade Open API 1-minute candles beside Yahoo bars (secondary source).
-- Settrade rows keep their real source and the plain SET symbol as source_symbol.
begin;
alter table public.market_bars_1m drop constraint market_bars_1m_source_check;
alter table public.market_bars_1m add constraint market_bars_1m_source_check
  check (source in ('yahoo_chart_1m','settrade_open_api_1m'));
alter table public.market_bars_1m drop constraint market_bars_1m_check;
alter table public.market_bars_1m add constraint market_bars_1m_check
  check ((source = 'yahoo_chart_1m' and source_symbol = symbol || '.BK')
      or (source = 'settrade_open_api_1m' and source_symbol = symbol));
commit;
