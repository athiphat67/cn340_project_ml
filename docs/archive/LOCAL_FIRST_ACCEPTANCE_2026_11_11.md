# Local-First status audit — 11 November 2026

## 12 November closure update — supersedes the 11 Nov live-state counts below

The older checkpoint remains as the audit trail for 11 Nov. Current Local API
and database readback now show:

- **Actual (P4): closed for 9–11 Nov.** No selected slot is waiting for an
  actual and no actual remains provisional. Morning closes use Pi MT5 M1/D1
  OHLCV parity received after 16:40 ICT; afternoon closes use final SET daily
  history. The 10 Nov morning refresh persisted and read back 7,072 rows. Its
  derived daily rows cover 71 M1/D1 parity dates. The resolver then moved all
  four 10 Nov and four 11 Nov morning outcomes to `READY` without changing
  predictions or actual values.
- **12 Nov afternoon fallback:** the resolver now accepts only the complete Pi
  MT5 M1 candle starting 16:35 ICT and ending 16:36 as a provisional close
  when SET daily history is unavailable. Local resolve returned `FETCH_PARTIAL`
  for SET history, then read back four provisional outcomes from that candle:
  ADVANC 343 and KBANK 246 for Task 3; Task 2 is `Not Up` for both against the
  first observed afternoon opens (343 and 246). Each record retains the M1
  source, receipt, content hash and event time. Local Metrics readback now shows
  8/8 selected 12 Nov slots with actuals and 0 pending; all eight remain
  provisional (four morning, four afternoon). No Hosted/Supabase sync was run.
- **Metrics (P5): API and Dashboard verified for the selected 9–11 Nov cohort.**
  Coverage is 20 scored, 4 incomplete prediction-evidence replays, 0 awaiting
  actual, 0 provisional, 24 selected. The four 9 Nov morning replay slots stay
  included in descriptive metrics under team approval; their original release /
  snapshot evidence is still missing. Task 2 N=12 accuracy is 58.33% against
  Always Not Up at 50.00% on the same 12 samples. Task 3 N=12 MAE is 1.3301 THB
  and RMSE is 2.0973 THB. Task 3 paired baseline N=0 because these historical
  outputs did not save a no-change anchor; the API correctly leaves MSE
  improvement unavailable. Results are descriptive (N<30).
- **Dashboard check:** the live Metrics page for 11 Nov showed 8/8 evidence
  complete, Task 2 accuracy 75.0%, and Task 3 MAE 2.50 THB. This was verified
  after Local API restart and the resolver readback.
- **XD:** the runtime accepts the existing 11 Nov scoped no-event evidence for
  12–13 Nov as-of its recorded receipt. Positive SET calendar events can now be
  represented in the same ledger with XD date, per-share amount, announcement
  availability time, official source URL and evidence SHA-256; they are admitted
  only when the ledger check is available by the prediction receipt cutoff.
  This is a ledger-driven path, not an automatic SET announcement poller.
- **Task 3 (P1): afternoon v9 is verified; morning v9.2 integration is ready,
  first live run pending.** The 11 Nov afternoon run produced ADVANC 344 and
  KBANK 245 with `task3-v9-prereg-2026-11-09` / `hgb`, as the afternoon
  contract requires. v9.2 is the morning primary, not the afternoon model. The
  12 Nov read-only Dashboard preflight resolved both morning Task 3 slots to
  `task3-v9.2-morning-huber-lite-2026-11-11`. The 02:52 ICT Morning-only
  end-to-end readiness check showed Task 2 GOOD for both symbols and Task 3
  DEGRADED for both. Its details showed prior-session Yahoo references for
  ^N225/^HSI; Task 3 remained eligible to Predict with available/approved
  fallback handling. Readiness-only performs no inference and wrote no
  prediction. Fetch current morning inputs, recheck, and observe the real
  four-slot run after inputs open.
- **Routine Sync (P3): manual retry and restart recovery verified.** With the
  one-time authorized Hosted-write gate enabled, the 11 Nov snapshot retry
  returned `DELIVERED` with the same sync ID and payload hash; exact readback
  preserved the Hosted receipt and showed attempt count 2. After restarting
  into the normal gate-off configuration, the outbox still read `DELIVERED`.
  The gate is OFF outside that authorized action. Migration 022 mirrors runs,
  attempts and selections only; Actual and Metrics stay local.

Verification since the 11 Nov checkpoint: 130 focused tests passed across the
Actual resolver, XD ledger/adapters, Metrics API and dashboard aggregation;
99 Local acceptance/sync/Task 3 regression tests passed (one opt-in test skipped);
7 Routine Sync unit tests passed. The running browser Dashboard and live API
were checked against 11 Nov data. This update also records a successful
idempotent Hosted retry/readback, gate-off restart recovery, 37 storage tests,
and a 12 Nov read-only v9.2 morning Dashboard preflight. Pi M1 history reads now request
1,000 rows per Data API page (previously 500): the first readiness check timed
out at 240 seconds, while the 1,000-row check returned in 132 seconds without
writing results. No Actual/Metrics data, commit or push was changed.

## Metrics A–D checkpoint — 11 Nov, supersedes earlier Metrics counts

Implementation now provides a single Daily/Cumulative Metrics Dashboard using the
existing read-only evaluation API, with slot evidence and disjoint status counts.
Always Not Up comparison and Task 3 No-change anchors follow Final Spec §7.3.
New Task 3 outputs store the original admitted baseline anchor and snapshot/cutoff
provenance; old outputs are not changed. Baseline comparisons use matching samples.

Actual catch-up fetched and read back 7,074 MT5 rows, then resolved 9–11 Nov via
existing sources. SET rows for 9/10 Nov passed exact readback. SET history for
11 Nov did not return target rows passing validation (FETCH_PARTIAL); its afternoon
actuals remain pending. Morning 10/11 Nov remain provisional under the original
M1/D1 finality gate. Earlier final/provisional outcome revisions are retained.

Current selected results for 9–11 Nov:

| Date | Scored | Awaiting actual | Incomplete prediction evidence |
|---|---:|---:|---:|
| 9 Nov | 4 | 0 | 4 |
| 10 Nov | 8 | 0 | 0 |
| 11 Nov | 8 | 0 | 0 |
| Total | 20 | 0 | 4 |

Twelve scored target slots are provisional. Task 2 N=12: accuracy 58.33%, with
the current Always Not Up comparison on those same samples. Task 3 N=12: MAE
1.3301 THB, RMSE 2.0973 THB.
No paired historical regression baseline is claimed because these selected old
outputs did not retain their anchors. The four 9 Nov morning outputs remain
incomplete because release/snapshot metadata was not recovered; their actuals are
present. The team approved including these replay rows in primary descriptive
metrics while retaining the incomplete-evidence count; they contribute two samples
per task. These are descriptive project-review results, including replay, not
verified LIVE-only performance or statistical skill confirmation.

Browser acceptance exercised Daily/Cumulative, daily drill-down, confusion matrix,
prediction/actual evidence and mobile layout without page/table overflow. The
Dashboard's Collect actuals action for 10 Nov returned SET READBACK_VERIFIED and
MT5 READBACK_VERIFIED, retained N=4 per task and left morning finality provisional.
A stale-score-on-date-change issue and inherited wide-table styling were corrected.

Verification: targeted evaluator/adapter/actual/dashboard/workbench regression
**234 passed in 5.75s**, plus opt-in isolated PostgreSQL acceptance **1 passed in
9.16s**. Hand-checked cases cover confusion matrix orientation, precision/recall/F1,
paired MSE improvement (positive/negative/zero-baseline), pending and missing-anchor
samples, actual revisions, N=0 and one target counted once. Actual API values were
independently recalculated from its scored slots. Python 3.11 CI imports, full
`src` syntax compilation, JavaScript syntax and diff checks passed. Full repository
CI was attempted and stopped during collection at the pre-existing missing module
`src.data_ingestion.intraday_30m.normalize_itick_30m`; it is not reported as green.

Evidence: [Desktop](../../outputs/local_fallback/metrics_acceptance_20261111T162759Z/desktop.png),
[Mobile](../../outputs/local_fallback/metrics_acceptance_20261111T162759Z/mobile.png),
[API snapshot](../../outputs/local_fallback/metrics_acceptance_20261111T162759Z/dashboard.json).
Changed files for this checkpoint:

- `src/live_fetcher/operations/workbench_evaluation.py`: selected summary, baseline pairing, explicit MT5 refresh.
- `src/live_fetcher/operations/local_data.py` and `local_fallback.py`: fetch-only persistence without inference.
- `src/live_fetcher/operations/server.py`: validated boolean refresh request.
- `src/live_fetcher/prediction/batch_e_adapters.py`: retain admitted no-change anchor metadata on new outputs.
- `public/dashboard/app.js`, `public/dashboard/styles.css`, `public/index.html`: single responsive Metrics view and collection action.
- `tests/test_workbench_evaluation.py`, `tests/test_local_fallback.py`, `tests/test_local_data_handoff.py`, `tests/test_dashboard.py`: formula, contract, fetch-only and UI regressions.
- This Acceptance Report and Final Spec §7.3: decisions, runtime evidence and limitations.

No model weights, stored predictions, candidate choices or existing
actuals were rewritten. New actual/evaluation revisions were stored locally;
no Hosted changes, commit, push or deployment were performed for this change.

## XD scoped acceptance — CLOSED for remaining project dates

The three user-supplied SET screenshots are archived with source URLs and SHA-256
in `outputs/local_fallback/xd_evidence/2026-11-11/manifest.json` and the XD ledger.
Inspection/receipt is **11 Nov 2026 22:16:39 ICT**; capture time is unknown.
They corroborate no announced XD for ADVANC/KBANK on 9–13 Nov, including prior
SET session 6 Nov via the Rights & Benefits history. The runtime uses this new
proof only after its receipt and for named targets through 13 Nov; historical
cutoffs retain their original evidence status. For 12–13 Nov, status is
NO_ANNOUNCED_XD_AS_OF_CHECK; later announcements supersede this evidence.

The reader retains earlier evidence and chooses the latest admissible proof,
checks coverage of both target and previous SET session, and preserves receipt
and content hash into snapshots. Target/previous-session no-XD therefore yields
D=0 and xd=0 without an XD Missing/Degraded reason. Other data gaps remain visible.
Regression exercises actual Task 3 models for all four slots with isolated,
date-shifted bundled CSV fixtures; these runs are tests, not future forecasts.
See [XD ledger verification](../XD_LEDGER_VERIFICATION.md) for the evidence blocks.

Verification: `test_local_fallback.py`, `test_batch_e_adapters.py` and
`test_local_data_handoff.py`: **92 passed in 4.86s**. Python 3.11 dependency
imports, affected-module syntax, three archived image hashes and diff whitespace
checks passed. Backend was restarted with no queued/running jobs and its health
API reports backend/database AVAILABLE. Broad repository CI was not rerun; its
previous collection failures remain outside this XD change.

## Later checkpoint: 9 November recovered output

Eight 9 Nov candidates were imported from recorded terminal output and selected
as `HISTORICAL_REPLAY`; this paragraph supersedes the earlier statements below
that the 9 Nov slots were unselected. The morning source is
`outputs/predictions/2026-11-09/morning_dry_run.json`; Task 3 retains the raw
338.676747727909 / 241.6373930864285 values. The afternoon source is recorded
command output in Codex thread `01a1bedd-04fc-7b73-aa1c-768a17fd8650`:
Task 2 Not Up / Up, Task 3 338 / 241. Afternoon Task 3 has recorded observed time
12:58:14.768941 ICT; other imported output times are unavailable and remain null.
Original snapshot contents and a reproducible environment were not recovered;
input availability before cutoff and absence of leakage remain unverified.

Local evaluation API reports eight retrospective selections with actuals, of
which four afternoon slots score and four morning slots remain pending because
required release or snapshot identifiers are missing. None of these eight is in
the at-deadline cohort. The authorized 9 Nov Hosted snapshot was delivered as
sync `b06dcb2a-cff4-506e-8d0a-4736e9800aa8`, SHA-256
`e73b7a89629cf2d11131fe320f519256be6e621c6b0428ac3e1c0f570fb22fb6`.
The following audit sections describe the earlier checkpoint.

This checkpoint supersedes older progress claims where they differ. It records
current code and observed evidence, not a new milestone. Predictions already sent
via LINE are user-delivered; candidate selection is solely the database/analysis
choice. Candidate selections below were made only from user-authorized evidence;
this checkpoint does not infer unresolved 9 Nov selections.

## Current decisions

- Morning submission classification is before 09:30 ICT; afternoon before 13:00.
  Predict, local save and candidate selection remain allowed after those times.
- Preserve execution start/finish, local persistence, Candidate output time,
  database recording time and sync receipt separately. `candidate_at` comes from
  the immutable output attempt; `recorded_at` records when the user actually
  selected it. Metrics classify output timing by `candidate_at`, while choices
  recorded after actual availability remain visible in retrospective coverage.
  Imported timestamps without inference evidence carry an explicit proxy source.
- Every new prediction is an immutable attempt. Candidate changes append events,
  retain the logical slot and use revision checks; they do not edit predictions.
- S50 is no longer a requirement of any executable model in the active Task 3
  bundle. The old S50 parity acceptance item AC07 is obsolete for this bundle;
  continuous futures mapping and historical XD infrastructure are not release work.

## P0–P5 status

| Phase | Current status | Evidence and boundary |
|---|---|---|
| P0 policy/clocks | PASS for Local Workbench | 09:30/13:00 operational classification; late-save tests and real PostgreSQL late-selection/late-prediction scoring. This does not claim every legacy scheduled LIVE path implements the same policy. |
| P1 local input/prediction | PASS for exercised paths; next-morning live input unobserved | 11 Nov afternoon fresh Pi/Yahoo fetch and 4 saved PASS outputs, event cap 12:30. ADVANC morning ResNet actual stored-input trial PASS, history 10 Nov, actual-model metadata retained. Task 3 v9.2 registered; 20 bundle examples and four CSV runs passed. Its first new live morning remains to be observed. |
| P2 candidates | PASS in isolated DB/backend integration; 10 Nov and 11 Nov both rounds selected | All eight task/symbol/round slots; selection/change, same-selection retry, stale revision conflict, original attempts retained, and deadline history. Four 10 Nov morning slots are selected from the user-confirmed JSONL; four 10 Nov afternoon slots are selected from the matching persisted preview run in the temporary ZIP archive; both 11 Nov rounds have four-slot selections from matching output/time clusters. The 9 Nov evidence remains unresolved. |
| P3 sync | Controlled Hosted acceptance recorded previously; authorized 10 and 11 Nov snapshots delivered; routine delivery OFF | Migration 022 and controlled Hosted RPC/HTTP retry/readback passed previously. The 10 Nov snapshot was synced again after the afternoon selections; 11 Nov was also synced through the existing Hosted RPC. Exact payload/hash readback returned DELIVERED. The restarted backend still reports hosted_write_enabled=false. |
| P4 actual | PARTIAL operational coverage | 10 Nov morning actuals are Pi MT5 PRELIMINARY; 10 Nov afternoon has final SET actuals; all eight 11 Nov outcomes now resolve from MT5 M1/D1 parity as PRELIMINARY. Nov 9 morning Actuals exist but their replay predictions have incomplete release/snapshot evidence. Official SET refresh for 10–11 Nov still returns stale/missing target rows. |
| P5 metrics/end-to-end | PASS calculations/API; PARTIAL evidence acceptance | Local API shows 20/24 evidence-complete selected targets and four 9 Nov morning replay targets with incomplete prediction evidence. Team-approved replay samples are included in main descriptive Task 2/3 metrics and N. Twelve outcomes remain provisional; the incomplete-evidence count stays visible. Metrics timing uses candidate output time, while recorded selection time remains separately visible. |

## Verification performed

Command:

```sh
CN340_TEST_LOCAL_DB=YES .venv/bin/python -m pytest \
  tests/test_local_first_acceptance_db.py tests/test_workbench.py \
  tests/test_workbench_evaluation.py tests/test_workbench_sync.py \
  tests/test_workbench_live.py tests/test_local_round_metrics_e2e.py \
  tests/test_round_outcome_preview.py tests/test_local_dashboard_path.py \
  tests/test_resnet_central_adapter.py -q -p no:cacheprovider
```

Result: **87 passed in 14.26s**. Syntax compilation and `git diff --check` passed.
The new opt-in integration test creates a unique database in the existing local
PostgreSQL container, applies only Migration 022 there, and drops that database
in `finally`. Cleanup check found no `cn340_acceptance_*` database remaining.

The test uses clearly synthetic 2099 data and covers:

- eight logical slots, repeated immutable predictions and confirmed selections;
- no-selection/no-actual pending state, provisional and final score groups;
- classification accuracy 1; regression MAE 2 before candidate replacement and
  MAE 1 after replacement; unique sample counts remain one per target;
- selection before/after deadline and after actual receipt, same-choice retry,
  revision conflict, late first selection without a fabricated deadline event, and a
  genuinely new late prediction in the retrospective group;
- reconstruction in a separate Python backend process with identical metric output;
- real PostgreSQL Migration 022 RPC dispatch, exact readback, receipt-preserving
  retry, simulated lost response after commit followed by recovery, rejection of
  conflicting payloads, and one mirror entity per ID.

This is backend Application + real SQL integration, not a fresh browser interaction.
Fixtures inject actuals to test scoring; they do not prove current external publication.
Restart is a new backend Python process, not a Docker/MT5/OS restart. Sync here uses
a local SQL RPC adapter, not Hosted HTTP; prior Hosted evidence is separately cited.

The broader repository CI command was also attempted earlier this session and
failed collection at four imports: absent `normalize_itick_30m` and vendored tests
importing absent `src.task2.session_cnn`. Do not report the full repository suite
as green. These paths were not repaired by this audit.

## Observed local runtime

- Backend and database AVAILABLE, no active/queued jobs.
- Candidate API has all four slots in each of the six rounds, 9–11 Nov.
- Four 10 Nov morning slots are selected: Task 2 ADVANC Not Up (P(Up)=0.427171),
  Task 2 KBANK Up (P(Up)=0.506130), Task 3 ADVANC 339 THB, and Task 3 KBANK
  243 THB. The source JSONL has no inference timestamp; the user authorized the
  file mtime, 09:12:45 ICT, as a clearly labeled `source_file_mtime_proxy` for
  `candidate_at`. Actual DB selection time remains separately recorded on 11 Nov.
  The Task 3 file warns that `ols_atc` fallback was used, `fut_post` was missing,
  and XD ledger status was unverified; output readiness was DEGRADED.
- Four 10 Nov afternoon slots are selected from temporary archive
  `/private/tmp/cn340_prediction_logs_2026-11-09_10.zip`, entry
  `run-20261110T055753Z-0d7a8ce3ba6d49eca0b0e1c56c6e5e13.jsonl`, whose manifest
  stage is `PERSISTED_PREVIEW_RUN` (ZIP SHA-256
  `6e6f5451528fa0e34e70c02ccc34d81e4ba252f0cacdb615f38a585faa5b5946`). The
  archived execution-finish timestamps are 12:58:39–12:58:45 ICT, before the
  13:00 deadline. Values match the user's 10 Nov afternoon message: Task 2
  ADVANC Not Up (P(Up)=0.248373), Task 2 KBANK Up (P(Up)=0.529965), Task 3
  ADVANC 337 THB and Task 3 KBANK 243 THB. Each `candidate_at` uses the archived
  `execution_finished_at`; the archive path, entry, hash and timestamp source are
  retained as import provenance.
- Candidate time is the prediction output time (with provenance); `recorded_at`
  is when manual selection was committed. Metrics classify the at-deadline cohort
  by Candidate time. These four choices also appear in retrospective coverage;
  current/flexible excludes them because selection was recorded after the actual
  data had arrived.
- Provisional Pi MT5 outcomes are ADVANC reference 340 / actual 337 (Task 2 Not
  Up correct; Task 3 absolute error 2 THB) and KBANK reference 242 / actual 243
  (Task 2 Up correct; Task 3 absolute error 0 THB). Dashboard metrics show one
  descriptive sample per task/symbol and provisional finality; they are not
  official final scores and do not satisfy a 30-target recommended sample.
- Authorized Hosted sync: sync ID `4d3351b9-67da-5ee8-9217-f0d4de4b21e9`,
  status `DELIVERED`, payload SHA-256
  `e0e0f9e9a9342ff3e7f9dd3d0d6075578b18a5438a24c7dcbdf03f5bae8ee1be`, server
  receipt `2026-11-11T14:06:08.288133+00:00`. An older 10 Nov envelope remains
  PENDING; the 14:06 and subsequent 14:38 delivered snapshots supersede it.
- Updated authorized 10 Nov Hosted sync after importing the afternoon run: sync
  ID `48fe2176-8ccf-5e89-8e24-464916ac48bb`, status `DELIVERED`, payload SHA-256
  `6203c64ea34abf5ccd88f6a7f8c65ef46fa588cbb7552ddb264f6a2b7c2530cf`, server
  receipt `2026-11-11T14:38:49.925925+00:00`.
- 11 Nov morning: the four matching outputs are Up / Up, 338 THB ADVANC, and
  243 THB KBANK. The selected attempts share output time 09:04:00.623 ICT and
  source `attempt_finished_at`, before the 09:30 deadline. 11 Nov afternoon:
  outputs are Not Up / Up, 344 THB ADVANC, and 245 THB KBANK, at 12:34:34–12:39:32
  ICT from a single run, before the 13:00 deadline. Their manual DB record times
  remain separate and occurred later.
- Authorized 11 Nov Hosted sync: sync ID `d988ce51-06f9-58fb-ad61-2aa2fe106def`,
  status `DELIVERED`, payload SHA-256
  `7a83a7afcb65453a0100de4d2a35d786ea57c63fe3a7b4db47e37eb9fedc6d3f`, server
  receipt `2026-11-11T14:23:57.665201+00:00`.
- Evaluation API for 11 Nov reports eight selected candidates with eight actuals
  pending. No prediction values were treated as actuals.
- Refreshed Metrics Dashboard for the selected-by-deadline cohort reports 16
  selected, 8 with actual, 8 pending actual, 8 unselected and 0 excluded. The
  four 10 Nov afternoon actuals are final from `set_web_daily`: Task 2 ADVANC and
  KBANK classifications are both incorrect; Task 3 ADVANC MAE/RMSE are 1 THB and
  KBANK MAE/RMSE are 0 THB. Each target has N=1 (`SMALL_SAMPLE`), so these are
  descriptive values rather than robust performance estimates.

## Hosted activation and limits

`sync_date()` checks the backend process environment for the exact value
`CN340_LOCAL_FIRST_SYNC_ENABLED=YES`. Adding this variable only to `.env` does
not activate it: the launcher deliberately does not source that file. The running
backend's GET `/api/workbench/sync` reported `hosted_write_enabled=false`.

For an explicitly authorized routine delivery session, start the backend with:

```sh
CN340_LOCAL_FIRST_SYNC_ENABLED=YES ./scripts/run_live_fetcher_local.sh
```

An existing listener must be stopped normally before launching its replacement.
The flag allows an explicit Sync action; selecting a candidate does not itself
send it to Hosted. Credential aliases are present in protected local config;
`_hosted_storage()` reads aliases from process environment or mode-0600 `.env`,
and validates the project against source policy. No credential values are recorded.

The Migration 022 envelope currently mirrors **runs, attempts and selection events**.
It does not include workbench outcomes/evaluations. Actual resolution and metric
calculation are local. Hosted storage is not yet a complete Actual/Metrics replica.
Prior Hosted safety/backup/test evidence is in Final Spec section 11.2. This audit
neither reapplied migrations nor changed Hosted state or routine activation.

## Source/model limits and what can stop

Verified directly from fitted `models.joblib` column lists: morning huber_lite
has 14 features per symbol, ols_atc has six, afternoon hgb has 24, ols_small has
three/two. None contains `fut_post`. Retired artifacts/feature registries can still
mention S50; those mentions do not make it an active requirement.

XD evidence already recorded from SET X Calendar on 10 Nov covers 10–17 Nov for
ADVANC/KBANK, including the remaining project dates 12–13 Nov. It retains the
original check timestamp and supports scoped zero-XD input as of that check;
it is not a fresh 11 Nov verification or a guarantee against a later announcement.
No larger historical XD collector is needed for this project scope.

Approved MT5/Yahoo sources can be used without resolving continuous-futures parity.
Missing bars, unverified external freshness and model fallback remain visible.
A temporary IPC outage should not destroy saved results; stored-input prediction
still requires enough history for an approved model. No infrastructure expansion
is needed to claim the current exercised local workflow.

## Remaining closure work

1. Resolve the 9 Nov message evidence. The available 9 Nov afternoon records do
   not contain a complete four-slot batch matching 338/241, and the 9 Nov
   morning temporary output has no inference timestamp; leave those slots
   unselected until a matching output and usable time provenance are found.
2. Fetch the completed 11 Nov session and current external references before the
   12 Nov morning forecast. Confirm actual model/release and save/readback then;
   do not fabricate those future inputs now.
3. Resolve missing actuals by date and inspect source/finality; pending actuals
   must remain pending until the right bar/reference/official close exists.
4. If Hosted backup is desired, activate the process flag and explicitly Sync the
   selected snapshot. A new complete real-data routine sync is unobserved while OFF.
5. UI interaction across every page and a complete real selected-run → final-actual
   score path remain acceptance boundaries. Predictions and Metrics were checked
   in the live Dashboard for 10–11 Nov data. A schema for syncing
   actual/metric replicas is optional follow-up only if Hosted needs those data.

This checkpoint includes four explicitly authorized 10 Nov morning Candidate
selections, four 10 Nov afternoon selections from the recovered persisted preview
run, and eight 11 Nov selections matched to the user's message evidence, with an
authorized Hosted snapshot for each date. No candidates for 9 Nov were selected.
No commit/push/merge was performed.
