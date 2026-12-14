# Batch E historical data readiness

Migration 016 was applied manually to the same Supabase project on 9 November
2026, outside the migration ledger. Its SHA-256 is
`e405cdbe323fffc52be862924563ab2e24ca0dd7e0c61e2aae6ff11057ff87f6`.
The prior function body matched migration 013; the applied body hash was
verified as `3243723edfc424b797d445cd528c53c1` (MD5), with service-role
execute retained and anonymous execute denied. Do not rerun 016 blindly: its
guard intentionally rejects a function that no longer matches migration 013.

Read-only audit of Supabase project `rnarovfalprbrnbjfgbo`, 9 November 2026. The
requested two completed weeks are interpreted as 26 October–6 November 2026,
ten reviewed SET trading dates. The first date needs 21 prior SET sessions
starting 22 September; 40 prior sessions start 26 August; 60 start 24 July.
These counts describe dates, not verified intraday completeness.

## Observed storage

* Yahoo M1 has rows for ADVANC and KBANK on all 31 reviewed sessions from
  22 September through 6 November. BBL, KTB, SCB, TTB, KKP and TISCO have
  rows on 17 of those sessions, starting 12 October. All eight have rows on
  the ten replay dates. Session coverage and source parity remain unverified.
* The daily SET history has 35 rows per target symbol from 16 September through
  6 November, including 25 prior to 26 October. Verify daily completeness,
  OHLCV provenance and parity before using it as model input or final evidence.
* Yahoo external daily storage has 55–60 rows per configured symbol before
  26 October for ^GSPC, ^IXIC, ^VIX, THD, THB=X, ^N225 and ^HSI. These are
  rows, not a verified match to FRED/Cboe or point-in-time vintage evidence.
* Among the ten replay dates, all eight symbols have at least one M1 opening
  observation in 13:55–14:05. ADVANC, KBANK, BBL, KTB, SCB, TTB and KKP have
  a 09:55–10:00 observation and a bar ending at 12:30 on all ten dates; TISCO
  has each on seven. These counts do not establish the first bar, continuity,
  or the absence of market trades during missing intervals.
* No Yahoo M1 bars ending after 16:30 were found for the eight symbols during
  the replay dates. They therefore do not establish peer closing-auction prices.
  A missing auction price must not be imputed as an official close.
* Yahoo records were downloaded after the replay dates. Their stored receipt
  timestamps must not be backdated. This supports a labelled retrospective
  simulation, not evidence of an on-time historical live prediction.

## MT5 requirements from the pre-import audit

This section records the requirements that prompted the export. The export was
subsequently imported as described in the Batch E update below; no additional
export is being requested here.

For a consistent source and margin beyond the minimum, export M1 OHLCV for
ADVANC, KBANK, BBL, KTB, SCB, TTB, KKP and TISCO from **26 August through
6 November 2026**, including the closing auction if the broker provides it.
Retain original files, broker/server timezone, symbol mapping and export time.
Do not fill raw files. The minimum Task 3 target-symbol M1 lookback for the
first replay day starts 22 September; peer requirements differ by release.
The broader export permits 40 prior SET sessions for comparison and coverage
checks, but does not by itself establish training-source parity or availability.

For each previous trading session supporting a replay date, Task 3 morning
primary requires front-month S50 futures M30 closes for bars starting 16:15
and 16:45. Obtain 22 October–5 November inclusive for the ten replay dates,
plus broker contract/roll and timezone evidence. S50F27 is not yet verified as
equivalent to the training continuous front-month series. The model has an
explicit morning fallback, which still needs its own valid inputs.

Obtain verified official daily OHLCV for both target symbols and the declared
XD/dividend announcements for the period. Task 3 v9 requires Yahoo ^GSPC,
THD, THB=X, ^N225 and ^HSI including same-day Japanese/Hong Kong opens; Task 2
Afternoon V37/V40 additionally needs SP500, NASDAQCOM and VIX in the release's
specified form. Test Yahoo equivalence rather than silently replacing FRED/Cboe.

## Remaining implementation gates at audit time

These items were open when the pre-import audit was written. The MT5 import is
complete. Work below records the Batch E replay and dashboard changes; live
adapters and source parity remain separate open gates.

## Batch E update — MT5 dataset imported (9 November 2026)

The requested nine-file Pi Securities MT5 export has now been cleaned and
imported as one immutable dataset, ID
`f20ffe8c70788b5bb87c2f50e9c06b50958ff952e692ff13ddc0563e16dc65f2`.
The local source manifest and combined prepared CSV are under
`data/processed/mt5_batch_e/<dataset-id>/`. The import contains 161,540 rows:
152,862 observed and 8,678 bounded, explicitly marked M1 fills. Filled prices
copy the preceding eligible close and volume is zero. The cloud table is
`mt5_batch_e_bars`; consumers must select the dataset ID and retain its source
and imputation flags.

For the final exported date, use only the rows supplied. KKP, TTB and TISCO
stop during the afternoon, while other exports stop at their respective last
provided row. No trailing bars are inferred. In particular, these partial
exports are not official close evidence. S50F27 is preserved as supplied; no
continuous-front-month equivalence is asserted. These limitations must not be
turned into fabricated features or outcomes.

`SupabaseStorage.batch_e_mt5_bars()` now provides a dataset-scoped, paginated,
read-only access path. It rejects ambiguous dataset selections and fails if
PostgREST does not prove a complete stable read. Imported `received_at` records
the import receipt, not the historical time at which the data was available.
These rows can support explicitly labelled retrospective scoring, but cannot
establish that a live model would have seen them before a past cutoff. A
separate Batch E replay path must preserve that distinction.

The data import alone does not make a model release `READY`. Each release still
needs a contract-compatible adapter, its exact source/feature preparation, and
cutoff/parity verification. No prediction or performance result is implied by
this update.

## Batch E update — model replay and dashboard (9 November 2026)

The local event-time replay covers 26 October–6 November (10 trading dates and
80 Task 2/3 round-symbol slots). It produced 77 predictions, 3 Task 2 Morning
`no_signal` results due to insufficient history, and no blocked inference. Task
3 Morning used the handoff's `ols_atc` fallback on all 20 slots because the
required primary features were missing; Task 3 Afternoon used `hgb`. The exact
per-slot predictions and grouped diagnostic metrics are available in the
dashboard's **Batch E historical replay · diagnostic** panel, separately from
the LIVE ledger and LIVE metrics. The report is generated under the ignored
`outputs/batch_e/replays/` directory and is not included in a cloud deployment.

This replay filters inputs by event time only. It cannot prove that historical
inputs were received before the corresponding cutoff. Yahoo external-source
parity to the Task 2 Afternoon training sources remains unverified. The Task 2
Morning target now uses exactly the M1 bar starting at 10:00, matching the
handoff; migration 019 tightens the outcome RPC to the same rule but has not
been applied or tested on PostgreSQL. The handoff candidate's 09:59 cutoff was
adapted in the replay to the shared 09:20 cutoff; full live equivalence is not
established.

At the time this historical audit section was written, no two-round release
registry or live Batch E adapter had been registered. The current adapter
implementation and its remaining live-data gates are documented in
[`BATCH_E_ADAPTER_COVERAGE.md`](../BATCH_E_ADAPTER_COVERAGE.md). Registration does
not certify current input availability: Task 3 remains fail-closed pending XD
ledger completeness and same-day Asian index-open evidence. This historical
replay remains event-time-only and does not establish on-time availability.
