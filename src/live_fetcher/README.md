# Live Fetcher

`src/live_fetcher` reads minute bars for ADVANC, KBANK and their peers.
It builds model inputs and runs the team's Task 2 and Task 3 models for the 8 daily slots:
2 rounds (morning and afternoon) × 2 tasks × 2 symbols.
It then saves each attempt and scores it against the actual result.

The delivered system is the **local Docker pack** in [`deploy/local_pack/`](../../deploy/local_pack/).
Everything it runs is listed under "Main path" below.
The read-only review site on Vercel (`api/`, `public/index.html`) shares some of that code.
Files in the last table belong to earlier designs and are not used by either.

## Run it

| What | Command |
|---|---|
| Docker pack (what the professor runs) | `docker compose -f deploy/local_pack/compose.yaml up -d --build`, then open http://localhost:7860 |
| Dev server on the Mac (uses the dev DB containers) | `scripts/run_live_fetcher_local.sh` |
| Replay one past day, both rounds | `CN340_LOCAL_WORKBENCH=1 CN340_LOCAL_SUPABASE_URL=http://127.0.0.1:55441 .venv/bin/python -m src.live_fetcher.operations.local_data preview --date 2026-12-11 --round both --historical-replay` |
| One backfill pass | `.venv/bin/python -m src.live_fetcher.operations.auto_backfill --once` |
| Tests | `.venv/bin/python -m pytest tests src/live_fetcher -q -p no:cacheprovider` |

## Rounds and data

| Round | Event cutoff (last bar used) | Deadline |
|---|---|---|
| Morning | 09:20 | 09:30 |
| Afternoon | 12:30 | 13:00 |

The user can press Predict at any time.
Bars after the event cutoff are never used.
An attempt saved after the deadline is marked late, but it is still kept.

Where the bars come from (contract `yahoo_with_mt5_history` in [`configs/prediction_sources.json`](../../configs/prediction_sources.json)):

1. **Stored MT5 history**, up to 2026-11-16 (the demo account has expired). It is used first for any day it covers.
2. **Yahoo 1m**, the primary source for every later day. Each symbol-day uses one source only.
3. **SET website chart** (`set_web_chart_1m`), a secondary source:
   - It fills only the minutes after Yahoo's last bar, because Yahoo arrives about 30 minutes late.
   - After 17:15 each day it checks that day's Yahoo bars and writes a report to `outputs/set_web_check/`.
   - Its data comes from set.or.th under SET's personal, non-commercial terms, so the seed never ships these rows.
4. **Settrade Open API**, an optional tail source. It is used only when the `SETTRADE_*` credentials are set.

A missing minute becomes a flat bar at the previous close with volume 0 (the team's forward fill).
A slot is blocked only when a whole session has no data.

## Main path (used by the Docker pack)

| Area | Files | Role |
|---|---|---|
| Web server | `operations/server.py` | HTTP API and the dashboard in `public/dashboard/v2/` (Predict and Results pages) |
| Prediction run | `operations/local_data.py`, `operations/local_fallback.py` | Readiness check, input building and model calls for each slot |
| Saving and choosing | `operations/workbench.py`, `workbench_delivery.py`, `workbench_evaluation.py`, `workbench_sync.py` | Save attempts, pick each slot's main prediction, export CSV/XLSX, score actuals |
| Background refresh | `operations/auto_backfill.py` | Every 300 s: Yahoo 1m, overseas indices, SET web tail, XD ledger, daily Yahoo check |
| Status text | `operations/activity.py`, `operations/reason_text.py` | System log lines and the reason text on each card |
| Outcomes | `operations/round_outcome_preview.py`, `dashboard/*evaluation.py` | Actual open/close and scoring |
| Storage | `market_data/supabase_storage.py`, `market_data/source_merge.py` | Read and write PostgREST tables; merge MT5, Yahoo and tail sources |
| Sources | `market_data/yfinance_source.py`, `set_web_chart.py`, `settrade_openapi.py`, `set_daily_history.py` (via `scripts/set_daily_read_bridge.py`), `set_xd_ledger.py` | Minute bars, the official daily close and XD dates |
| Model inputs | `prediction/*` | Input snapshots, the forward fill (`missing_bars.py`), the source policy, the trading calendar and the adapters to the model bundles |
| Models | `model_bundles/**` | The team's models. **Do not edit them;** adapt the inputs in `prediction/batch_e_adapters.py` instead |
| Shared helpers | `market_data/{bar_ingestion,candles,contracts,data_quality,feed_policy,fetch_once,market_feed,source_adapters}.py`, `operations/{dispatch,global_lease,runtime}.py` | Bar types, candle building, quality flags and locks |
| Config | `configs/live_market_data.json`, `prediction_sources.json`, `prediction_rounds.json`, `set_trading_calendar.json` | Backfill times, sources, round clocks, holidays (2026–2027) |
| Database | `supabase/migrations/*.sql`, `deploy/local_pack/` | Schema, seed, compose file and image |

Data import scripts used to build the seed: `scripts/import_yfinance_1m.py`, `scripts/import_yahoo_external_daily.py`, `scripts/import_mt5*.py`.

Current decisions and evidence:

- [Live prediction contract](../../docs/LIVE_PREDICTION_CONTRACT.md)
- [Yahoo vs MT5 overlap report](../../docs/YAHOO_MT5_OVERLAP_REPORT_2026_12_11.md)
- [XD ledger verification](../../docs/XD_LEDGER_VERIFICATION.md)
- [Batch E adapter coverage](../../docs/BATCH_E_ADAPTER_COVERAGE.md)

## Review site on Vercel (kept, not part of the pack)

- `api/*.py`, `vercel.json` and `public/index.html` with `public/dashboard/*.js` make up the read-only review site. The local server also serves it at `/review`.
- It reads the hosted Supabase project, and nothing has fed that project since 2026-11-09.
- `operations/worker.py` is used only by `api/`.
- Deploy notes are in [`docs/REVIEW_DASHBOARD_DEPLOY_HANDOFF.md`](../../docs/REVIEW_DASHBOARD_DEPLOY_HANDOFF.md).

## Legacy (not used by the pack or by Vercel)

These files are kept so that the old workflows and tests still run.
Plan to remove them after delivery.

| Files | What they were |
|---|---|
| `operations/collect_market.py`, `collect_settrade.py`, `collector_host.py`, `market_data/settrade_browser.py`, `provider_router.py`, `deploy/legacy/Dockerfile.collector`, `deploy/systemd/`, workflow `settrade-collector.yml` | Hosted minute collector on a VM or Pi, writing to hosted Supabase |
| `market_data/set_daily_outcomes.py`, `operations/import_set_daily_*.py`, `import_round_outcomes.py`, workflows `set-daily-*.yml` | Daily SET close collection for the hosted setup |
| `manual/mt5_replay.py`, `scripts/replay_mt5.py`, `probe_pi_mt5.py`, `setup_mt5_mac_python.py`, `mt5_snapshot_bridge.py`, `requirements_mt5_*.txt`, workflow `pi-mt5-demo-probe.yml` | MT5 terminal tools (the demo account expired on 2026-11-16) |
| `market_data/oanor_client.py` | The Oanor SET API trial. `source_adapters` still imports it, but no source is configured to use it |
| `predict_once.py`, `server.py`, `operations/predict_once.py` | Old entry points kept as shims |
| `operations/backfill_task3_baselines.py` | One-off backfill of the Task 3 baseline anchors |
| `test_*.py` in this folder | Tests for the modules above. Current tests live in `tests/` |

The older design notes are in [`docs/archive/`](../../docs/archive/). They include the hosted deployment guide, the MT5 fallback and the M1/M2 handoff.
