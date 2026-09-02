# Task 2 v3 Pipeline — Intraday (30m) Up/Down Classification

## Problem Statement

The current Task 2 pipeline (`v2`) predicts next-day up/down from daily bars with
a plain weighted BCE loss, standard z-score scaling, a static learning rate, a
single seeded model, and no automated hyperparameter search. It ignores intraday
information (VWAP, intraday drift, opening-to-cutoff moves) that could sharpen the
cross-day SET close direction signal, and its training recipe does not focus
gradients on high-impact signals. The team wants a v3 pipeline that:

- is built on 30-minute intraday bars derived from the local 10-minute SET extension dataset;
- predicts the cross-day up/down of the 16:30 closing bar using information only up to the 16:00 intraday cutoff;
- concentrates training on high-magnitude, recent signals via sample weighting and focal loss;
- scales with a robust quantile transform instead of z-score;
- anneals learning rate over restarts and averages several seeds at inference;
- automatically searches hyperparameters for best validation balanced accuracy;
- is fully isolated so the working `v2`/`v1` pipelines are untouched; and
- produces the same visual/CSV reports v2 did (diagnostics + feature panels, flags, leaderboard, comparison).

## Solution

Deliver a self-contained `v3` pipeline in an isolated tree under Task 2. It resamples the
10-minute SET master data into 30-minute bars, splits chronologically into train/valid/test
(using only train/valid in the pipeline; test reserved), assembles one row per trading day
whose features derive only from bars up to the 16:00 cutoff, and whose target is the cross-day
direction of the 16:30 closing bar. It replaces the previous scaler/loss/optimizer recipe with
a train-only-fitted quantile transform, a sample-weighted focal loss, and a
cosine-annealing-with-warm-restarts scheduler; adds multi-seed ensembling averaged at
prediction; adds an Optuna study that maximizes validation balanced accuracy and emits the best
configuration plus a final best bundle; and produces v2-style visual and CSV reports.

## Implementation Decisions

- **Isolation**: The entire v3 pipeline lives in an isolated self-contained tree under Task 2
  (`v3_arch/`), importing only third-party libraries — no internal reference to the current
  Task 2 modules. The 10-minute masters remain the only external data input.
- **Data source and resampling**: The local 10-minute SET extension parquets are resampled to
  30-minute bars. For each 30m bin: `open` = first, `high` = max, `low` = min, `close` = last,
  `volume` = sum, anchored so the first bar of the day is 09:30–10:00. Session-only bars are
  kept; lunch/intermission and outside-session bars are dropped.
- **30-minute session grid (schema)**: valid bar timestamps are morning
  `09:30,10:00,10:30,11:00,11:30,12:00` and afternoon `14:00,14:30,15:00,15:30,16:00`; the
  validator rejects lunch-break bars (12:30–14:00) and any bar outside these stamps.
- **Split contract**: chronological day-level train/valid/test splits written as parquet plus a
  split manifest (source dataset version, window dates, per-symbol row counts, checksums,
  report). The pipeline configures `split_files` to train/valid only; the test window is reserved
  and excluded from the pipeline to prevent leakage.
- **Model row**: exactly one row per trading day per symbol. Features aggregate the day's
  30-minute bars; the target is the single cross-day closing direction.
- **Cutoff discipline**: features use only bars up to and including the 15:30-timestamp bar (price
  known by 16:00). The 16:00–16:30 bar's 16:30 close is the target and is never a feature.
- **Daily VWAP**: one cumulative VWAP per trading day over the bars up to the cutoff, injected when
  the combined splits frame is built.
- **Target**: `close(day, 16:30) > close(prev_day, 16:30)` maps to Up (1), else Down (0); the first
  row per symbol is undefined (NaN) and dropped via complete cases. Computed on the combined
  train+valid frame so boundary rows see history.
- **Features**: the 13 grouped v2 features (momentum, trend, oscillator, volatility, volume, gap)
  recomputed with all `close`-based quantities taken from the 16:00 cutoff close, plus two new
  Zone-B columns — `r_open_to_cutoff` (cutoff close / day open − 1) and `vwap_drift` (cutoff close
  − day VWAP).
- **Sample weights**: a non-feature auxiliary column `sample_weight` computed as
  `abs(return(day)) * exp(-lambda * (T - t))`, where `return(day)` is the cross-day close return,
  `T` the latest training-row timestamp, `t` the row's timestamp, and `lambda` a
  `preprocessing.sample_weight_lambda` config value.
- **Scaling**: the standard z-score `Standardizer` is replaced by
  `sklearn.preprocessing.QuantileTransformer(output_distribution='normal')`, fitted strictly on the
  training slice. Winsorizer/rolling-z transforms, if retained, remain train-fitted.
- **Loss**: a `WeightedBinaryFocalLoss` replaces the positive-class-weighted BCE. It computes
  elementwise BCELogits (reduction `none`), multiplies by `(1 - pt)**gamma * weight` per sample,
  then reduces by mean. Gamma defaults to config `training.focal_gamma` (2.0). Positive-class
  weighting is removed.
- **Datasets**: the MLP and GRU-window datasets yield `(X, y, weight)` tuples; GRU windows stay
  Zone-A safe (never touch the target row) and sample weights align with target rows.
- **Scheduler**: `torch.optim.lr_scheduler.CosineAnnealingWarmRestarts` used in both MLP and GRU
  training, with config-driven `T_0` (10), `T_mult` (2), `eta_min` (0), running alongside early
  stopping (patience configurable).
- **Ensembling**: `ensemble_size` (default 3) trains identical models with independent sequential
  seeds (42, 43, 44); one shared scaler and all model state dictionaries live in a single joblib
  bundle; `predict` averages the N sigmoid probabilities before thresholding.
- **Optuna HPO**: an `--optimize` path runs an Optuna study maximizing validation balanced accuracy
  over `lr` (log 1e-5–1e-2), `weight_decay` (log 1e-6–1e-1), `dropout` (0.1–0.5), hidden `units`
  (32/64/128), and the sample-weight `lambda`; `MedianPruner(n_warmup_steps=10)` prunes trials whose
  validation loss is worse than the median at the same epoch. On completion it writes the best
  config to `best_hparams_{symbol}_{model}.json`, stores the study for reproducibility, and trains
  + bundles the final best model (as an ensemble).
- **Config**: a new v3 config file with `pipeline_version: "v3"`, `data.interval: "30min"`, a
  `preprocessing` block (sample-weight lambda, scaling method), extended `training` block (focal
  gamma, sample-weight switch, scheduler), `models` blocks, `ensemble_size`, and an `optuna` block.
- **Reporting**: diagnostics and feature-report panels plus auto-flag markdown are produced per
  symbol into the isolated v3 reports directory; runs append to `leaderboard_v3.csv`; a v2↔v3
  comparison markdown summarizes per-symbol/model validation metrics.
- **Dependency**: `optuna` is added to a task-local v3 requirements file and verified in a clean
  environment.

## Testing Decisions

A good test asserts externally observable behaviour at the two seams, never internal implementation
details: it constructs deterministic small fixtures, feeds them through the public entry points, and
checks the resulting datasets, metrics, artifacts, and report files.

- **Dataset-assembly seam**: assert the resample grid and session/lunch filtering; VWAP per day;
  cross-day target alignment; cutoff discipline (no feature derives from the 16:30 close; GRU
  windows never reach the target row); the two new Zone-B features; sample-weight shape/value; and
  that scaling/transforms are fitted only on the training slice.
- **Experiment seam**: assert that training consumes per-sample weights and focal loss, emits a
  quantile-scaler state, writes a bundle + `leaderboard_v3.csv` row + experiment JSON; that
  reproduced same-seed runs match; that an ensemble averages seed probabilities correctly; that the
  Optuna path (tiny fixture / small `n_trials`) prunes and writes the best-config JSON + final
  bundle; and that report generation writes the expected PNG/flags markdown.
- **Prior art**: `tests/conftest.py` (`make_daily_fixture`, `make_intraday_fixture`,
  `build_split_env`, `make_test_config`) plus `test_run_experiment.py`, `test_target.py`,
  `test_threshold.py`, `test_visualize.py`, `test_predict.py`, `test_features_transforms.py`.

## Out of Scope

- Any change to the existing `v1`/`v2` pipelines or their configs/reports.
- A new official SET intraday source or a `10m` production contract (10m data remains a local
  extension used only for resampling to 30-minute features).
- Adding or selecting an external ANN framework beyond PyTorch/sklearn.
- Test-split evaluation in the bake-off (test stays reserved).
- Non-`mlp`/`gru` model families.

## Further Notes

- ML correctness gates apply throughout: chronological splits; scaler/transforms fit on train only;
  features at/before the 16:00 cutoff; validation used for threshold and hyperparameter selection;
  test reserved; every experiment records symbol, feature set, periods, split, seed, hyperparameters
  and metrics.
- Unusually strong results must be audited for leakage before being treated as improvements.