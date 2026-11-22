# Pre-open CNN: integer-baht closing-price parity

New user-approved 1D CNN experiment, isolated from previous bundles. Predict
ADVANC/KBANK official same-day `floor(raw_close) % 2`, 0=Even, 1=Odd, strictly
before **08:30 Asia/Bangkok**. For example 150.50 is Even, 151.00 and 151.50 are
Odd, and 506 is Even. Tick size validates input prices; tick parity is not truth.

## Environment

Python 3.11 is required. The existing `.venv` is not modified. A clean CNN
environment can live inside the already ignored `.venv/cnn/` directory:

```powershell
.\.venv\Scripts\python.exe -m venv .venv/cnn
.\.venv\cnn\Scripts\python.exe -m pip install torch==2.11.0 --index-url https://download.pytorch.org/whl/cu128
.\.venv\cnn\Scripts\python.exe -m pip install -r src/task1/requirements_task1.txt
.\.venv\cnn\Scripts\python.exe -m pip check
.\.venv\cnn\Scripts\python.exe -c "import torch; print(torch.__version__, torch.cuda.is_available())"
```

The CUDA wheel is optional; CPU-only machines can omit the CUDA-specific line
and install the requirements normally. `torch==2.11.0` is the only new direct
dependency, needed for convolution, automatic differentiation and AdamW. It was
selected from the official available Windows/Python3.11 CUDA12.8 wheels, not a
nightly. No system drivers, CUDA toolkit or global packages are installed.
An existing `.venv/cnn` should be reused/inspected, not recreated over user work.

## Data, features and availability

The [checked V3 data loader](../preopen_v3/data.py) reads checksum-pinned
SETSMART raw official daily OHLCV, 2021-01-04..2026-06-11. Arrow filters before
conversion to pandas. Sealed labels from 2026-06-12 are not materialized or
scored; source SHA-256 reads whole-file bytes without evaluating those labels.
Bad rows are quarantined; raw prices are never interpolated or rounded.

The [balanced V3 builder](../preopen_v3/features.py) supplies exactly 12
candidate input channels, all using completed sessions before each row's target
date. A CNN window ending on frame date `t` therefore contains observations
through `t-1`, not target-day prices. The nested profiles are:

| Profile | Input channels |
|---|---|
| 8 | stable two-baht phase sine/cosine, ATR20, previous move/ATR, five-day momentum/ATR, prior close location, relative log volume20, centered integer Odd balance20 |
| 10 | the eight above + previous body/ATR and volatility ratio5/20 |
| 12 | the ten above + integer parity switch20 and the other primary stock's momentum/ATR |

Every parity history uses the new integer-baht definition. Stable phase zeros
are snapped only at machine epsilon; raw prices are not changed. Other-stock
context is explicitly not a SET/sector index. Unverified minute or adjusted
series are not used. Reusing these causal formulas isolates the benefit of CNN
temporal feature extraction rather than inventing indicators after seeing scores.

All candidates use common eligible target dates: at least 60 prior observations
at the *first* step of a maximum-60-session window, followed by valid latest
previous-session data. This longer common warmup is fixed before scoring.
The number of sequence samples is not daily rows multiplied by lookback length;
overlapping windows are not treated as independent new trading days.

Availability of historical daily data is **assumed 18:00**, not established
publication-time evidence. A backfill `retrieved_at` is never used as knowledge
time. Live use requires real timezone-aware `available_at` values and the caller
must verify the target and immediately previous exchange trading sessions.

## Train-only extraction and normalization

For each training fold, fit median imputation, constant/correlation filters and
none/StandardScaler/RobustScaler on the **unique input-session rows** covered by
its training windows. No duplicate-window weighting, validation statistics,
global imputation or whole-dataset normalization. Profile/normalization choices
are selected inside inner folds. No supervised feature ranking outside training.

Each small causal CNN has two left-padded convolutions (dilations1/2), GELU,
dropout, global/last pooling and a latest-state skip into its logit. These are
learned temporal features, not extra hand-crafted input columns. Small models,
AdamW decay and gradient clipping limit capacity; no claim that depth improves
this small dataset is made. BCEWithLogitsLoss is unweighted, with no synthetic
time-series samples or class labels drawn from the future.

Within every fit, a chronological training tail chooses epochs with a gap; its
scaler is fitted only on the earlier sub-training portion. A fresh network and
preprocessor are then refitted on all permitted training rows for that epoch
count. Neither the inner scoring block nor outer validation controls stopping.
Seeds340/341/342 are all averaged; a lucky seed is never chosen by accuracy.

## Registered comparison and evaluation

Before any fit, `experiment_config.json` records all inputs, code/config hashes,
eligible dates and 42 candidates: **24 CNN conditions + 18 tabular controls**.

- CNN: profiles8/10/12 × lookbacks20/60 × scalers none/standard/robust with width8;
  plus the same profiles/lookbacks with width16, standard scaling and more decay.
- Tabular controls: Logistic Regression, Random Forest and Histogram Gradient
  Boosting receive latest/window mean/window std from the same causal sequence,
  with all three profiles, standard scaling and both lookbacks20/60.
- Expanding outer4×100, inner2×60, gap1 session, fixed threshold0.5.
- Select a CNN and a tabular control independently using inner accuracy, then
  balanced accuracy and registered order as tie-breaks. Outer scores do not
  change the search, feature list, threshold or final winner.
- Report the selected-CNN workflow, selected-tabular workflow, training-majority,
  previous integer parity and all three individual seed workflows on identical
  outer dates. Individual seed results are diagnostics, never alternatives to
  choose after evaluation. Learned preprocessing stays training-only throughout.
- Record confusion matrices, balanced accuracy, F1 Odd, Brier, ROC AUC, class
  shares, early-training curves, selected epochs/features/parameters and paired
  moving-block bootstrap intervals. These intervals do not remove research reuse.

Development was explored repeatedly in earlier work. Nested validation remains
exploratory; an independent future evaluation is required before promotion.
The final refit comes from full-Development **inner** selection, not the outer
candidate with the largest historical score. The saved model always contains
the CNN ensemble; a better baseline is reported honestly, not renamed a CNN.

## Run and test

Run from repository root. No existing experiment directory is overwritten.

```powershell
.\.venv\cnn\Scripts\python.exe -B -m unittest discover -s tests/task1/preopen_cnn -p "test_*.py" -v
.\.venv\cnn\Scripts\python.exe -B -m src.task1.preopen_cnn.train --config src/task1/preopen_cnn/config.json
```

Outputs under `result/task1/task1-preopen-cnn-v1/` are ignored generated artifacts:
registered config, cleaning ledger, feature dictionary, sequence eligibility,
inner scores, incremental outer checkpoints, predictions, metrics, model bundle,
manifest with checksum, schema and report. Change `--output` for a new run.
Never edit frozen source/config while a run is active; source hashes are checked
again before packaging. Existing V2/V3 outputs and user edits stay untouched.

## Inference

```powershell
.\.venv\cnn\Scripts\python.exe -B -m src.task1.preopen_cnn.predict --bundle result/task1/task1-preopen-cnn-v1 --daily data/processed/task1-provisional/master_prices_v1_1.parquet --date 2026-06-12 --previous-session 2026-06-11 --replay-at 2026-06-12T08:00:00+07:00 --output result/task1/task1-preopen-cnn-v1/replay_smoke.json
```

The example is an explicitly labelled **historical replay**, not live inference
or a Test score; it reads only input history before June12. Live callers omit
`--replay-at` and provide current official history with genuine availability.
The API checks target-day clock and cutoff before and after computation, previous
session freshness, train end and source/schema. A calendar/provider is not added.
All metadata and feature extraction are shared between training and prediction.
Load trusted local joblib files only; checksum integrity is not authentication.
Framework versions are checked. Bitwise identity across devices is not promised.
Keep the hashed training source with the bundle: changing shared feature formulas
requires a new model/version. The loader checks artifact integrity and framework
versions; the full source-hash audit is recorded and verified at training handoff.

See [Thai results and verification](RESULTS_TH.md).

## Primary technical references

- [PyTorch installation](https://pytorch.org/get-started/locally/)
- [Conv1d](https://docs.pytorch.org/docs/stable/generated/torch.nn.Conv1d.html)
- [Reproducibility limitations](https://docs.pytorch.org/docs/stable/notes/randomness.html)

Only `requirements_task1.txt`, this new package and its tests are in scope.
No raw-data writes, system installation, commit, push, merge or remote changes.
