-- Allow Oanor observations/candles for the seven-symbol Task 1 context.
-- Prediction and outcome ledgers remain limited to ADVANC and KBANK outputs.

begin;

alter table public.observations
    drop constraint if exists observations_symbol_check;
alter table public.observations
    add constraint observations_symbol_check
    check (symbol in ('ADVANC', 'KBANK', 'BBL', 'KTB', 'SCB', 'TRUE', 'TTB'));

alter table public.candles_5m
    drop constraint if exists candles_5m_symbol_check;
alter table public.candles_5m
    add constraint candles_5m_symbol_check
    check (symbol in ('ADVANC', 'KBANK', 'BBL', 'KTB', 'SCB', 'TRUE', 'TTB'));

alter table public.candles_10m
    drop constraint if exists candles_10m_symbol_check;
alter table public.candles_10m
    add constraint candles_10m_symbol_check
    check (symbol in ('ADVANC', 'KBANK', 'BBL', 'KTB', 'SCB', 'TRUE', 'TTB'));

alter table public.candles_30m
    drop constraint if exists candles_30m_symbol_check;
alter table public.candles_30m
    add constraint candles_30m_symbol_check
    check (symbol in ('ADVANC', 'KBANK', 'BBL', 'KTB', 'SCB', 'TRUE', 'TTB'));

commit;
