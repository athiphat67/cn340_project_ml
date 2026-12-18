# Batch E adapter coverage

Updated 11 November 2026. This document describes the locally registered model
adapters and their live input gates. A release showing `READY` means its pinned
handoff and adapter are registered; it does not mean this day's inputs have
passed coverage or point-in-time checks. The runtime marks inputs `NOT_CHECKED`
until a slot is executed.

## Registered handoffs

| Task / round | Pinned release | Feature preparation and required sources | Adapter status |
|---|---|---|---|
| Task 2 Morning | `task2-signed-stft-shadow-v1` | Target-symbol Yahoo 1-minute OHLCV, 60 calendar-day query window; candidate builds its own STFT features and calendar context. Synthetic session bars are excluded before model preprocessing. | Registered. The candidate's 09:59 setting is locally overridden to the approved 09:20 cutoff. This timing adaptation is not yet validated by forward live observations. |
| Task 2 Afternoon | `task2-final-afternoon-advanc-v37-kbank-v40-v1.0.1` | Target-symbol Yahoo 1-minute OHLCV; KBANK additionally reads optional peer 1-minute bars BBL, KKP, KTB and TISCO. Yahoo daily references: ^GSPC and ^IXIC; KBANK also needs ^VIX. At least 21 daily rows per required market series are required by the release. | Registered. Frozen handoff feature builder is used. Daily data must be received by 12:50 Bangkok; event cutoff is 12:30 and inference starts at 12:52. |
| Task 3 Morning | `task3-v9.2-morning-huber-lite-2026-11-11` | Target-symbol M1, official/derived daily OHLCV (at least 21 rows), and Yahoo daily ^GSPC, THD, THB=X, ^N225 and ^HSI history. No S50 futures or bank peers in the morning primary. Same-day ^N225 and ^HSI opens are used when received before cutoff; XD remains a feature. | Registered. `huber_lite` is primary; `ols_atc` × 0.7 remains fallback. Missing same-day index opens or unverified XD evidence are surfaced in provenance. Output is rounded to the nearest valid SET tick. Event cutoff remains 09:20 ICT; result deadline remains before 09:30. |
| Task 3 Afternoon | `task3-v9-prereg-2026-11-09` | Same daily/external inputs as Morning, target-symbol M1 through 12:30, and official close outcome definition. Same-day ^N225/^HSI opens are used when received by the receipt cutoff. | Registered. The handoff's own fallback accepts absent XD-ledger coverage and same-day index opens; adapter marks such predictions degraded. Output is rounded to the nearest valid SET tick. Event cutoff remains 12:30 ICT; result deadline remains before 13:00. |

All inputs are selected by source, symbol, event time, receipt time, ingestion
time, revision, units, session, and quality before feature construction. The
provider receives the exact declared source for each read. A provider cannot
silently satisfy a Yahoo requirement with SET data or vice versa. Missing or
late required inputs fail closed and leave predictions null; only inputs that
the pinned model explicitly handles with a fallback can produce a degraded
prediction.

## Yahoo external inputs and preconfigured M1 fallback

Yahoo Finance through `yfinance` retrieves external market series and supplies
the explicitly selected whole-source M1 fallback for these Afternoon slots:

| Slot | Required Yahoo inputs | Optional Yahoo inputs |
|---|---|---|
| Task 2 / ADVANC | `ADVANC.BK` M1; `^GSPC`, `^IXIC` daily (at least 21 valid rows each) | — |
| Task 2 / KBANK | `KBANK.BK` M1; `^GSPC`, `^IXIC`, `^VIX` daily (at least 21 valid rows each) | `BBL.BK`, `KKP.BK`, `KTB.BK`, `TISCO.BK` M1 |
| Task 3 / ADVANC | `ADVANC.BK` M1; `^GSPC`, `THD`, `THB=X`, `^N225`, `^HSI` daily (at least 21 prior rows each) | Same-day `^N225` and `^HSI` opens under the v9 fallback |
| Task 3 / KBANK | `KBANK.BK` M1; the same five Task 3 daily series; six bank peers as historical M1 context | Same-day `^N225` and `^HSI` opens under the v9 fallback |

The M1 collector requests raw, unadjusted `.BK` prices with pre/post-market
bars disabled. Daily Yahoo rows are also fetched unadjusted and retain their
per-series receipt time and file hash. Separate `ADVANC.BK` and `KBANK.BK`
Yahoo daily histories are supplemental only: they do not satisfy or replace
the mandatory `set_web_daily` official SET history required by Task 3. Yahoo
prices or action metadata are never described as official SET data or an XD
announcement.

The Afternoon event cutoff is 12:30 ICT, receipts close at 12:50, inference
starts at 12:52, and confirmed persistence must occur before 13:00. Each
retrieval records the actual receipt time; a provider delay, missing bar,
invalid OHLCV row, or post-cutoff receipt is not repaired by backdating.
Transient Yahoo errors use bounded retries with backoff; a rate limit stops
retries for that request batch.

Task 2's frozen feature calculations structurally map Yahoo `^GSPC` to the
`SP500` return features, `^IXIC` to `NASDAQCOM`, and Yahoo `^VIX` OHLC to VIX
level/return/range features. These use compatible price units and unadjusted
close/OHLC fields, but exact numeric parity against the training FRED/Cboe
vintages has **not** been verified. The inputs retain Yahoo provenance and a
degraded-source warning; this document makes no FRED/Cboe parity claim.

## Missing-minute rule

Within a session, the shared materializer can fill a gap after the first
observed bar by carrying the preceding close into OHLC, setting volume to zero,
and marking the row `is_imputed`. It does not synthesize leading bars, cross
sessions, or fabricate a closing auction. Model adapters retain each handoff's
training semantics: the staged Task 2 and Task 3 feature builders receive only
observed source bars unless their own contract explicitly supports synthetic
rows. The fill remains marked for any future adapter that consumes it.

## Remaining live-data gates

* No XD/dividend ledger with a completeness-through-date proof is currently
  wired into the input provider. Per the pinned v9 fallback, inference can
  proceed without that ledger; the result is marked degraded and the missing
  ledger is recorded in its warning. This is not evidence that no XD occurred.
* Same-day ^N225 and ^HSI opens are also optional under the pinned v9 fallback.
  When absent or received after cutoff, inference can proceed with the model's
  documented missing-feature behavior and is marked degraded. Historical
  imports received after cutoff are never presented as timely live inputs.
* Yahoo symbol normalization accepts the required peer equities, including
  KKP and TISCO. The live collector schedule still needs to request the complete
  set of eight equities; schema support alone does not produce fresh peer data.
* Yahoo reference histories have not been proven numerically equivalent to the
  Task 2 Afternoon training sources (FRED/Cboe). The Yahoo-first source mapping
  is explicit, but exact historical-value parity remains unverified and must
  remain visible as a degraded-source warning.
* S50 futures are not declared as a mandatory input to these pinned v9
  releases' executable inference interface; the v9 primary/fallback logic and
  its exact feature needs are preserved. No S50F27-to-continuous-series parity
  is claimed.
* Historical replay receipts describe when data was imported, not when it was
  originally observable. Replay metrics do not establish historical on-time
  live readiness.

## Verification boundary

The adapter/unit/API tests exercise contracts, source routing, cutoff and
receipt filtering, missing-bar marking, compatibility, Task 3 degraded-input
handling, and SET tick rounding.
Pinned handoff golden/self-tests are separate checks. Missing mandatory source/coverage evidence blocks Task 3; documented missing
XD/index-open behavior produces explicitly degraded results. PostgreSQL-backed RPC, RLS, concurrency, and cloud scheduler
verification are also outside local adapter verification.

## November 9 stabilization

See [the incident and operating procedure](archive/CN340_INCIDENT_2026_11_09.md).
`operations.dispatch` is the supported check/prepare/run/recover/replay entry
point. MT5 reads pin an immutable dataset in `mt5_batch_e_bars` and retain source
`pi_securities_mt5`; the source policy in `configs/prediction_sources.json`
requires exact-release owner approval and evidence before LIVE use. The configured primary is now MT5 following the user confirmations below;
`--fallback` selects the preconfigured whole-source Yahoo path. No registry
monkey-patching or release-id replacement is needed.

Task 2 Afternoon now converts instant columns to timezone-aware pandas types.
The model owner approved separate event and receipt admission on November 9:
events end by 12:30, actual receipts are admitted through 12:50, and the pinned
feature/scoring functions and weights are reused without altering timestamps. Same-day Task 3 index warnings now
compare like date types. All degraded snapshot sources are propagated to the
recorded audit warning and excluded from verified-live accuracy.

The adapters consume observed rows directly; they no longer materialize and
then discard synthetic session rows during model preparation. Full original
provenance is still retained in each durable RPC envelope. A request-key/result
readback is required before an actual Supabase acknowledgement becomes confirmed.

The user also confirmed MT5 UTC+7 bar-open exports and VOL in traded shares.
The checked-in source policy records that confirmation and admits the pinned
releases to the source-specific reader. Task 3 still requires at least 21 target
trading days from the pinned MT5 dataset and rejects mixed target M1 sources.
Its optional peer query is bounded to the two prior sessions and today; the
November 6 eight-slot real-model replay produced identical outputs after this
window reduction. The original November 9 outbox payloads remain immutable.


Prepared LIVE snapshots now retain full normalized input values, original receipts,
ingestion times, revisions and coverage in mode-0600 JSON evidence under the
verified APFS outbox directory. Files are fsynced, hashed, bound to the release
and dataset, and never overwritten. Restart loads the same frozen input without
refreshing mutable source tables. Corruption or release/dataset drift fails
closed. No original November 9 input file can be retroactively created as on-time
evidence. At the audit readback, some official daily `retrieved_at` values had
been refreshed to 13:22, preventing a complete historical 12:50 rebuild from
that mutable table; the original audit hashes and outbox outputs remain intact.

## Central morning adapter update — 11 November 2026

For new ADVANC morning executions, `task2-advanc-resnet50-central-v1` selects the
frozen ResNet-50 package from Task2/experimentsCNN at c9056c4. KBANK keeps its
existing morning model. The central snapshot supplies event and receipt boundaries;
the peer CLI's one-minute decision window is not an execution gate. Previous
scheduled SET afternoon bars supply the morning features. Frozen STFT, checkpoint
normalization, two-seed scoring, and 0.50 threshold are preserved. The model's
coverage checks remain meaningful: if its features cannot be built or its runtime
is unavailable, the previous approved ADVANC model is attempted and the output
records the fallback reason and actual model. If neither model can calculate,
the slot retains its explicit failure reason.

Install Python 3.11 dependencies with
`python -m pip install -r src/live_fetcher/model_bundles/batch_e/task2_cnn_morning/requirements_resnet.txt`.
`resnet_frozen.py` contains only inference definitions extracted from the peer
source; the shared STFT implementation matches that checkout byte for byte.
The source manifest and checkpoint hashes are retained. Golden score tests and
an isolated environment verify inference without downloading model weights.

Task 3 morning on 12 November resolves to v9.2 `huber_lite`; the day's inputs still
require the preceding completed SET session. A readiness check made before the
11 November close cannot establish that session's final bars. Fetch after that
close or on 12 November before forecasting. This does not alter earlier saved
predictions or create a new morning prediction for 11 November.
