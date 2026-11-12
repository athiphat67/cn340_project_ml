# WB4 Development Handoff — Experimental Outcomes & Metrics

**Status: WB4 implementation complete / ready for WB5, with data limitations recorded.**

WB4 adds Local Dashboard outcome resolution and experimental evaluation around the accepted WB1–WB3 run, input snapshot, adapter, and job flow. It does not change model contracts, model weights, features, cutoffs, readiness policy, or the canonical LIVE prediction path.

## How it works

- `POST /api/workbench/evaluations/resolve` resolves the selected trade date and round, validates candidates through the existing `preview_outcomes` and `validate_round_outcome` contract, then evaluates persisted workbench attempts.
- `GET /api/workbench/evaluations?date=YYYY-MM-DD` reads local outcomes/evaluations and returns metrics. The Predictions page presents the latest result per target/release and the evaluation history count.
- Additive local tables are created by `workbench_evaluation.ensure_schema()` in the existing loopback PostgreSQL: `workbench_outcomes` stores immutable resolution revisions and provenance; `workbench_evaluations` pins an attempt, run, release, snapshot, outcome revision, run mode, readiness and eligibility status.
- An outcome revision is keyed by the complete validated evidence, including source content hash. An evaluation is idempotent by attempt + outcome revision + evaluator version. Reruns remain in durable evaluation history. Metrics use explicit candidate-selection events and count one target per date/round/task/symbol in each cohort and model/path/source/finality group.
- All experimental rows have `verified_live_eligible=false` for replay. Historical replay remains visibly distinct from LIVE.

## Target definitions and metric rules

The resolver uses `configs/prediction_rounds.json` and the existing round-outcome validator. It does not infer one task's label or horizon from another.

- **Task 2 Morning:** official raw M1 open at 10:00 against the complete M1 close ending 12:30; finality requires the existing post-16:40 M1/D1 parity evidence. `Up` means actual close is strictly above the reference; equality is `Not Up`.
- **Task 3 Morning:** the validated raw 12:30 terminal-session close in THB, with the same finality evidence.
- **Task 2 Afternoon:** official SET daily close including auction against the approved first afternoon M1 open at/after 13:55.
- **Task 3 Afternoon:** official SET daily close including auction in THB.

The current Metrics panel reports Task 2 accuracy, per-target correctness, confusion matrix (actual rows, predicted columns), precision/recall/F1-Up, specificity, and balanced accuracy when defined; it reports P(Up) score RMSE only when valid probabilities are stored for every sample. Task 3 reports per-target signed/absolute errors, MAE, and RMSE in THB. Metrics group by explicit selection cohort, task/symbol/round, model release and actual model, stable input path, actual source, and finality. Values defined at N=1 are descriptive; undefined formulas are null with reasons. Thirty distinct target dates per group is a recommendation for stronger evidence, not a display gate.

## Acceptance evidence

### Browser flow

Historical pre-P5 WB4 verification was tested in Chrome at `http://127.0.0.1:7860/#/predictions` before the P4 local SET catch-up below:

1. Selected trade date **2026-11-09** and both rounds, then used **Resolve outcomes & evaluate**. The page showed 4 final Morning outcomes, 4 blocked Afternoon outcomes, saved prediction/actual pairs, release identity, input quality, run/attempt references and actual-source hashes. It displayed `verified_live_eligible=false` and did not show metrics with an insufficient one-date sample.
2. Repeated the same resolution from the Dashboard. Database evaluation count remained 76, with no duplicate evaluation keys.
3. Selected **2026-11-10** and resolved both rounds. The page displayed all eight slots as `WAITING / target_not_finished`, with no invented prediction or actual value.
4. Refresh/reload retained the outcomes and evaluation results from Local PostgreSQL.

### Local PostgreSQL readback

The only schema and outcome/evaluation writes were made through the existing local workbench guard to the loopback PostgreSQL container. The database volume was preserved. No hosted or canonical write path was called.

- `workbench_outcomes`: latest 2026-11-09 history has 12 `READY` and 4 earlier `BLOCKED` revisions. The newer final SET rows do not overwrite the earlier blocked outcomes.
- `workbench_evaluations`: 160 durable rows after the P4 resolver run; latest afternoon evaluations reference the final outcome revisions. All remain experimental and `verified_live_eligible=false`.
- Selected run references: `7a1f1c56-a0fd-49b5-8048-610b7157a395` (Task 2) and `14f0e511-c980-4ee0-b953-7317ff158f8f` (Task 2/3, both rounds).
- Representative Morning provenance: ADVANC M1/D1-final close **339 THB**, content hash `32e788dd16e9…`; KBANK **240 THB**, content hash `f94392b909a6…`. Both are from persisted `pi_securities_mt5` receipts and pass the existing finality/contract validator.
- Morning local DB proof: GET returned Task 2 and Task 3 ADVANC/KBANK rows `SCORED/READY`; all four use final Pi M1/D1 parity received after 16:40 ICT, and Task 2 references the 10:00 ICT bar.
- Representative linked results: Task 2 ADVANC evaluation `78769340-c858-4805-932c-8b98bf33adea`, attempt `7565e87c-eb04-4f76-a101-85e67370d1ba`; Task 3 ADVANC evaluation `57870cb1-68e6-4b85-ae4f-c3d9dd0129b8`, attempt `5c41ec5c-1140-431a-973b-f9b1d6b21e44`. Both link to the run, release, snapshot and outcome revision in PostgreSQL.
- Historical P4 metrics readback (before the P5 display change): the four available Morning groups had one distinct target date and the earlier implementation showed `INSUFFICIENT_SAMPLE` without accuracy, MAE, or RMSE. Current P5 displays defined metrics as descriptive small-sample values.

### Revisions, missing truth and reruns

- Existing local Pi history contains seven persisted receipt revisions for each ADVANC and KBANK 12:30 M1 close on 2026-11-09. Those revisions have seven source hashes but the same close value. WB4 keys outcomes by evidence hash and keeps older outcomes immutable; a focused test verifies a changed source hash produces a distinct resolution revision. No changed actual price was present to claim an end-to-end changed-value revision.
- Afternoon 2026-11-09 actuals are now resolved from the visible SET historical-trading source. A local readback confirmed ADVANC close **339 THB** and KBANK close **241 THB**, with their source page hashes and retrieval/recording timestamps. The resolver keeps the earlier blocked outcome revisions and appends final SET-based outcomes and evaluations.
- The SET fetch is on demand for the date selected in `POST /api/workbench/evaluations/resolve`; there is no bulk startup scan, and Predict/GET do not wait for or trigger the fetch. If the local `daily_market_history` relation is absent, this explicit resolver's loopback-only schema initialization creates the narrow 009 table shape plus `recorded_at`, applies RLS/service-role grants, and asks PostgREST to reload its schema. It does not apply migration 013 or write to Hosted Supabase.
- The fetch inserts missing daily rows without overwriting an existing row, then verifies local readback. A second real local HTTP POST returned `READY`; outcome/evaluation IDs and counts stayed stable: 2 daily rows, 8 afternoon outcome revisions, 76 afternoon evaluations, and 160 total evaluation-history rows. A GET after starting a fresh server on port 7861 returned the same 160-row history, with all four latest afternoon rows `SCORED/READY`. Repeated target values remain idempotent even if the fetched page hash changes; focused tests also cover changed target values and the missing-symbol case.
- P4 code and local acceptance are complete. A bulk startup scan and a real corrected SET close sample remain follow-ups.
- No real revised official close was available to demonstrate a changed-price correction end to end. A focused test uses a changed close to verify that the prior outcome remains immutable and a distinct final outcome/evaluation revision is appended.
- At the earlier verification time, 2026-11-10 was before both session targets/finality windows, so all eight target outcomes remained waiting. Missing source data and unfinished target time are separate reasons in persistence and the UI.
- Historical reruns exist for 2026-11-09. They remain separately linked in the 160-row evaluation history, while metrics collapse to one attempt per unique target slot/release.

## Tests and checks

- Targeted WB4 + WB1–WB3 regression set: **167 passed** (`tests/test_workbench.py`, `tests/test_live_fetcher.py`, `tests/test_local_data_handoff.py`, `tests/test_local_fallback.py`, `tests/test_batch_e_adapters.py`, `tests/test_rounds_api.py`, `tests/test_yahoo_external_daily.py`, `tests/test_round_outcome_preview.py`, `tests/test_round_metrics_api.py`, `tests/test_workbench_evaluation.py`, `tests/test_global_lease.py`, `tests/test_local_round_metrics_e2e.py`).
- P4 resolver/schema regression subset: **42 passed** across `tests/test_workbench_evaluation.py`, `tests/test_round_outcome_preview.py`, `tests/test_local_round_metrics_e2e.py`, and `tests/test_rounds_api.py`; this includes identical target-value retries, missing-symbol insertion/readback, and append-only changed-close behavior.
- Python 3.11 `py_compile` for the WB4 server and evaluator: passed.
- `node --check public/dashboard/app.js`: passed.
- `git diff --check`: passed.
- Historical/pre-existing browser verification: Dashboard resolve → local write/readback → refresh/reload → metrics/history for available, missing, and not-yet-final target cases. This browser flow was not rechecked during the P4 session; the P4 POST and fresh-server GET were verified through the local HTTP API.

### P5 metrics contract and reference comparison

- The Metrics panel uses explicit `workbench_candidate_selection_events`; it does not infer a candidate from first/latest run order. `at_deadline` uses the last selection before the policy deadline; `current_flexible` uses an on-time inference selected before the earliest valid actual receipt; late/replay/post-receipt selections are `retrospective`. Retrospective classification uses the earliest receipt across outcome history while scoring uses the latest revision for each source/finality. Pending/unselected targets retain their reasons.
- Groups drill by task, symbol, round, selected model release/actual model, stable input-path profile, actual source, and finality. Preliminary MT5 and final SET outcomes stay in separate groups. Each group counts one unique date/round/task/symbol target; reruns and outcome revisions do not inflate N.
- Task 2 shows accuracy, confusion matrix, precision/recall/F1-Up, specificity, and balanced accuracy where defined. Stored `probability_up` can support P(Up) score RMSE against the binary Up indicator; missing/invalid probabilities produce null plus a reason. It is not price RMSE and does not claim score calibration.
- Task 3 shows signed/absolute error per target, MAE, and RMSE in THB. Defined metrics appear at N=1 with a descriptive-small-sample label; unavailable candidates/actuals remain pending, and undefined formulas are null with reasons.
- The supplied `Spectrogram CNN (2).pdf` was used as metric-definition reference only: it reports classification precision/recall/F1, specificity, balanced accuracy, confusion/accuracy, and a score RMSE against binary labels. Its expanding-window/test metrics and trading-return figures are not treated as P5 evidence or copied into local model metrics.

## Known limits and WB5 boundary

- No cohort currently meets the 30-date recommendation. Defined values can appear earlier as descriptive small-sample results; do not treat them as robust performance conclusions until coverage grows. This is a data limitation, not a passing model-performance claim.
- Only the explicitly selected date is caught up per resolver request; there is no historical bulk startup scan. Resolve older dates individually when needed.
- Current local SET rows are available for 2026-11-09. Later dates still require a successful on-demand source fetch and readback before afternoon outcomes can become `READY`.
- Changed-price revision handling is implemented and tested, but no real revised official close sample was available for live evidence.
- WB4 did not write hosted/canonical data. WB5 may add the approved one-click local execution and Supabase prediction write/readback flow behind its own explicit boundaries; it must preserve these outcome/evaluation tables and their provenance links.
