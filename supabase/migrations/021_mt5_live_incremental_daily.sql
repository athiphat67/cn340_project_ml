-- Reuse the immutable Batch E table for incremental Pi fetches and same-fetch D1.
begin;

alter table public.mt5_batch_e_bars
    drop constraint mt5_batch_e_bars_interval_check,
    drop constraint mt5_batch_e_bars_session_check,
    drop constraint mt5_batch_e_bars_check1;

alter table public.mt5_batch_e_bars
    add constraint mt5_batch_e_bars_interval_check check (interval in ('1m','30m','1d')),
    add constraint mt5_batch_e_bars_session_check check
        (session in ('preopen','morning','intermission','afternoon','auction','outside','futures','daily')),
    add constraint mt5_batch_e_bars_bar_end_check check
        (bar_end=timestamp+case interval when '1m' then interval '1 minute'
             when '30m' then interval '30 minutes' else interval '1 day' end);

create index mt5_batch_e_source_history_idx
    on public.mt5_batch_e_bars(source,symbol,interval,trade_date,timestamp,received_at);

comment on column public.mt5_batch_e_bars.dataset_id is
    'Immutable content-addressed import or live fetch id; one live fetch id groups paired M1 and D1 observations.';
comment on table public.mt5_batch_e_bars is
    'Source-isolated Pi MT5 imports and incremental fetch snapshots. Live fetch ids pair M1/D1 receipts; source row hashes and receipt clocks preserve revisions.';

commit;
