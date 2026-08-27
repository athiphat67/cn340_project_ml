# Task 2 Build Guide

Single source of truth for building Task 2 (Up/Down classification) step by step.
Every decision below was agreed in planning; implementation should not re-decide them.
Rules referenced: root `AGENTS.md`, `CONTRIBUTING.md`, `src/task2/README.md`.

---

## 0. Decisions Log (frozen)

| # | Item | Locked decision |
|---|---|---|
| 0.1 | Problem | Binary classification: will `close(t)` be above or below `close(t-1)`? Separate model per symbol (`KBANK`, `ADVANC`). |
| 0.2 | Label | `Up` if `close(t) > close(t-1)`, else `Down`. **Tie (`close(t) == close(t-1)`) maps to Down** per task README. Encoded `1=Up, 0=Down`. |
| 0.3 | Timing zones | **Zone A**: all rows strictly before day `t` — unlimited lagged features. **Zone B**: day `t` itself but only information available at or before the **16:00 cutoff** — today's `open(t)` and intraday bars ending ≤ 16:00. Today's `close/high/low/volume` are **forbidden as features** (they are or encode the target). |
| 0.4 | SET50 sessions | Morning 10:00–12:30, afternoon 14:00–16:30 (Asia/Bangkok). Lunch break 12:30–14:00. Any 30-min bar stamped inside the break is a data anomaly → reject. Cutoff 16:00 = 30 min before close, per course rule. |
| 0.5 | Data source | Team-provided CSVs. Primary regime: daily bars (~10 years). Secondary regime: 30-min bars (~6 months). Files not yet in repo → synthetic fixtures until they arrive. No yfinance dependency. |
| 0.6 | Splits | Chronological only. ~70% train / ~15% validation / ~15% test by date; exact boundaries from config. Validation for selection; test touched exactly once at the end. |
| 0.7 | Stack | Core: scikit-learn / pandas / numpy / PyYAML / matplotlib / joblib (already shared deps). ANN: PyTorch with CUDA (RTX 3060), CPU fallback — **pending team approval**. Tests: pytest as task-only dependency. |
| 0.8 | Visualization | Static matplotlib PNG panels produced by one module `visualize.py`; includes data diagnostics, feature reports, and model-evaluation charts. Interpretation rules in Section 3. |
| 0.9 | Phase-1 feature scope | OHLCV-only (21 features). External context (SET Index, FX, rates) and the intraday layer are deferred — see P6 and Open Items. |
| 0.10 | Algorithm bake-off | Models are tried **one by one**, trained separately per symbol, ranked on **validation balanced accuracy** (see P4.5). Lineup: majority, LogReg-L2, SVM-RBF, RandomForest, HistGradientBoosting, LightGBM*, XGBoost*, kNN, MLP, GRU (*deps pending team approval). Soft-vote ensemble of top-3 is **parked** until the owner reviews the leaderboard — ensembling is not multi-task learning; all models share the same single classification target. Realistic expectation on daily equity direction: 52–58% test accuracy; sustained >60% triggers the leakage audit gate. |

---

## 1. Data Contract & Fixtures

### 1.1 Schema

```text
timestamp,symbol,open,high,low,close,volume
2024-01-02T10:00:00+07:00,KBANK,172.50,173.00,172.00,172.50,1234567
```

Validation rules (enforced in `load_data.validate_schema`):

1. `timestamp`: timezone-aware, UTC+07:00 (Asia/Bangkok), strictly ascending, no duplicates of `(symbol, timestamp)`.
2. `symbol` ∈ {`KBANK`, `ADVANC`}.
3. `open, high, low, close` numeric and > 0; `high ≥ max(open, close)`, `low ≤ min(open, close)`.
4. `volume` numeric ≥ 0.
5. Daily files: at most one row per trading day per symbol.
6. Intraday (30-min) files: bar start stamps restricted to
   `{10:00, 10:30, 11:00, 11:30, 12:00} ∪ {14:00, 14:30, 15:00, 15:30}`.
   Anything inside 12:30–14:00 → reject (session anomaly).
7. The final afternoon bar starting 16:00 (if present in raw files) is **excluded from features** — it contains the daily close.

### 1.2 Files

- Location: `data/raw/`
- Naming: `{symbol}_{interval}_{start}_{end}.csv`, e.g. `KBANK_1d_2016-01-01_2025-12-31.csv`, `ADVANC_30min_2025-02-01_2025-08-01.csv`.
- Raw data is immutable; never edit in place.

### 1.3 Fixture generator

`tests/conftest.py` provides seeded builders so every test runs without real data:

- `make_daily_fixture(symbol, start, end, seed)` — geometric random walk, daily σ ≈ 1.5%, lognormal volume, occasional gap opens; deterministic given seed.
- `make_intraday_fixture(symbol, dates, seed)` — session-aware 30-min bars (only valid stamps), σ ≈ 0.35% per bar, includes one deliberate noon-break row to exercise rejection.

Both emit contract-conformant DataFrames; an optional script mode writes sample CSVs into a temp dir.

---

## 2. Build Phases

Each phase lists files, key signatures, tests, and exit criteria. Phases are sequential; do not start a phase before the previous exit criteria pass.

### P1 — Foundation

Files:

```text
src/task2/config.py       load_config(path) -> dict   # YAML + .env merge, no hard-coded values
src/task2/load_data.py    load_csv(path) -> DataFrame · validate_schema(df, interval) -> list[str]
                          raise DataContractError with all violations listed
src/task2/target.py       build_target(df) -> Series   # 1 if close > prev close else 0 (tie -> 0)
src/task2/split.py        time_split(index, train_frac, val_frac) -> (train, val, test)
                          asserts strict chronological order, no overlap, no shuffling
```

Tests: `test_target.py` (tie handling, shift correctness), `test_split.py` (ordering, coverage), `test_load_data.py` (duplicate timestamps, naive timestamps, `high < low`, noon-break bars rejected).

Exit criteria: pytest green on P1 suite; fixture CSV round-trips through loader with zero violations.

### P1.5 — Data Diagnostics Panel

`visualize.py::plot_data_diagnostics(df, symbol, interval, out_dir) -> flags: dict`

Panels (one PNG grid per symbol+interval into `reports/`, gitignored):

1. Close-price history line
2. Daily-return histogram annotated with σ, skew, kurtosis
3. Rolling 20-day volatility line
4. Volume time series (log scale)
5. Class balance bars — overall and per year
6. Mean return by weekday × month heatmap

Auto-computed flags written to `reports/flags_{symbol}_{interval}.md`:
σ bounds check, zero-volume trading days, single-day moves |r| > 7% (manual-review list, catches unadjusted XD drops), Up-share band, weekday/month cell anomalies.

Exit criteria: panels + flags generated from fixtures for both symbols; no unresolved ❌ rows from Section 3.1.

### P2 — Feature Construction

All rolling math uses pandas `.shift(1)` discipline; Zone-A columns must never read any field of row `t`.

Zone A (19 features, computed on data < t):

| Name | Formula (evaluated then shifted where noted) | Group |
|---|---|---|
| `r1 r2 r3 r5 r10 r20` | `close.shift(k)/close.shift(k+1) - 1` | momentum ×6 |
| `dist_sma20`, `dist_sma50` | `((close/sma_n) - 1).shift(1)` | trend ×2 |
| `sma_spread_10_30` | `((sma10 - sma30)/sma30).shift(1)` | trend |
| `rsi14` | Wilder RSI(14) on close, `.shift(1)` | oscillator |
| `stoch_k14` | `%K(high, low, close, 14).shift(1)` | oscillator |
| `rv5`, `rv20` | rolling std of returns (5/20), `.shift(1)` | volatility ×2 |
| `vol_ratio_5_20` | `rv5/rv20` | volatility |
| `atr14_pct` | `(ATR14/close).shift(1)` | volatility |
| `vol_z20` | `((volume - ma20(volume))/std20(volume)).shift(1)` | volume |
| `vol_trend5` | `(ma5(log volume) - ma20(log volume)).shift(1)` | volume |
| `dow_sin`, `dow_cos` | sin/cos of day-of-week (known in advance, no shift needed) | calendar |

Zone B (2 features, cutoff-safe):

| Name | Formula |
|---|---|
| `gap` | `open(t)/close(t-1) - 1` |
| `gap_atr` | `gap / atr14_pct` (volatility-normalized gap) |

Feature groups toggleable via `config_task2.yaml` (`features.groups_enabled`) for validation-set ablation. Expected total ≈ 21 columns — do not exceed ~35 without re-review (small-sample overfit risk).

Tests: `test_features.py` — perturbation test (modifying any row ≥ t changes no Zone-A value at t); Zone-B columns depend on `open[t]` but not `close[t]`; dropping noon-break rows leaves outputs unchanged.

Exit criteria: leakage suite green; feature matrix joins cleanly to labels with no NaN in train after warmup window.

### P2.5 — Feature Report Panel

`visualize.py::plot_feature_report(X, y, split_labels, out_dir)`

Panels:

1. Distribution overlays train/val/test per feature (KDE small multiples)
2. Correlation heatmap features + label; cells with pairwise ρ > 0.95 and feature-label |ρ| > 0.40 highlighted red
3. Violin plots feature-vs-label for top 8 features by |corr|
4. ACF bars of `r1` and `gap` (lags 1–10)

Auto flags appended to `reports/flags_features_{symbol}.md`: max |ρ(feature,label)|, redundancy pairs, worst train/test drift (KS statistic), perfect-separation check (any single feature alone giving train accuracy > 90% → red flag).

**Gates:** feature-label |ρ| > 0.40 or perfect separation ⇒ STOP, investigate leakage before any modeling (AGENTS.md gate).

### P3 — Baselines & Evaluation

Files:

```text
src/task2/models/sklearn_models.py
    build_majority(y_train)                  # predicts majority class always
    build_logreg(seed)                       # Pipeline(StandardScaler, LogisticRegression L2)
    build_svm_rbf(cfg, seed)                 # Pipeline(StandardScaler, SVC(rbf, probability=True))
    build_random_forest(cfg, seed)
    build_hist_gradient_boosting(cfg, seed)
    build_lightgbm(cfg, seed)                # requires team-approved dep (see Open Items)
    build_xgboost(cfg, seed)                 # requires team-approved dep (see Open Items)
    build_knn(cfg, seed)                     # Pipeline(StandardScaler, KNeighborsClassifier(distance))
src/task2/evaluate.py
    evaluate(y_true, proba) -> dict          # accuracy, f1_up, balanced_accuracy, confusion matrix
    monthly_breakdown(index, y_true, y_pred) -> DataFrame
```

Rules:

- Scalers live inside sklearn Pipelines → fit on train folds only, automatically.
- Selection metric: **balanced accuracy on validation**, after class-balance check (Section 5).
- A candidate is eligible only if it beats BOTH baselines on validation.
- Charts (same `visualize.py`): confusion-matrix heatmaps, monthly accuracy/F1 bars, baseline-vs-candidate grouped bars.
- Test set evaluated exactly once, for the final chosen model per symbol.
- Every candidate trains separately per symbol; no candidate sees another model's outputs.
- LightGBM/XGBoost builders stay behind a config availability flag until deps are approved;
  all other candidates use shared-dep sklearn only.

Tests: `test_evaluate.py` (metric values on hand-built vectors), pipeline smoke test.

Exit criteria: comparison table exists per symbol; chosen candidate documented before any test-set call.

### P4a — ANN Flat: MLP (PyTorch)

File: `src/task2/models/torch_mlp.py`

```text
class TorchMLP(nn.Module):
    Linear(in,64) -> ReLU -> Dropout(0.2) -> Linear(64,32) -> ReLU -> Linear(32,1)   # logits

Trainer:
    loss      BCEWithLogitsLoss
    optimizer AdamW(lr=1e-3, weight_decay=1e-4)
    batching  batch_size=64, max_epochs=200
    early stop patience=20 epochs on validation loss
    scaling   standardize with TRAIN-fold mean/std (stored in model bundle)
    seeding   random, numpy, torch.manual_seed, torch.cuda.manual_seed_all
    device    cuda if available else cpu; device logged in experiment metadata
    artifacts state_dict + scaler params + config hash via joblib bundle
```

Dependency note: add `torch` to `requirements_task2.txt` only after team approval. CUDA install documented as
`pip install torch --index-url https://download.pytorch.org/whl/cu121` (CPU fallback wheels work identically).

Tests: forward shape test on CPU tiny tensor; same-seed reproducibility of first-epoch loss trajectory on CPU within tolerance.

Exit criteria: MLP trained on fixtures beats majority baseline on validation (or documented why not), determinism verified.

### P4b — ANN Sequence: GRU (PyTorch)

Second ANN using temporal windows instead of flat feature rows:

```text
Windowing     sequences of length seq_len=20 ending at day t-1 (Zone-A safe);
              dataset builder asserts max window index <= t-1 (leakage test)
Architecture  GRU(input=n_features, hidden=64, num_layers=1, batch_first=True)
              -> last hidden state -> Linear(64,1) logits
Trainer       identical rules to P4a (BCEWithLogitsLoss, AdamW lr=1e-3 wd=1e-4,
              batch=64, epochs<=200, early stop patience=20 on val loss,
              train-fold standardization stored in bundle, full seeding, CUDA->CPU fallback)
Tests         window-index assertion test; CPU shape test; same-seed reproducibility smoke
Exit          GRU trained on fixtures; validation score recorded like any other candidate
```

### P4.5 — Model Bake-off Protocol & Leaderboard

All candidates run through the identical protocol, one at a time, choosing a
variant config (`pipeline_version: "v1"` = 18-feature baseline, `"v2"` =
13-feature + transforms process):

1. `run_experiment.py --config {config_task2_v1.yaml|config_task2.yaml|...} --model {majority|logreg|svm|rf|hgb|lgbm|xgb|knn|mlp|gru} --symbol {KBANK|ADVANC} --seed N`
2. Every run appends one row to `reports/leaderboard_v{version}.csv`:
   `run_ts, symbol, model, pipeline_version, train_balanced_accuracy, train_accuracy, train_f1_up, val_balanced_accuracy, val_accuracy, val_f1_up, val_threshold, pos_weight, seed, config_hash, commit`.
   All metrics are computed on the **train** and **validation** splits only;
   the test split is never touched by the bake-off runner.
3. Ranking per symbol: sort by `val_balanced_accuracy` desc. Eligibility requires beating BOTH baselines on validation. Ties break toward the simpler model.
4. After both variant leaderboards are complete, run `compare_reports.py --config ...`
   to regenerate `reports/comparison_train_val.md` (train/val metrics per
   variant, per symbol, with the best model flagged).
5. The owner may optionally activate the parked soft-vote ensemble of the top-3
   eligible models (sklearn `VotingClassifier`, same gates).

### P5 — Production Path

Files:

```text
src/task2/predict.py           predict_latest(config)  # cutoff-aware; appends to data/predictions/
src/task2/run_experiment.py    CLI: --config --symbol --model {majority,logreg,svm,rf,hgb,lgbm,xgb,knn,mlp,gru} --seed
                               writes experiments/{ts}_{symbol}_{model}_{version}.json
src/task2/compare_reports.py   reads leaderboard_v1.csv + leaderboard_v2.csv -> reports/comparison_train_val.md
```

Prediction record columns: `date, symbol, task=task2, model_name, model_version, proba_up, pred_label, cutoff_ts, created_at`. Never rewrite an existing prediction row.

Experiment JSON records: task, symbol, pipeline version, feature groups enabled, data periods, split fractions/boundaries, seed, full hyperparameters, train AND validation metrics (no test metrics), git commit hash.

Exit criteria: end-to-end run on fixtures produces predictions CSV + experiment JSON reproducibly (two runs, same seed → identical outputs).

### P6 — Deferred: Intraday Layer (blocked)

Design notes only, implemented after 30-min files arrive and P1–P5 are reviewed:
session-aware features computed across morning→afternoon with lunch break respected:
`cum_ret_to_cutoff` (open→16:00), `pos_in_range_so_far`, `dist_vwap`, `vol_frac_morning`, `n_up_bars`.
Cutoff enforcement identical to Zone B; adds its own leakage test using synthetic bars past 16:00.

---

## 3. Visualization Catalog & Interpretation Guide

How to read each panel. ✅ = healthy, proceed. ❌ = problem, act before continuing.

### 3.1 Data-level panels (P1.5)

| Plot | Good signs ✅ | Bad signs ❌ → action |
|---|---|---|
| Close-price history | Smooth trend, plausible levels, no vertical cliffs | Step drops around dividend dates (unadjusted XD — high risk for ADVANC) → request adjusted prices; flatlines → stale/dead data |
| Return histogram | Bell-shaped, centered near 0, daily σ ∈ [0.8%, 3.0%], kurtosis 3–10 | σ > 5% → unit error; spikes at exactly 0 → stale rows; isolated ±20% move → bad tick, verify against source |
| Rolling volatility | Smooth waves; one visible COVID-era spike is normal | Permanent level jump mid-history → corporate-action contamination |
| Volume (log) | Spiky around earnings/news, never zero on trading days | Zeros or long identical repeats → feed problem |
| Class balance | Up share 45–55% | 55–65% → switch primary metric to balanced accuracy; **>65% → suspect label/shift bug, STOP and audit `target.py`** |
| Weekday×month heatmap | Cells within ±0.3% average | One huge anomalous cell → calendar/timezone misalignment |

### 3.2 Feature-level panels (P2.5)

| Plot | Good signs ✅ | Bad signs ❌ → action |
|---|---|---|
| Train/val/test overlays | Curves roughly overlap per feature (stationarity) | Test distribution shifted far from train → regime break; document as limitation or shorten test window — **never re-tune against test** |
| Correlation heatmap | Pairwise \|ρ\| < 0.9; feature-label correlations 0.03–0.15 (realistically weak) | Redundant cluster ρ > 0.95 → prune one of pair; **any feature-label \|ρ\| > 0.40 → leakage investigation gate** |
| Violins vs label | Small visible Up/Down separation (e.g., `gap`, `rsi14`) | Perfect separation in ANY feature → that feature leaks future info; remove and trace cause |
| ACF of `r1`, `gap` | Lag-1 autocorr within ±0.05; slight negative lag-1 = exploitable mean-reversion | Strong positive lag-1 (>0.2) unusual for close-to-close equity data → verify label construction |

### 3.3 Model-evaluation charts (P3+)

| Plot | Good signs ✅ | Bad signs ❌ → action |
|---|---|---|
| Confusion-matrix heatmap | Errors spread across both classes | Heavy FP corner → raise probability threshold; heavy FN → lower it; recalibrate instead of retraining blindly |
| Monthly accuracy/F1 bars | Hovers near baseline + small consistent edge | One month at 85% then collapse → artifact or leak; re-run leakage gates for that period |
| Baseline-vs-candidate bars | Candidate clearly above both baselines on VALIDATION | Candidate below majority baseline → feature/model not learning anything; simplify |
| Val-vs-test comparison | Gap < 5 percentage points | Gap > 10 points → overfit to validation; reduce complexity/hyperparameter search |

Reading workflow:

```text
P1.5 panel → fix contract issues FIRST (no features exist yet)
→ P2 build features → P2.5 panel
→ all Section 3.2 gates PASS → proceed to P3 models
→ any red-flag row → STOP, document in flags file, fix at the source
```

Flags files quantify everything (class share %, max |ρ|, worst KS drift, anomaly counts) so pass/fail is measured, not eyeballed.

---

## 4. Checklists & Gates (AGENTS.md mapping)

Per-phase exit checklist items map directly to repository ML-correctness gates:

- [ ] Splits chronological, boundaries in config (P1)
- [ ] Scalers/encoders fit on train folds only (P3 pipelines, P4 stored scaler params)
- [ ] Every feature uses only pre-cutoff information (P2 perturbation tests)
- [ ] Rolling/expanding calcs cannot see future rows (P2 shift discipline)
- [ ] Validation used for selection; test reported once (P3/P5)
- [ ] Baseline comparison mandatory (P3)
- [ ] Experiment metadata recorded for every run (P5 JSON)
- [ ] Unexpectedly strong result triggers leakage investigation before celebration (Section 3 gates)

## 5. Metrics Protocol

1. Run class-balance report first. Balanced accuracy becomes primary whenever Up-share leaves 45–55%.
2. Report per symbol: accuracy, F1 (Up class), balanced accuracy, confusion matrix, monthly breakdown table.
3. Candidates must beat both baselines (majority, LogisticRegression) on validation to be eligible.
4. Test evaluation happens once per final selected model per symbol; results recorded in experiment JSON.
5. Threshold tuning (probability cut) happens on validation only, then frozen.
6. Model ranking uses validation balanced accuracy only (see P4.5); accuracy alone never selects a winner.

## 6. Open Items

| Item | Status | Needed for |
|---|---|---|
| Team approval: PyTorch as ANN framework | pending | P4 implementation |
| Team confirmation: target protocol (this document §0.2–0.3) | pending | team-wide consistency across tasks |
| Migration local `config_task2.yaml` → shared `configs/` | pending | when team defines shared schema |
| Real KBANK/ADVANC CSVs delivered to `data/raw/` | pending | replacing fixtures; P6 unblock |
| External sources (SET Index, FX, rates) approval | parked | Phase 2+ market-context features |
| Team approval: LightGBM dependency | pending | boosted-lib bake-off candidates (P3) |
| Team approval: XGBoost dependency | pending | boosted-lib bake-off candidates (P3) |
| Owner decision: activate parked soft-vote ensemble of top-3 | waiting on leaderboard results | optional final lift after P4.5 |
