# After-close next-session morning Up campaign

Predict **12:29 close(d+1) > first morning open(d+1)** after the completed
session on Prediction date d. Equal prices are Not Up. The Outcome date is the
next observed trading session, determined before rejecting invalid prices.
Tomorrow's opening/pre-lunch prices are labels only. Today's complete closing
records are available inputs. This is a separate experiment from the existing
16:00/full-next-session and same-day classifiers.

## Inputs and eligibility

Use the configured KBANK and ADVANC one-minute Parquets from the supplied
21 October 2026 release. Keep sources unchanged and record hashes. An eligible
outcome requires a first morning record within 09:55–10:00 Bangkok and the
12:29 start-labelled minute ending at 12:30. Invalid prices remain unlabeled;
they never shift a prediction to a later Outcome date.

Prediction sessions require a recorded closing-auction minute in 16:35–16:40.
An arbitrary last record is insufficient evidence of completion. There is no
fixed 16:00 input cutoff or five-minute freshness rule in this campaign. An
operational caller must wait for source completion after the close.

The trading clock retains scheduled morning 09:55–12:30 minutes and afternoon
minutes from 14:25 before 25 March 2024, or 13:55 afterward, through the
recorded closing minute. Incomplete historical days retain the clock through
16:41 but cannot be Prediction dates. These source-proxy windows include
auction uncertainty; absent auction-window records remain missing. Lunch and
overnight closures do not advance the clock. No source observation is dropped
silently; timestamps outside these configured windows cause an explicit error.

## Representations

Every duration aggregates the same source clock independently, splitting at
lunch and session boundaries. Nonempty partial candles retain observed OHLCV;
empty slots stay missing. The final candle is bounded by the same recorded
closing time at every duration. Thirty-minute candles are anchored to each
source-session window, rather than the legacy grid that merged noon/afternoon.

Rolling windows use **trading-minute offsets**, not counts of observed rows.
Baseline period n means n × 30 trading minutes at all resolutions. Candle
boundaries can be partial; window membership is determined by candle end time,
with historical return/DPO endpoints taken from the exact one-minute source
boundary so partial candles cannot lengthen their horizons. Missing endpoint
minutes are not replaced with another price. Coverage is measured from the
original observed M1 slots over the exact scheduled window, independently of
the selected candle duration. At least 80% source coverage and two usable
observations are required for rolling reductions; source targets are never
imputed. EMA/RSI smoothing uses time-based adjusted exponential means with
decay matched to the baseline EMA/Wilder parameters and a source-coverage
gate. This is a documented intraday adaptation. SAR updates only on observed
events, followed by the same trading-time window/coverage rules.

- MLP, Logistic Regression and HistGradientBoosting start from the same fifteen
  intraday-adapted candidates: four horizon returns, their momentum difference,
  SMA distance, RSI, return volatility, volume z-score/trend, session opening
  gap and two gap normalizations, opening-to-close return and VWAP drift.
  Opening gaps use eligible session opens and the preceding completed close;
  gap denominators stop at the preceding close. Session VWAP remains the
  existing candle-midpoint/MT5-volume approximation. VWAP drift is missing below 80% session
  source coverage. Endpoint-only opening/closing returns do not require
  intermediate prices. Per-model feature
  selection fits the initial training prefix independently.
- Tatane: 21 indicator families × baseline periods 6–26 (180–780 minutes),
  training-only ANOVA/MI selection of 225 values, three identical 15×15 channels.
- Proposed: eight indicator families × baseline periods 3/5/10/20/40/60
  (90/150/300/600/1,200/1,800 minutes), one 8×6 channel.

Imputation fits training data only. Entirely missing tabular training features
are explicitly retained as zero; image preprocessing uses its existing
train-fitted fallback and refuses fewer than 225 nonconstant Tatane candidates.

## Selection and execution

Frozen outcome-date boundaries from the replacement release are KBANK train
through 2023-12-06/validation through 2025-05-14 and ADVANC train through
2023-12-07/validation through 2025-05-15. They are not recomputed after source
quality/warm-up exclusions. A shared 3,360-minute warm-up supports the longest
Tatane KST/smoothing requirement. All model/duration pairs share eligible
samples per stock; stocks need not share one intersected calendar.

Use eight expanding development windows, starting at 55% of development, with
one-row inner/outer purges and chronological inner validation. MLP/HistGB each
receive **50 tuning trials total per stock/duration** inside the first outer
training prefix. Their selected features/parameters remain locked for later
outer windows; epochs/thresholds use the current window's inner partition.
Logistic Regression jointly searches Standard/Quantile scaling, the existing
six C values and greedy backward feature elimination on that initial inner
partition; its decision threshold is the fitted outer model's training-score
median. This avoids using later window outcomes to select an earlier model.
Both CNNs receive **20 trials per outer fold** and threshold 0.5.

Retain weighted focal loss for MLP (gamma 2), weighted logistic/class-balanced
loss for Logistic Regression, weighted binary log loss for HistGB, and
unweighted BCE for both CNNs. Re-anchor return/recency weights within each
training prefix using next-session morning return. Preserve existing epoch,
patience, search-space and seed policies. Neural fitting explicitly uses CUDA;
one process fits one model at a time. CPU is an explicit verification option.

Rank by arithmetic mean outer-window balanced accuracy, then mean accuracy,
then lower BA standard deviation. Exact ties stay ties. Report pooled metrics
separately, plus per-window F1/confusion matrices and training-majority,
resolved-morning persistence and applicable same-input comparators. Different
representations/losses/budgets mean this compares complete pipelines.

## Commands

Run from the repository root with the existing Python 3.11 GPU environment:

```powershell
$env:PYTHONPATH = "$PWD\src\task2"
$morningPython = "$PWD\src\task2\spectral_v2_arch\.venv\gpu\Scripts\python.exe"
& $morningPython -B -m pytest src/task2/noon_arch/tests -q -p no:cacheprovider
& $morningPython -u -B -m noon_arch.run_campaign --smoke
& $morningPython -u -B -m noon_arch.run_campaign
```

Smoke mode uses all stock/model/duration combinations but only one fold, one
tuning trial, two epochs, seed 42 and no backward elimination. It verifies
execution, not performance. Full mode refuses reduced budgets/universe and
runs 30 → 15 → 10 → 5 → 1 minutes with fresh selection/tuning at each stage.

`--output` selects a fresh output directory; an existing directory is refused.
`--config` accepts an explicit campaign YAML; `--device cpu` is an explicit
choice. Every run records the resolved inherited settings. No new dependency,
framework or installation is needed.

## Outputs and limitations

The configured ignored report directory holds `status.json`, source/config
fingerprints, sample identities, per-duration data/exclusion audits, per-model
fold/trial records, excluded dates/reasons, restored bundles, `SUMMARY.md` and `SUMMARY.csv`. Summary
updates expose completed candidates without claiming a partial campaign is
complete. Failures stop later stages, retain diagnostics and require a fresh
output directory for a new run; automatic resume is not implemented. A full
completion requires all fifty combinations and verified restoration.

Historical-test scores and production/live-order refits are outside this
campaign. Previously viewed development periods support descriptive selection,
not independent confirmation. Source opening prices, missingness, original
timezone and MT5 volume retain the provenance limitations documented by the
release. Saved fold bundles are development artifacts, not deployment approval.
