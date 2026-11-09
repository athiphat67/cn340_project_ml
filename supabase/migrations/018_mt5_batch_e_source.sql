-- Persist the broker/source declared for this dataset alongside every bar.
begin;
alter table public.mt5_batch_e_bars add column source text not null
    default 'pi_securities_mt5' check (source = 'pi_securities_mt5');
comment on column public.mt5_batch_e_bars.source is
    'Broker/source declared by the user; broker identity and server timezone are not independently verified.';
create or replace view public.mt5_batch_e_model_bars with (security_invoker=true) as
select * from public.mt5_batch_e_bars
where interval='1m' and session in ('morning','afternoon') and is_complete;
commit;
