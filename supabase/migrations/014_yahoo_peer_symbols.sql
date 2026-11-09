-- Extend only Yahoo provider-bar storage for the Task 2/3 peer basket.
begin;
alter table public.market_bars_1m drop constraint market_bars_1m_symbol_check;
alter table public.market_bars_1m add constraint market_bars_1m_symbol_check
  check (symbol in ('ADVANC','KBANK','BBL','KTB','SCB','TRUE','TTB','KKP','TISCO'));
commit;
