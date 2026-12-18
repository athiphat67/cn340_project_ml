# Task 1: controlled minute-data research

This isolated experiment implements the approved 1m/5m/10m comparison, small price-path feature families, longer-history learning curve, and fully nested model/profile/history selection. It does not change the official close-tick-parity target, open sealed Test, or replace the existing model.

## Reproduce

Run from the repository root using the existing Python 3.11 environment:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests/task1/minute_research -v
.\.venv\Scripts\python.exe -m src.task1.minute_research.run --stage prepare
.\.venv\Scripts\python.exe -m src.task1.minute_research.run --stage train
.\.venv\Scripts\python.exe -m src.task1.minute_research.run --stage report
.\.venv\Scripts\python.exe -m src.task1.minute_research.verify
```

Configuration: [task1_minute_research.yaml](../../../configs/task1_minute_research.yaml). Dataset and training stages refuse to overwrite existing output directories. For an intentionally new reproduction, copy the config to a new version and change BOTH output paths before preparation. Do not delete old runs or silently alter their config. The report stage can regenerate reporting from a completed frozen run; it does not retrain or select anything.

No new ML dependency or neural-network framework was installed. The small ANN uses the existing scikit-learn MLP. `threadpoolctl` is supplied with scikit-learn and restricts native math threads for reproducibility/performance. A separate `.cache/task1_pdf_review` contains a one-off PDF reader used only to inspect public SET documentation; it is not part of the pipeline or its environment.

## Protocol frozen before training

| Component | Rule |
|---|---|
| Target | Existing Decimal-validated raw official SET close / its official price-band tick size, modulo 2 |
| Symbols | ADVANC and KBANK, separate models |
| Daily label source | `setsmart_eod`, never the adjusted reference ZIP |
| Development | 2021-01-04 through 2026-06-11; Arrow filters exclude rows from 2026-06-12 onward |
| A10 | Same MT5 1m source aggregated to 10m, completed bars through 15:40 |
| B5 | Same source aggregated to 5m, completed bars through 15:40 |
| C5 | Same source aggregated to 5m, completed bars through 15:45 |
| D1 | Original 1m observations, completed bars through 15:45 |
| Outer evaluation | Exact legacy 300 dates per symbol, five 60-day blocks; legacy fold train-end boundaries retained |
| History | Starts 2024-03-18, 2023-01-01, or 2021-01-04; identical evaluation dates |
| Inner evaluation | Three expanding time-series splits, one-row gap, identical validation dates across histories |
| Candidates | Two logistic regularizations, two shallow RF settings, one small regularized MLP |
| Profiles | Core 8, core+parity 13, core+path 14, full 23; no current daily-close input |
| Selection | Inner mean balanced accuracy, then lower Brier, fewer features, config order |
| Threshold | Fixed 0.5; no outer threshold optimization |
| Primary workflow | `nested_joint`: arm, profile, history and model chosen within outer training only |
| Baselines | Majority, cutoff parity, 60-training-day conditional transition; baseline chosen using inner folds |
| Inference | Paired 10-day moving blocks, 2,000 repeats; Holm across 9 comparisons × 2 symbols × 2 metrics |

The date lock is per symbol; ADVANC and KBANK need not share the same first test date. New arms do share all dates within each symbol. Training rows are not forced to inherit legacy market-context missing-row exclusions. Consequently comparisons to previously published legacy scores are descriptive; the new same-source A10 is the controlled baseline for cadence attribution.

`nested_joint` selection uses no outer score. The predeclared scenario metrics are diagnostics, not nine chances to name the best outer-scoring model a champion. The final research artifact runs the same inner selection on full Development. No production promotion is automatic, even if an individual score appears strong. Historical reuse of Development still makes this an exploratory study, not a newly untouched test.

## Mathematical feature interpretation

The complete executable catalog is in [features.py](features.py); the prepared dataset includes `feature_catalog.csv` with each formula, rationale and availability. Let `G(P)` be the continuous coordinate across the official SET tick bands and `q(P)` the approved local-band tick parity. These are deliberately distinct: crossing a tick-band boundary must not change the target definition.

Core features measure the cutoff parity/lattice state, previous official close, recent displacement and observation age. The minute groups test parity switching, observed price recurrence and persistence, clock-window variation and reversals. Quality features explicitly measure missing observations. The same clock intervals, not an assumed number of recent rows, define windows. Gaps break consecutive-move statistics. Missing values remain missing until a training-only median imputer is fitted; no price or volume is forward-filled.

These formulas establish what the feature measures; they cannot establish that it predicts the future. Group ablations and out-of-fold comparisons provide empirical evidence, subject to uncertainty and the repeated-Development limitation. The minute-close path is not the tick-by-tick transaction path. Broker `tick_volume` cannot reconstruct exchange aggressor flow, queue sizes or quote imbalance; these quantities are excluded from the fitted feature profiles. [MQL5 documents tick volume and trade volume as separate fields](https://www.mql5.com/en/docs/constants/structures/mqlrates).

## Data audit

Prepared version: `data/processed/task1-minute-controlled-v1/`.

- 694,743 source minute rows in the permitted date range were validated for timestamps, duration, unique keys, OHLC consistency, legal official ticks and finite nonnegative activity fields.
- 578,079 source minute rows remain through the 15:45 information cutoff. Derived 5m has 129,472 bars; derived 10m has 68,716 bars, including late partial buckets that are excluded from A10 features by their bar-end time.
- All 129,472 rebuilt 5m keys match the supplied 5m file. OHLC, volume, tick volume and maximum spread all match with absolute tolerance 1e-9. There are 40,677 observation-incomplete 5m bars; an elapsed 5m bucket is not necessarily five observed minutes.
- Each symbol has 1,315 labeled days. The official daily history has one additional date without minute data per symbol (2021-04-01); the controlled arm cohort is the common available-date intersection. No fixed outer evaluation date was dropped.
- `source_timezone` is null throughout the inspected source rows. Inherited verification flags do not independently establish timestamp semantics. This remains provisional data.
- Most late windows are well observed, but 2021-03-31 has 12-minute staleness and 2025-03-28 has 98-minute staleness for both stocks. The latter matches the official 14:07 market halt. This is an audit explanation only, not a retrospectively added predictive feature. [SET halt announcement](https://www.set.or.th/en/market/news-and-alert/newsdetails?id=95282700&symbol=SET).
- SHA-256 hashes cover whole input files for integrity. That can read bytes from a file containing sealed dates; it does not materialize, inspect or score sealed rows. Avoid claiming that absolutely no sealed-file bytes were touched.

## Components and outputs

`data.py` handles source filtering, validation, resampling and daily target assembly using the existing target implementation. `features.py` constructs price-only intraday features and joins lagged daily context. `models.py` owns training-only preprocessing, estimators and baselines. `validation.py` performs inner selection and generates frozen outer predictions. `report.py` checks exact pairing and performs inference. `run.py` provides the versioned CLI and integrity checks.

`predict.py` accepts current minute observations and strictly previous-day official closes; it refuses sealed dates and labels any replay inside the model's training period as a smoke test, not a performance evaluation. `verify.py` independently checks source/data hashes, daily lags, temporal boundaries and all ten primary OOF refits. The audit CLI defaults to this version's result path. It reproduces recorded probabilities to within 1e-12 and tests target-free inference against cached features. These two audit/replay modules were added after training; their hashes are recorded separately in `verification.json` without altering the frozen training-source hashes.

The result directory contains frozen config/source hashes, all 1,620 inner model-fit records, 540 candidate summaries, fold-local selections, OOF predictions, per-fold and pooled metrics, paired inference, confidence/coverage diagnostics, and two research-only model bundles. These counts include a final inner-selection pass per symbol, separate from the five outer evaluation folds. Additional outer/final refits and baseline calculations are not included in the 1,620 count.

See [external-data requirements](EXTERNAL_DATA_REQUIREMENTS.md) for the next source needed if price-only features fail to improve reliably. The rationale for nested selection follows [scikit-learn's nested cross-validation explanation](https://scikit-learn.org/stable/auto_examples/model_selection/plot_nested_cross_validation_iris.html); this implementation substitutes chronological splits for the shuffled classification example.
