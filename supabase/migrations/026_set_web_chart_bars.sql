-- Store SET website intraday chart minutes beside Yahoo bars (tail source, 2026-12-14).
-- Rows keep their real source and the plain SET symbol as source_symbol.
-- SET's terms allow personal, non-commercial use only: make_seed.sh leaves these rows out.
begin;
alter table public.market_bars_1m drop constraint market_bars_1m_source_check;
alter table public.market_bars_1m add constraint market_bars_1m_source_check
  check (source in ('yahoo_chart_1m','settrade_open_api_1m','set_web_chart_1m'));
alter table public.market_bars_1m drop constraint market_bars_1m_check;
alter table public.market_bars_1m add constraint market_bars_1m_check
  check ((source = 'yahoo_chart_1m' and source_symbol = symbol || '.BK')
      or (source in ('settrade_open_api_1m','set_web_chart_1m') and source_symbol = symbol));
commit;
