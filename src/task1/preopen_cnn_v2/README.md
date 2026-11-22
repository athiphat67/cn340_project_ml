# Pre-open CNN V2 — approved stage 1

Isolated research for ADVANC/KBANK, predicting `floor(raw official close) % 2`
strictly before 08:30 Asia/Bangkok. No raw/shared/V1 files are modified.
Python 3.11 and the existing approved PyTorch environment are reused; no new
dependency. Stage1 does not implement TCN, density forecasting or live deployment.

## Prespecified questions

1. Do boundary/baht-movement features improve over the original eight channels?
2. Does none/Standard/Robust scaling help when other factors are held fixed?
3. Does a 5/10/20/60-session window help when other factors are held fixed?
4. Is local external-context evidence sufficient for admission before 08:30?

## Features and extraction

[config.json](config.json) contains exact ordered profiles:

| Profile | Registered input channels |
|---|---|
| original8 | Exactly V1's balanced8 formulas, for a matched control |
| boundary8 | Two stable two-baht sine/cosine coordinates, ATR20, signed previous baht move, relative log volume20, Odd balance20, upper/lower boundary distance divided by ATR20 |
| boundary10 | boundary8 + prior official tick size + rolling empirical Odd probability |
| boundary12 | boundary10 + mean absolute baht move20 + previous high-low range in baht |

All features on frame date `t` use completed observations no later than `t-1`.
No global winsorization, adjusted-price substitution or raw-price rounding occurs.
Boundary distances describe **continuous** integer geometry: at 150.00 the lower
distance is zero (an infinitesimal decrease changes floor parity); this is NOT a
claim that a zero-sized or off-grid trade is executable. Tick size is a predictor
and raw validation rule, never a replacement target definition. The sine/cosine
already encodes price phase; engineered distances add an explicit interaction
with volatility, not a claim of new independent price information.

The empirical feature takes the latest 60 completed close-to-close **baht**
changes, adds each to the last known close, calculates hypothetical floor parity
and applies a Beta(1,1) smoothing prior. It uses no target-day move, target label,
future fitted distribution or all-history class table. Hypothetical prices are
not rounded to a future tick regime; this unconditional scenario approximation
is a limitation, not a calibrated probabilistic price forecast. Missing sessions
are not bridged. A complete 60-move history is required; otherwise it is missing.

We reuse V3 causal builders, V1 sequence eligibility, unique-session indexing,
CNN/AdamW/early-stopping implementation, metrics and paired block bootstrap.
A new explicit-column preprocessing adapter avoids mutating shared registries.
Median imputation, constant/correlation filtering and scaling fit only unique
input-session rows from each training window set. Channel counts can fall below
8-12 after fold-local redundancy removal; retained names are always recorded.

## Frozen comparison

Register before fitting: 48 small CNN candidates = 4 profiles x 3 scalers x
4 lookbacks, plus 8 tabular controls = 4 profiles x Logistic/RF with Standard
scaling and L20. Architecture stays at V1's width8, kernel3, dropout.25 and
AdamW decay.02; the purpose is not to repeat a larger architecture search.
All seeds340/341/342 are averaged, never selected after outer scoring.

Keep V1's raw SETSMART source/hash, Development dates, minimum history60,
common max-window60 eligibility, outer4x100, inner2x60, gap1, threshold.5,
accuracy primary and balanced-accuracy/registered-order tie breaks. The extra
60-move feature can initially be missing; it is imputed using training only,
not by dropping extra labels and shifting evaluation dates. Sealed dates from
2026-06-12 are excluded by Arrow predicates before pandas conversion.
Previous publication availability remains explicitly **assumed 18:00**, not
verified from historical release logs. Whole-file SHA hashing reads file bytes,
not sealed labels for evaluation.

The primary `selected_cnn` and `selected_tabular` workflows choose candidates
using inner validation only. Matched **descriptive** ablations fix reference
`boundary10/standard/L20`: change profile only, scaler only, or lookback only
(11 named rows, 9 unique CNNs). These rows are not alternatives from which to
promote the largest outer score. Report every registered row, not just winners.
Final full-Development refits use fresh inner selection, not outer ablations.

V1's saved selected-CNN predictions must match all 400 symbol/fold/date/target
keys, and are reported as `previous_cnn_v1`; previous results are not retrained
or overwritten. Training-majority and previous-integer-parity remain controls.
Class shares, balanced accuracy, confusion matrices, Brier, AUC, seed diagnostics,
epochs, retained channels and paired block10/1000-repeat accuracy intervals are
recorded. Development has been reused across research: none of these are an
independent Test, and bootstrap does not erase selection/research-reuse bias.

## Context audit and artifacts

The audit reads only configured local context manifests, not context prices or
sealed rows. SET/SET50/BANK/ICT exports with inferred timestamp semantics are
not automatically admitted even if a metadata flag changes. New source approval
and genuine historical publication-time evidence are needed before use.
No external download, API credential, paid feed, installation or service change.

New generated files live only under the ignored stage1 output directory:
registered grid/code hashes, cleaning and context audits, first-outer-training
diagnostics, feature dictionary/quality, labels/features, incremental fold
diagnostics/predictions, final inner scores, summary and research bundle.
Existing output directories are refused. Source/config hashes are checked again
at completion; do not edit executable source/config during a registered run.
Research bundles use trusted-local joblib only, not a live prediction adapter.
Keep the recorded matching source and environment with the bundle.

## Run and verify

From the repository root, using the existing environment:

```powershell
.\.venv\cnn\Scripts\python.exe -B -m unittest discover -s tests/task1/preopen_cnn_v2 -p "test_*.py" -v
.\.venv\cnn\Scripts\python.exe -B -m src.task1.preopen_cnn_v2.experiment
```

Regression checks also cover the unchanged V1 CNN and V3 feature packages.
No commit/push/remote changes are authorized. See [Thai results](RESULTS_TH.md).
