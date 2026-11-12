# Flexible Manual Prediction Workbench Handoff

Date: 2026-11-10 (ICT)

## Delivered

- Dashboard fetches Pi MT5 and Yahoo independently and records per-source results. Failed or partial fetches can retry just the affected source.
- Readiness diagnostics come from each adapter's input requirements and show coverage, missing minute-grid bars, latest event/receipt, quality, and imputed rows for the exact inference snapshot.
- Manual prediction supports `ROUND_AS_OF` and `LATEST_AVAILABLE`. Latest mode may include later market events and receipts for the selected date; it remains exploratory and cannot become LIVE.
- Readiness checks do not save predictions. A Local Preview or Historical Replay runs the existing adapters and automatically saves successful outputs to local experimental history with their snapshot, model release and warnings. JSON, text and CSV downloads remain available if saving fails; the interface reports that failure and offers a manual retry.
- Saved previews receive deterministic run and attempt identities. Retrying a save for the same preview and selection reuses the same run and does not duplicate attempts. Local saves do not depend on staging an outbox delivery; previous held deliveries remain available for mock readback.
- When staged, experimental payloads stay in the local outbox as `EXPERIMENTAL_HELD`; verified-LIVE eligibility remains false. No Hosted write or migration was attempted.

## Evidence

- Local fetch job `91343338-e078-4496-8fd6-04d0b132a1c8` completed. Pi MT5 persisted and read back 72,950 M1 rows plus 364 D1 rows; Yahoo validated and read back 590 rows. Yahoo rejected three invalid `THB=X` rows, recorded in the job diagnostics.
- Post-fetch preview `4ee2e36f-e79e-40fa-96b5-5ea815e6a6b1` ran at 10:55:40 ICT using input events through 10:52–10:53. All four inference adapters returned PASS and all four slots were DEGRADED / EARLY_EXPLORATORY. Outputs: Task 2 ADVANC Not Up (P(Up) 0.2846), Task 2 KBANK Not Up (0.4096), Task 3 ADVANC 337.00 THB, Task 3 KBANK 243.00 THB. Task 3 reported the unverified XD ledger warning. These are exploratory previews, not official predictions.
- Preview did not add prediction runs. A selected Task 2 ADVANC result from preview `93cd8437-40c2-4240-b5df-f754a6c90fce` was saved locally as run `e380b428-8a13-5019-9d06-fbeeba44ae4c`, with one attempt and one held outbox delivery `9ece3361-8841-5f70-b922-c9fd17fb2ee0`. Local mock readback hash matched the payload. Repeating the same save returned the same run ID and retained one attempt/one delivery.
- Regression: 232 relevant tests passed. Python compilation, JavaScript syntax check, `git diff --check`, and HTTP serving of dashboard HTML, JavaScript, and CSS passed.
- Browser automation was attempted, but the computer-use browser initialization timed out. The end-to-end flow was exercised through the same local HTTP API used by the dashboard; browser interaction acceptance remains unverified.

## Use

Open `http://127.0.0.1:7860`, select date and round, choose `Round cutoff` for forecast-safe as-of inputs or `Latest receipts within round cutoff` for exploratory inputs, then use `Fetch Fresh Data` and `Check readiness + model preflight` / `Predict & review`. Export the preview immediately or select successful rows and confirm `Save selected locally`. Saving does not contact Supabase.

## Remaining Boundary

Hosted Prediction writes are not approved. The current selected-save path intentionally persists only to Local PostgreSQL and holds an experimental outbox record. Supabase delivery needs a separately approved Hosted contract and write scope. Real Browser E2E remains to be run when the browser automation surface is available.

## 2026-11-10: Manual journey update

The current dashboard separates Fetch, Check readiness, and Predict. Readiness prepares inputs without running inference; prediction uses the checked as-of time and verifies each snapshot identity before running. Changing the selection or retrying a fetch clears the check. Latest-data mode includes eligible events after the round cutoff, bounded by the selected trade date and actual receipt/ingestion time; results remain experimental or retrospective. The earlier description above limiting latest events to the round cutoff is superseded.

Chrome headless browser interaction on the local dashboard exercised a Pi-only fetch (2,948 rows read back), four-slot Afternoon readiness and prediction (4 PASS, DEGRADED), selection of one result, CSV/JSON/text downloads, duplicate save, refresh, and backend restart. Browser-saved run `4af86a42-d9c6-5420-aecc-cfd01fc33a27` remains COMPLETE with one attempt and one `EXPERIMENTAL_HELD` delivery after retry and restart. A separate browser preview left the prediction-run count unchanged (3 before and after). Morning and Afternoon selections and both data modes were exercised.

For Morning latest-data mode after the model's entry time, Task 2 ADVANC and KBANK are BLOCKED by the existing model's decision-time contract; the dashboard now reports this during readiness. Task 3 returned two retrospective predictions. Latest-data mode does not make such results official. Pi MT5 retries are source-wide; per-symbol fetch retry is not implemented. Local selective save and local mock readback work; Hosted saving remains pending a separately approved contract and write authorization. Relevant regression suite: 235 passed. Browser automation used Chrome DevTools after the computer-use browser surface timed out.

The separate `settrade_web` feed health endpoint returned `error` during the browser check while workbench backend and Local PostgreSQL remained available; the dashboard header identifies this as feed status.

## Afternoon manual operation

1. Open the local dashboard and choose the trade date, Afternoon and **Use round-time data**. Select both tasks and symbols. This mode keeps market events and receipt times within the existing round cutoffs; it does not make the preview Official LIVE.
2. Select the sources to refresh and choose **Fetch data**. Check the latest successful fetch and the latest market time for both symbols. If a source fails, retry that source from the fetch history, or select only that source and fetch again. Existing stored data remains available; check its timestamps before using it.
3. Choose **Check readiness**. Review each slot and its input details. A supported fallback can produce DEGRADED rather than BLOCKED; an actual missing mandatory input remains BLOCKED. If settings or data change, check readiness again.
4. Choose **Predict** and inspect all results and warnings. Export Text or JSON before deciding whether to save selected results locally. Preview does not write prediction results to the database. Hosted delivery is not enabled.

On 2026-11-10 at 11:46 ICT, the round-time path ran 4/4 slots from the stored 11:33 market inputs; all were DEGRADED because the 12:30 bar was not yet available and Task 3 reported its unverified XD ledger fallback. Before using a later forecast, fetch again and inspect actual event and receipt times. This is an operator-driven workflow; no process is waiting or automatically fetching the final bar.
