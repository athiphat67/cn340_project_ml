# Task 2 Final Report — Up/Down Classification

## 1 Introduction

This report documents the development, comparison, and selection of models for **Task 2: Up/Down Classification** — a binary classification problem predicting the same-day direction of the SET close for two Thai equities: **KBANK** and **ADVANC**.

**Problem definition:**

- **Label:** `Up = 1` if `label_close(d) > label_close(d-1)`, else `Down = 0`; ties map to Down
- **Scope:** one model trained per symbol (separate KBANK and ADVANC models)
- **Cutoff constraint:** all features must be known by 16:00 (30 minutes before the 16:30 SET close), per the course rule

All metrics reported below are validation-stage (model selection); the test split remains reserved for final reporting.

---

## 2 Data & Features

### 2.1 Data source

The v3 pipeline is built on the local 10-minute MT5 extension masters (`data_10m/`), which are resampled to **30-minute canonical bars** — 11 bars per trading day:

- **Morning:** 09:30, 10:00, 10:30, 11:00, 11:30, 12:00
- **Afternoon:** 14:00, 14:30, 15:00, 15:30, 16:00

Lunch break (12:00–14:00) is excluded. The 16:00 bar (16:00–16:30) contains the SET daily close and is never used as a feature — it is the label source.

**Coverage per symbol:**

| Symbol | Trading days | Date range |
|---|---:|---|
| KBANK | 1,904 | 2017-04-07 → 2026-08-28 |
| ADVANC | 1,909 | 2017-04-12 → 2026-08-28 |

### 2.2 Splits

Chronological splits, no shuffling (config `train_frac: 0.70`, `val_frac: 0.15`):

| Split | Rows | Window |
|---|---|---|
| Train | 1,562–1,567 per symbol (≈70%) | 2017-04 → 2023-11 |
| Validation | 342 per symbol (≈17%) | 2023-11 → 2025-03 |
| Test | reserved, not used during model selection | 2025-03 → 2026-09 |

The split files in `data-30m-splits/` are the frozen immutable input. The test split is never touched during the bake-off or walk-forward evaluation.

### 2.3 Feature set (15 features)

Features are constructed on a daily cutoff-OHLCV frame synthesized from the pre-16:00 bars. They fall into two zones:

**Zone A** (information strictly before day `t`, all `.shift(1)`):

| Group | Features |
|---|---|
| Momentum | `r1`, `r2`, `r5`, `r20`, `mom_diff_1_5` |
| Trend | `dist_sma20` |
| Oscillator | `rsi14` (Wilder, period 14) |
| Volatility | `rv5` |
| Volume | `vol_z20`, `vol_trend5` |
| Gap | `gap`, `gap_atr`, `gap_rv_ratio` |

**Zone B** (may use day-t open + bars through 15:30 + cumulative VWAP through 16:00):

| Feature | Description |
|---|---|
| `r_open_to_cutoff` | Return from open to 15:30 bar close (day's intraday directional move) |
| `vwap_drift` | How far the 15:30 close has drifted from the cumulative VWAP (volume-weighted price imbalance) |

These two intraday features are new to v3 and represent the primary source of the performance gain over v2. Day-t close/high/low/volume are never a feature.

### 2.4 Leakage safety

- All Zone A features use `.shift(1)` — only data strictly before day `t`
- Zone B features are limited to bars through 15:30; the 16:00 label bar is never used as a feature
- **Authoritative no-leakage guarantee:** `verify_no_future_bars()` is a deterministic structural check that verifies against raw 30-min bars that no post-16:00 data entered any feature
- Statistical feature-label correlation is reported as context but does not block the bake-off: intraday trend features legitimately correlate with the same-day label, as confirmed by the structural check
- The QuantileTransformer scaler is fitted on training data only

---

## 3 Model & Training Setup

### 3.1 Candidates

Two neural network architectures are trained separately per symbol:

- **MLP** (flat tabular model): `Linear(15→64) → ReLU → Dropout(0.2) → Linear(64→32) → ReLU → Linear(32→1)` — single logit output
- **GRU** (sequential model): `GRU(15, hidden=64, layers=1, batch_first)` → last hidden state → `Linear(64→1)` — window length 20 steps

### 3.2 Training recipe

| Parameter | Value |
|---|---|
| MLP hidden units | 64 → 32 |
| MLP dropout | 0.2 |
| GRU seq_len / hidden / layers | 20 / 64 / 1 |
| Scaler | QuantileTransformer (train-only fit) |
| Loss | Weighted binary focal loss (gamma=2.0) |
| Optimizer | AdamW (lr=1e-3, weight_decay=1e-4) |
| Batch size | 64 |
| Max epochs / early-stopping patience | 200 / 20 (on validation loss) |
| Scheduler | Cosine annealing with warm restarts (T_0=10, T_mult=2) |
| Ensemble seeds | 42, 43, 44 (3-seed soft voting) |
| HPO | Optuna, 50 trials |
| Threshold selection | Sweep balanced accuracy from 0.30 to 0.70 (step 0.02) on validation |

### 3.3 Metrics

- **Balanced accuracy** (primary) — chosen because Up share is ~43–44%, an imbalanced split
- Accuracy
- F1-up (F1 for the Up class)
- Confusion matrix

---

## 4 Model Comparison

### 4.1 Pipeline progression (v1 → v2 → v3)

The table below tracks the best validation balanced accuracy per symbol across the three pipeline versions. Each version introduced meaningful changes that drove incremental improvement.

| Version | Key changes | KBANK best val bal-acc | ADVANC best val bal-acc |
|---|---|---:|---:|
| v1 | 18 daily features, StandardScaler, fixed thr=0.5, unweighted loss | 0.6934 (MLP) | 0.7005 (MLP) |
| v2 | 13 features, winsorize + rolling z-score, threshold sweep, pos-weighted loss | 0.7197 (MLP) | 0.6720 (MLP) |
| **v3** | **30m intraday bars, 15 features (13 + 2 intraday), QuantileTransformer, focal loss, cosine annealing, 3-seed ensemble** | **0.8702 (MLP)** | **0.7864 (MLP)** |

The GRU candidate collapsed to near-random performance across all versions (val bal-acc 0.50–0.55). It was never the selected model.

### 4.2 v3 bake-off: MLP vs GRU (single split, seed 42)

| Model | Symbol | Train bal-acc | Val bal-acc | Val acc | Val F1-up | Val threshold |
|---|---|---:|---:|---:|---:|---:|
| **MLP** | **KBANK** | 0.8515 | **0.8702** | 0.8713 | 0.8581 | 0.56 |
| **MLP** | **ADVANC** | 0.7952 | **0.7864** | 0.7865 | 0.7622 | 0.60 |
| GRU | KBANK | 0.5147 | 0.5268 | 0.5248 | 0.5112 | 0.50 |
| GRU | ADVANC | 0.5177 | 0.5122 | 0.5062 | 0.4984 | 0.50 |

The MLP outperforms the GRU by a wide margin on both symbols. The GRU's validation balanced accuracy is only slightly above the 0.50 majority-class floor.

### 4.3 Walk-forward sliding window (MLP, 3-fold)

To verify stability across time periods, the MLP is evaluated with a 3-fold walk-forward sliding window. Each fold trains on a 1,323–1,328 row window and validates on a 193–194 row holdout:

| Fold | Symbol | Train period | Val period | Val bal-acc | Val acc | Val F1-up |
|---|---|---|---|---:|---:|---:|
| 1 | KBANK | 2017-04 → 2022-11 | 2022-11 → 2023-08 | 0.8472 | 0.8402 | 0.8458 |
| 2 | KBANK | 2018-01 → 2023-08 | 2023-08 → 2024-06 | 0.8228 | 0.8351 | 0.7922 |
| 3 | KBANK | 2018-11 → 2024-06 | 2024-06 → 2025-03 | 0.8837 | 0.8808 | 0.8808 |
| 1 | ADVANC | 2017-04 → 2022-11 | 2022-11 → 2023-08 | 0.8399 | 0.8454 | 0.8148 |
| 2 | ADVANC | 2018-01 → 2023-08 | 2023-08 → 2024-06 | 0.7767 | 0.7732 | 0.7381 |
| 3 | ADVANC | 2018-11 → 2024-06 | 2024-06 → 2025-03 | 0.8126 | 0.8187 | 0.7879 |

**Walk-forward means:**

| | Val bal-acc | Val acc | Val F1-up |
|---|---:|---:|---:|
| KBANK mean | 0.8513 | 0.8520 | 0.8396 |
| ADVANC mean | 0.8098 | 0.8124 | 0.7803 |
| **Overall mean** | **0.8305** | **0.8322** | **0.8099** |

Fold spread: KBANK val bal-acc ranges 0.823–0.884, ADVANC 0.777–0.840. The performance is stable across folds.

---

## 5 Final Model Selection

**Selected model:** MLP (3-seed ensemble) for both KBANK and ADVANC.

**Headline:** MLP lifts validation balanced accuracy from the ~0.50 majority-class floor to 0.87 (KBANK) / 0.79 (ADVANC) on a single split, and achieves an 0.83 walk-forward mean sustained across 6 folds.

### 5.1 Why v3 outperforms v1 and v2

Three structural differences explain the performance improvement:

**1. Same-day intraday features carry strong predictive signal.**

v3 resamples to 30-minute bars, enabling two new Zone-B features: `r_open_to_cutoff` (return from open to the 15:30 bar close) and `vwap_drift` (how far the 15:30 close has drifted from the cumulative VWAP). These capture the day's directional momentum and volume-weighted price imbalance — information unavailable in v2's daily-bar-only features. The maximum feature-label correlation in v3 is |rho| = 0.56 (KBANK) to 0.57 (ADVANC) for `r_open_to_cutoff`, the highest of all features. This represents legitimate same-day signal: the label (16:00–16:30 close) occurs after the feature cutoff (15:30 bar), and `verify_no_future_bars()` structurally confirms no post-16:00 data entered any feature.

**2. Improved training recipe reduces class-imbalance and overfitting problems.**

v3 adds weighted binary focal loss (gamma=2.0) to address the Up class minority (~43% of all days). Cosine annealing with warm restarts helps escape local minima. A train-only QuantileTransformer replaces the StandardScaler (v1) to handle non-Gaussian feature distributions. A 3-seed ensemble reduces variance. These improvements allow the MLP to exploit the richer feature set without overfitting.

**3. The GRU fails on both versions, confirming MLP as the correct architecture choice.**

The v2 GRU achieved val bal-acc 0.55 (near random). The v3 GRU achieves val bal-acc 0.51–0.53 (still near random). The GRU processes a 20-step window of 15 features, but despite this richer sequential input it does not improve over the majority-class floor. The MLP, processing the same features as a flat tabular input, achieves substantially higher balanced accuracy — the target does not appear to benefit from the GRU's sequential inductive bias.

---

## 6 Limitations & Future Work

**Limitations:**

- All metrics are validation-stage (model selection); the test split remains reserved for final reporting
- The 10-minute extension dataset is a local contract extension, not yet an officially approved SET feed
- 3-seed ensemble variance is measured but modest; broader hyperparameter sensitivity is not fully explored
- Results cover only 2 symbols (KBANK, ADVANC); generalizability to other SET stocks is untested
- Classical baselines (majority, logistic regression, tree-based) are declared in the build guide but not implemented; the MLP has no logistic-regression comparison point

**Future work:**

- Live prediction period: Sep 26 – Oct 25 (course-mandated); will serve as the real-world evaluation
- Test-set evaluation (single held-out evaluation after the live period)
- Classical baseline implementation for sanity-checking
- Per-calendar-month breakdown for temporal stability analysis

---

## 7 Reproduction

The `data-30m-splits/` directory is the frozen immutable input. All commands below run from `src/task2/`.

### 7.1 Split regeneration

From the MetaTrader 10-min masters to 30-min canonical bars:

```powershell
# Module form (from src/task2/)
python -m v3_arch.build_splits_30m --config v3_arch/config_task2_v3.yaml

# Script form (from src/task2/)
python v3_arch/build_splits_30m.py --config v3_arch/config_task2_v3.yaml
```

### 7.2 Diagnostics and leakage gates

Must print "ALL GATES PASS - bake-off may proceed" before modeling begins:

```powershell
# Module form (from src/task2/)
python -m v3_arch.generate_reports --config v3_arch/config_task2_v3.yaml

# Script form (from src/task2/)
python v3_arch/generate_reports.py --config v3_arch/config_task2_v3.yaml
```

### 7.3 Train one candidate

```powershell
# Module form (from src/task2/)
python -m v3_arch.run_experiment --config v3_arch/config_task2_v3.yaml --symbol KBANK --model mlp --seed 42

# Script form (from src/task2/)
python v3_arch/run_experiment.py --config v3_arch/config_task2_v3.yaml --symbol KBANK --model mlp --seed 42
```

With Optuna HPO:

```powershell
python -m v3_arch.run_experiment --config v3_arch/config_task2_v3.yaml --symbol KBANK --model mlp --seed 42 --optimize --ensemble-size 3
```

### 7.4 Walk-forward sliding window

```powershell
# Module form (from src/task2/)
python -m v3_arch.sliding_window --config v3_arch/config_task2_v3.yaml

# Script form (from src/task2/)
python v3_arch/sliding_window.py --config v3_arch/config_task2_v3.yaml
```

### 7.5 Key generated artifacts

| File | Description |
|---|---|
| `v3_arch/reports/comparison_v3.md` | v3 MLP vs GRU bake-off table |
| `v3_arch/reports/sliding_window_results_v3.csv` | Walk-forward fold-level metrics |
| `v3_arch/reports/leaderboard_v3.csv` | Full leaderboard (all runs) |
| `v3_arch/reports/flags_*.md` | Data and feature gate reports per symbol |
| `v3_arch/artifacts/*.joblib` | Trained model bundles |
| `v3_arch/experiments/*.json` | Full reproducibility records per run |
