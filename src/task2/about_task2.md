# About Task 2 — Architecture & Pipeline Guide

This document explains how every file and folder in `src/task2/` works and how they connect into one pipeline, so a new reader can understand the architecture without reading all the code first.

Related documents:

- [`README.md`](README.md) — task definition and evaluation policy (short).
- [`task2_build_guide.md`](task2_build_guide.md) — frozen decisions log and phase-by-phase build process (P1–P6).
- [`../../AGENTS.md`](../../AGENTS.md) — repository-wide rules (ML correctness gates, approval workflow).

---

## 1. Purpose & Scope

**สรุป:** Task 2 ทำนายทิศทางราคาหุ้นรายวัน (ขึ้น/ลง) สำหรับ KBANK และ ADVANC เป็น binary classification บนข้อมูลรายวัน โดยต้องป้องกัน data leakage อย่างเคร่งครัด และต้องทำนายได้ก่อนตลาดปิด 30 นาที

Task 2 is a **binary classification** problem: predict whether a stock's close will go **Up** or **Down** versus the previous close.

- **Symbols:** KBANK, ADVANC (allowed set enforced in code).
- **Data:** daily OHLCV bars, timezone `Asia/Bangkok`, from a pre-built chronological split dataset.
- **Models:** PyTorch ANN candidates — an MLP on engineered daily features (P4a) and a GRU over trailing windows (P4b). Classical baselines (majority, logreg, ...) are declared but **not implemented yet**.
- **Hard constraint:** no feature may use information that was not available **before the prediction cutoff** (30 minutes before market close). The codebase enforces this with a two-zone feature discipline (Section 6).

---

## 2. Architecture at a Glance

**สรุป:** ข้อมูล parquet ไหลผ่านการตรวจสอบ schema → สร้าง target และ features แบบตัดข้อมูลอนาคต → ฝึกโมเดล MLP/GRU → บันทึก artifact, experiment JSON และ leaderboard → โมเดลที่เลือกใช้ทำนายจริงลง `data/predictions/`

```text
                    ┌────────────────────  research loop  ────────────────────┐

  master-prices-v1-splits/          (chronological parquet splits + manifest)
    train.parquet   valid.parquet   test.parquet
            │
            ▼  load_data.py     schema contract validation + chronological combine
            ▼  split.py         manifest windows → train/valid/test row labels
            ▼  target.py        Up = close(t) > close(t-1)   (ties → Down)
            ▼  features.py      18 features, Zone A (≤ t-1) + Zone B (day-t open only)
            ▼  pipeline.py      assemble_symbol_dataset() → {train, valid, test} X/y
            │
     ┌──────┴───────────────────────────────┐
     ▼                                      ▼
 generate_reports.py                   run_experiment.py
     ▼                                      ▼
 visualize.py  → reports/*.png        models/torch_mlp.py | models/torch_gru.py
               → flags_*.md               (shared trainer: models/torch_training.py)
                                          → artifacts/*.joblib   (model bundle)
                                          → experiments/*.json   (run record)
                                          → reports/leaderboard_v{version}.csv
                                          → evaluate.py          (metrics)

                    └─────────────────────  production  ─────────────────────┘

  artifacts/ + latest data row ──▶ predict.py ──▶ data/predictions/task2_{symbol}_predictions.csv
```

Two entry points drive everything:

| Entry point | Command | What it does |
|---|---|---|
| `generate_reports.py` | `python -m task2.generate_reports --config task2/config_task2.yaml` | Offline diagnostics + leakage gates (must pass before modeling) |
| `run_experiment.py` | `python -m task2.run_experiment --config ... --model mlp --symbol KBANK --seed 42` | Train one candidate, record everything |
| `compare_reports.py` | `python -m task2.compare_reports --config task2/config_task2.yaml` | v1-vs-v2 comparison on train/val metrics |
| `predict.py` (library) | called from Python | Score the latest day with a trained bundle, append to predictions CSV |

---

## 3. Folder Map

**สรุป:** โฟลเดอร์ข้อมูล split ถือเป็น immutable input, `reports/` `experiments/` `artifacts/` เป็นผลลัพธ์ที่ generate (gitignored) ส่วน `tests/` รันด้วย pytest

| Folder | Role | Git status |
|---|---|---|
| `master-prices-v1-splits/` | **Immutable input.** The chronologically split dataset (train/valid parquet; test removed 2026-08-27 to fix bake-off leakage) plus the split manifest, checksums, quality report and `SPLIT_REPORT.md`. Never edit; regenerate upstream if the split changes. | tracked (untracked file, intended for commit) |
| `models/` | Python package with the two ANN implementations and the shared trainer. **Source code, not weights** — trained weights go to `artifacts/`. | tracked |
| `tests/` | pytest suite with deterministic synthetic fixtures (no real market data needed). | tracked |
| `reports/` | **Generated.** Diagnostics/feature PNGs, data & feature flag reports, `leaderboard_v{version}.csv`, `comparison_train_val.md`. | gitignored |
| `experiments/` | **Generated.** One JSON record per training run (full reproducibility metadata). | gitignored |
| `artifacts/` | **Generated.** Trained model bundles (`*.joblib`). | gitignored |
| `.venv/` | Local Python 3.11 virtual environment for this task. Not part of the pipeline. | gitignored |

---

## 4. File-by-File Reference

**สรุป:** แต่ละไฟล์มีหน้าที่เดียว: config โหลดค่า, load_data ตรวจ schema, split อ่าน manifest, target/features สร้าง label และ feature แบบไม่มี leakage, pipeline ประกอบ dataset, models ฝึกโมเดล, run_experiment บันทึกผล, evaluate คิด metric, generate_reports/visualize ทำรายงาน, predict ทำนายจริง

### 4.1 Configuration

#### `config_task2.yaml`
Single source of truth for every changeable experiment value (repo rule: no hard-coded experiment values in source).

- `data:` interval (`1d`), timezone, symbols, split directory/files, manifest path.
- `features.groups_enabled:` which feature groups enter the matrix. Owner decision 2026-08-25 dropped `stoch_k14`, `vol_ratio_5_20`, `atr14_pct` (ATR(14) survives only as a hidden normalizer inside `gap_atr`).
- `seed: 42`, `evaluation.threshold: 0.5`.
- `training:` AdamW lr/weight-decay, batch size, max epochs, early-stop patience.
- `models:` per-model hyperparameters (`mlp.dropout`, `gru.seq_len/hidden_size/num_layers`).

#### `config.py`
Loads the YAML and resolves the environment.

- `load_config(path)` — parses YAML, merges a sibling `.env` if present, and resolves every `*_dir`/`*_path` value **relative to the YAML file's directory** (so the config is location-independent).
- `get_section(cfg, key)` / `require(cfg, key)` — raise `ConfigError` on missing keys (fail fast).
- `config_hash(cfg)` — stable SHA-256 of the config content; stamped into every experiment JSON and model bundle so any artifact can be traced back to its exact configuration.

#### `requirements_task2.txt` / `.env.example`
Task-only dependencies on top of the shared `requirements.txt`: `pytest`, `pyarrow` (parquet engine), `torch` (team-approved ANN framework; CUDA optional, CPU works identically). `.env.example` is currently an empty placeholder — no secrets are required.

### 4.2 Data layer

#### `load_data.py`
The **data contract** gate (build guide §1). Every parquet/CSV must pass `validate_schema()` before use:

- required columns `timestamp, symbol, open, high, low, close, volume`;
- timezone-aware `Asia/Bangkok` (+07:00) timestamps, strictly ascending per symbol, no duplicate days for `1d`;
- positive OHLC with sanity (`high ≥ max(open, close)`, `low ≤ min(open, close)`), non-negative volume, finite values;
- symbols restricted to `{KBANK, ADVANC}`;
- for `30min` interval: bar stamps restricted to real SET sessions (no lunch-break bars).

Key functions: `load_parquet()` / `load_csv()` (validate → raise `DataContractError` on violations), `load_split_frames()` (load the three splits), `combine_splits()` (concatenate chronologically per symbol with a `split` label column, assert monotonic time).

#### `split.py`
Chronological splitting utilities.

- `load_windows(manifest_path)` — reads the split date windows from `split_manifest.json` (`start_date` / `end_date_exclusive` per split).
- `assign_split_labels(dates, windows)` — maps each timestamp to `train` / `valid` / `test`; anything outside all windows becomes `reserved` (excluded from training).
- `time_split(index, train_frac, val_frac)` — **fallback for fixture-based tests only**; refuses to shuffle and asserts no overlap/full coverage. The real pipeline always uses manifest windows.

#### `master-prices-v1-splits/`
The frozen dataset. Boundaries (from `SPLIT_REPORT.md`, status PASS):

| Split | Window | KBANK rows | ADVANC rows |
|---|---|---:|---:|
| train | 2016-08-25 → 2023-08-26 (exclusive) | 1,702 | 1,702 |
| valid | 2023-08-26 → 2025-02-26 (exclusive) | 289 | 312 |
| test | 2025-02-26 → 2026-09-26 (exclusive) | 358 | 358 |

`split_manifest.json` is what the code actually reads; `SPLIT_REPORT.md`, `split_checksums.json` and `split_quality.json` document and verify the split. Test is reserved for final reporting only.

### 4.3 Target & features (the leakage-critical layer)

#### `target.py`
`build_target(df)` — the label definition (build guide decision 0.2):

```text
Up   = 1   if close(t) > close(t-1)
Down = 0   otherwise (ties map to Down)
```

Sorts by symbol + timestamp regardless of input order; the first row per symbol has no previous close → NaN (dropped later by `complete_cases`). This is a **cross-team contract** — changing it requires team approval.

#### `features.py`
Builds the 18-column feature matrix with a two-zone discipline:

- **Zone A** — uses only information strictly **before** day `t` (everything is `.shift(1)`): momentum `r1..r20` (returns lagged k days), trend `dist_sma20`, `dist_sma50`, `sma_spread_10_30`, oscillator `rsi14` (Wilder), volatility `rv5`, `rv20`, volume `vol_z20`, `vol_trend5`, calendar `dow_sin`, `dow_cos`.
- **Zone B** — may additionally use day `t`'s **open** (known before the 16:00 cutoff): `gap = open(t)/close(t-1) - 1` and `gap_atr = gap / ATR%(t-1)` (Wilder ATR(14) computed internally, never exposed as a column — owner decision).

Day `t`'s close/high/low/volume are **never read** by any feature. Computation is grouped per symbol (no cross-symbol contamination). Warmup rows contain NaN; `complete_cases()` drops them — this is why experiments see 1,652 train rows while the split report counts 1,702.

### 4.4 Orchestration

#### `pipeline.py`
The assembly point shared by training and production prediction.

- `assemble_symbol_dataset(cfg, symbol)` — loads + combines the splits, filters one symbol, builds features and **target on the combined frame** (so boundary rows legitimately see prior-split history), filters complete cases, then assigns each row to `train`/`valid`/`test` via the manifest windows. Returns `X`/`y` per split plus full ordered arrays (`X_all`, `y_all`, `labels_all`, `timestamps_all`) and `train_up_share`.
- `gru_window_dataset(ds, seq_len)` — slices sequence windows for the GRU; window `i` covers rows `[i-seq_len, i-1]` and predicts row `i`. The window's **split label is the label of its target row** (windows may reach back across a split boundary into legitimate history). Alignment is asserted, not assumed.

### 4.5 Models (`models/`)

#### `models/torch_training.py`
Shared trainer implementing the frozen trainer rules (build guide P4):

- `BCEWithLogitsLoss` + `AdamW` (lr, weight-decay from config), batch 64, max 200 epochs;
- early stopping (patience 20) on **validation loss**, best-epoch weights restored;
- `Standardizer` — mean/std scaler **fitted on the training fold only** (zero-std → 1), state stored in the bundle;
- `set_all_seeds(seed)` — seeds python/numpy/torch (+CUDA) for reproducibility;
- `resolve_device()` — CUDA with CPU fallback;
- `save_bundle()` / `load_bundle()` — joblib serialization with a `bundle_version`.

#### `models/torch_mlp.py` (P4a — flat ANN)
`TorchMLP`: `Linear(18→64) → ReLU → Dropout(0.2) → Linear(64→32) → ReLU → Linear(32→1)` (single logit). `train_mlp()` fits the scaler on train only, trains via the shared trainer, and returns a **bundle**: `state_dict`, scaler state, feature names, seed, device, `config_hash`, loss history, architecture params. `load_model_from_bundle()` reconstructs model + scaler for inference.

#### `models/torch_gru.py` (P4b — sequence ANN)
`GRUClassifier`: `GRU(n_features, hidden=64, layers=1, batch_first)` → last hidden state → `Linear(64→1)`. `make_windows()` builds `(n, seq_len=20, n_features)` windows that **end at `t-1`** with explicit assertions that no window touches its own target row (fails loudly on any future refactor that introduces leakage). `train_gru()` scales windows (fit on train windows only) and trains with the same rules; its bundle adds `seq_len`/`hidden_size`/`num_layers`.

### 4.6 Experimentation

#### `run_experiment.py`
The bake-off runner (one command = one candidate = one complete record).

- Validates the model is implemented (`mlp`, `gru`) and the symbol is configured; unimplemented guide models (`majority`, `logreg`, `svm`, `rf`, `hgb`, `lgbm`, `xgb`, `knn`) raise a clean `NotImplementedError`.
- `_run_torch_candidate()` — assembles the dataset, trains, evaluates **train and validation**, and selects the threshold on validation. The test split is never touched by the bake-off runner.
- Writes three artifacts:
  1. `artifacts/{stamp}_{symbol}_{model}_{version}.joblib` — the model bundle (`version` = config `pipeline_version`, `v1`/`v2`);
  2. `experiments/{stamp}_{symbol}_{model}_{version}.json` — full record: split windows, feature list, hyperparameters, train/val metrics, `config_hash`, git commit, bundle path;
  3. appends one row to `reports/leaderboard_{version}.csv` (run timestamp, symbol, model, pipeline version, train/val balanced accuracy & accuracy, train/val F1-up, val threshold, pos weight, seed, config hash, commit).

#### `evaluate.py`
Metric definitions (build guide §5).

- `evaluate(y_true, proba, threshold)` — accuracy, `f1_up` (F1 for the Up class, `zero_division=0`), **balanced accuracy** (primary metric, chosen because Up share ≈ 43–44%), confusion matrix as `[[TN, FP], [FN, TP]]` (rows = truth), `n_samples`.
- `monthly_breakdown(index, y_true, y_pred)` — per-calendar-month accuracy/F1 table for stability analysis.

### 4.7 Reporting (offline diagnostics)

#### `generate_reports.py`
CLI that runs the P1.5/P2.5 panels **on the real splits** and enforces the Section-3 STOP gates. For each symbol it produces data diagnostics + feature report, collects stop reasons, and **exits 1 if any STOP-level flag fires** (Up share outside 35–65%, feature-label |ρ| > 0.40, perfect single-feature separation) — modeling must not start in that case.

#### `visualize.py`
All plotting + quantified flag logic (thresholds from build guide §3; every flag is measured, not eyeballed).

- `plot_data_diagnostics()` — six-panel PNG (close history, return histogram with σ/skew/kurtosis, rolling 20-day vol, log volume, per-year Up share, weekday×month heatmap) + `flags_{symbol}_{interval}.md`.
- `plot_feature_report()` — per-feature KDE overlays by split, correlation heatmap with red-flagged cells (pair |ρ| > 0.95, label |ρ| > 0.40), top-8 label-correlation violins, ACF of `r1`/`gap`, single-feature separation scores, train→holdout KS drift (holdout = test when the test split is present, otherwise validation) + `flags_features_{symbol}.md`.
- Deliberately scipy-free (own KS statistic, gaussian-smoothed histograms).

### 4.8 Production path

#### `predict.py`
The cutoff-aware live prediction path (P5), append-only.

- `latest_bundle(artifacts_dir, symbol)` — newest-mtime bundle for the symbol (⚠️ this means an accidental retrain silently swaps the served model — pin bundles during the live period).
- `_score_latest(bundle, ds)` — loads model + stored scaler, scores the **latest complete feature row** (MLP) or last window (GRU); because `assemble_symbol_dataset` builds Zone-A/Zone-B features only, nothing after the cutoff can enter.
- `predict_latest(cfg, symbol)` — appends one record to `data/predictions/task2_{symbol}_predictions.csv` with: `date, symbol, task, model_name, model_version` (config-hash prefix), `proba_up`, `pred_label` (config threshold), `cutoff_ts`, `created_at`. Existing rows are never rewritten.

### 4.9 Tests (`tests/`)

**สรุป:** ชุดทดสอบทั้งหมดใช้ข้อมูลสังเคราะห์ deterministic ไม่ต้องใช้ข้อมูลจริง

- `conftest.py` — deterministic synthetic fixtures: `make_daily_fixture()` (geometric-walk OHLCV with gap opens), `make_intraday_fixture()`, `build_split_env()` (writes real parquet splits + manifest in tmp so production loaders run unmodified), `make_test_config()` (points at the tmp env, fast training settings), plus a STOP-flag trigger frame. Inserts `src/` into `sys.path`; caps torch at 1 thread.
- `test_target.py`, `test_predict.py`, `test_run_experiment.py`, `test_visualize.py` — behavior tests per module (label edge cases, append-only prediction records, end-to-end tiny training runs, gate/flag correctness).

---

## 5. End-to-End Walkthrough

**สรุป:** หนึ่งคำสั่ง run_experiment = โหลดข้อมูล → สร้าง feature/target → ฝึกโมเดล → ประเมิน train/val → บันทึก 3 artifacts ที่ trace กลับมาได้ทั้งหมด

What happens when you run:

```powershell
python -m task2.run_experiment --config config_task2.yaml --model mlp --symbol KBANK --seed 42
```

1. `load_config()` parses the YAML, resolves paths, stamps `config_hash`.
2. `assemble_symbol_dataset()` → `load_split_frames` validates the split parquets against the manifest → `combine_splits` merges them chronologically → `build_features` (resolved by config: v1 = 18 explicit features, v2 = 13 grouped features) and `build_target` (Up/Down) on the combined frame → `complete_cases` drops warmup NaNs → `assign_split_labels` tags rows via manifest windows → configured `{train, valid}` slices (no test).
3. `train_mlp()` seeds everything, fits the `Standardizer` on **train only**, trains with early stopping on validation loss, restores best weights.
4. `evaluate()` scores train and validation (at the config threshold, or a threshold swept on validation); `train_metrics` reports under-fitting context.
5. `save_bundle()` writes the joblib bundle; the experiment JSON (full metadata + metrics) is written; one leaderboard row is appended.
6. Later, `predict_latest()` reloads the newest bundle, rebuilds the feature row for the latest day through the **same** pipeline code, and appends one prediction record.

Reproducibility chain: any `experiments/*.json` → `config_hash` (exact config) + `git_commit` (exact code) + seed → identical bundle; the bundle itself also stores scaler state and feature order, so `predict.py` never has to guess.

---

## 6. Key Invariants (Leakage Protection)

**สรุป:** กติกากัน leakage ถูกบังคับในโค้ด ไม่ใช่แค่นโยบาย

| Invariant | Enforced by |
|---|---|
| Chronological splits, no shuffling | `split.py` (`time_split` refuses shuffle; manifest windows by date); `combine_splits` asserts monotonic time |
| Features never see day-`t` close/high/low/volume | `features.py` Zone A `.shift(1)` discipline; Zone B limited to day-`t` open |
| GRU windows never touch their target row | `make_windows` explicit assertion (`window reached the target row` fails loudly) |
| Scaler fitted on training data only | `Standardizer` fit in `train_mlp`/`train_gru` on train fold; state travels inside the bundle |
| Model/hyperparameter selection on validation only | Trainer early-stops on **validation** loss; bake-off leaderboard records train/val only |
| Bad data cannot enter the pipeline | `load_data.validate_schema` raises `DataContractError` |
| Modeling cannot start on broken labels/features | `generate_reports` STOP gates (exit 1): Up share outside 35–65%, feature-label \|ρ\| > 0.40, perfect separation |
| Predictions are append-only and versioned | `predict.py` never rewrites rows; every record carries `model_version` + `cutoff_ts` |

---

## 7. How to Run

**สรุป:** คำสั่งทั้งหมดรันจาก `src/` ด้วย venv ของ task2

```powershell
# one-time setup (repo root)
py -3.11 -m venv src/task2/.venv
src/task2/.venv\Scripts\Activate.ps1
python -m pip install -r src/task2/requirements_task2.txt

cd src

# 1. diagnostics + leakage gates, per variant (must print "ALL GATES PASS")
python -m task2.generate_reports --config task2/config_task2.yaml
python -m task2.generate_reports --config task2/config_task2_v1.yaml

# 2. train one candidate (writes bundle + experiment JSON + leaderboard_v{version}.csv row)
python -m task2.run_experiment --config task2/config_task2.yaml --model mlp --symbol KBANK --seed 42
python -m task2.run_experiment --config task2/config_task2_v1.yaml --model gru --symbol ADVANC --seed 42

# 3. bake-off comparison (v1 vs v2, train/val metrics)
python -m task2.compare_reports --config task2/config_task2.yaml

# 4. one live prediction (appends to data/predictions/)
python -c "from task2.config import load_config; from task2.predict import predict_latest; print(predict_latest(load_config('task2/config_task2.yaml'), 'KBANK'))"

# 5. tests (synthetic data only, no network)
python -m pytest task2/tests -q
```

---

## 8. Current Results Snapshot (restart 2026-08-27, train/val only, seed 42)

**สรุป:** ตัวเลขทั้งหมดเป็น train/val เท่านั้น (ยกเลิกการรันทดสอบ test — fix leakage พบว่า run ก่อนหน้านี้ประเมิน test ทุกครั้ง). MLP ชนะ GRU เกือบทุกตัว; GRU v1 ทาย Down ล้วน (f1_up=0)

| Pipeline | Symbol | Model | Train bal-acc | Val bal-acc | Val acc | Val F1-up | Val thr |
|---|---|---|---|---:|---:|---:|---:|---:|
| v1 | KBANK | mlp | 0.6802 | 0.6934 | 0.6955 | 0.6692 | 0.50 |
| v1 | ADVANC | mlp | 0.6637 | 0.7005 | 0.7212 | 0.6329 | 0.50 |
| v1 | KBANK | gru | 0.5063 | 0.5000 | 0.5363 | 0.0000 | 0.50 |
| v1 | ADVANC | gru | 0.5037 | 0.5000 | 0.5833 | 0.0000 | 0.50 |
| v2 | KBANK | mlp | 0.6686 | **0.7197** | 0.7232 | 0.6923 | 0.58 |
| v2 | ADVANC | mlp | 0.6257 | 0.6720 | 0.6955 | 0.5923 | 0.58 |
| v2 | KBANK | gru | 0.5695 | 0.5493 | 0.5675 | 0.3902 | 0.52 |
| v2 | ADVANC | gru | 0.5229 | 0.5495 | 0.5064 | 0.5769 | 0.48 |

Context and caveats when reading these numbers:

- **v2 beats v1 on every head-to-head except ADVANC-MLP**, where v1-MLP is better on validation (0.7005 vs 0.6720). Best per symbol: KBANK = v2-MLP (0.7197), ADVANC = v1-MLP (0.7005). Full table in `reports/comparison_train_val.md`.
- **GRU collapse (v1):** both v1 GRU runs degenerated to predicting (almost) all Down (`f1_up = 0.0`). Suspected causes: class imbalance with unweighted loss + fixed 0.5 threshold. v2 (weighted loss + threshold sweep) rescues the GRU: KBANK 0.5493, ADVANC 0.5495 val bal-acc, non-zero F1-up. Do not select v1-GRU for live use.
- **Gate status:** v1 passes P2.5; v2 fires the feature-label STOP gate on KBANK (`gap_atr` ρ = 0.409 > 0.40) — resolve before trusting v2-KBANK results.
- **Leakage fix:** the test split previously entered the model selection loop (test evaluated every run). The pipeline now trains on train, selects thresholds on validation, and never touches test; single-seed results are recorded only for train/val.
- Single seed (42) per variant — variance across seeds is not yet measured.
