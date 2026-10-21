# Three CNN development experiment specification

Prepared 2026-10-15, Asia/Bangkok. User scope: implement the three discussed
architectures using the existing GPU. Implementation checks include a bounded
GPU smoke run; a full tuning campaign is a separate run. The package is
[paper_cnn_arch](../../src/task2/paper_cnn_arch/README.md).

This specification adds one isolated experiment. Existing
[target terminology](../../CONTEXT.md), [Task 2 protocol](../../src/task2/README.md),
[next-session target decision](../adr/0001-next-session-up-target.md),
[development/deployment decision](../adr/0003-next-session-development-calibration-and-deployment-gate.md)
and previous evidence remain authoritative for their original workflows.
The earlier [research note](accuracy-improvement-evidence.md) describes consumed
historical evidence, weighting diagnostics and significance limitations.

## Source architectures and adaptation boundary

1. Jia, Gao and Deng, 2022, *Stock Market Prediction Based on Time-frequency
   Analysis and Convolutional Neural Network*, DOI
   [10.1088/1742-6596/2224/1/012017](https://doi.org/10.1088/1742-6596/2224/1/012017).
   Section 2.2 and Table 1: raw price STFT, triangular bands, pre-weighting;
   Conv32 3x5, LeakyReLU, max pool 3x7, Conv32 3x5, LeakyReLU, dense16 and a
   scalar price-change output. Original 2,400 one-minute inputs, Hann1024,
   hop16 and 240/480-bar horizons belong to a different market/data grid.
   Reported MAE improvement does not establish direction accuracy.
2. Tatane, Sahib and Zaki, 2024, *From Time Series to Images: Revolutionizing
   Stock Market Predictions with Convolutional Deep Neural Networks*,
   [publisher PDF](https://thesai.org/Downloads/Volume15No1/Paper_44-From_Time_Series_to_Images.pdf),
   Section IV.6/Figure 3: input15x15x3, Conv25 2x2, dropout, Conv12 2x2,
   dropout, flatten, dense100, dropout, three-class output. The labels identify
   Buy/Sell/Hold extrema, not this project's next-session outcome.
3. The proposed model: input1x8x6; Conv16 1x3 with horizontal same padding;
   ReLU; Conv32 8x1; ReLU; flatten192; dense16/ReLU; dropout0.2; scalar output.
   It has **7,297 parameters**. Lookbacks mix first within an indicator; the
   second convolution then combines all indicator identities. No spatial
   pooling or pretrained image weights are used.

All three outputs become a binary logit for the existing next-session target.
No source paper explicitly supplies a reproducible training loss; unweighted
BCE is a common experimental control, not a claimed paper reproduction.

## Frozen representation and ambiguity choices

Numerical settings live in the package's
[YAML configuration](../../src/task2/paper_cnn_arch/config_three_cnn.yaml).

### Jia adaptation

Use the existing ten canonical cutoff-visible observations per session,
excluding every 16:00 label bar. A sample contains 20 or 60 sessions ending at
the current cutoff. Sampling is a trading-observation index, not a uniform
wall-clock frequency measured in Hz; overnight/lunch gaps are not imputed.

STFT uses raw positive prices, periodic Hann64, hop4, no padding/demeaning,
one-sided FFT and window-energy scaling. Compute log(max(power, 1e-12)); apply
16 triangular, unit-area filters. The 18 boundary points follow a power-1.5
spacing on [0, Nyquist]. Weights decline linearly from 1 toward 0.5 as band
center increases. These numerical filters/weights are declared adaptations:
the paper does not publish enough values for exact reconstruction. They are
fixed, not selected by observing outer outcomes.

Normalize each band on inner/outer training prefixes, then apply weights.
Applying fixed positive band weights before independent standardization would
cancel their effect. Numeric shapes are 1x16x35 or 1x16x135. The CNN retains the
paper's convolution/pooling sizes, dense16, LeakyReLU slope0.01 and an explicit
ReLU dense activation. The activation/slope choices fill undocumented details.

### Tatane adaptation

Use own-stock cutoff OHLCV, including the current visible session. Build these
21 families at the 21 periods **6 through 26 inclusive** (441 candidates):
RSI, Williams R, MFI, MACD, PPO, ROC, CMF, CMO, SMA, EMA, WMA, HMA, TEMA,
CCI, DPO, KST, EOM, signed DMI, SAR distance and volume, plus drawdown.
Drawdown explicitly substitutes for unavailable point-in-time interbank-rate
data. This is not an assertion that drawdown is the paper's IBR.

The paper inconsistently specifies 21 periods and the inclusive range6..27.
The 6..26 convention resolves the count explicitly. Formula choices are in
[features.py](../../src/task2/paper_cnn_arch/features.py): RSI uses Wilder
exponential smoothing; MACD/PPO compare max(2,n//2) and n EMAs; KST sums
k*ROC(k*n), k1..4, smoothed over max(2,n//3); DMI is +DI minus -DI using Wilder
smoothing; EOM uses source-volume units without arbitrary volume scaling.
DPO uses a trailing historical shift. SAR starts at acceleration0.02, caps0.2,
and its close/SAR distance is averaged over n. Volume is the trailing mean.
Drawdown is the maximum peak-to-subsequent-trough decline in the trailing n
prices. No centered rolling calculation or negative shift is used.

The [local feed documentation](../../src/task2/data_10m/README.md) warns that
MT5 volume is not certified SET volume and has historical scale discrepancies.
These input limitations are preserved and disclosed, not silently corrected.

Retain warm-up NaNs. Each fitting prefix supplies medians and per-feature
means/stds; wholly missing columns become zero/constant and are ineligible for
selection. At least225 nonconstant training candidates are required. Rank by
ANOVA F and MI (three neighbors, seed42), expanding the common top-k until the
intersection contains225. If larger, choose the best summed ranks with original
index breaking ties; sort the final225 indices before reshaping. The paper
does not specify how its intersection achieves exactly225; this is our rule.
The final image has three identical channels, resolving unspecified RGB
construction without introducing new information or color mappings.

Use ReLU convolutions, dropout **0.15 (15%)** as an explicit assumption; the
paper prints0.15%. The second convolution has stride2, making Figure3's 14x14
to7x7 reduction explicit. The dense activation is ReLU. A one-logit output
replaces three classes. All these ambiguities are recorded rather than
claiming an exact replication.

### Proposed adaptation

Use canonical official-close history through d-1 only; current label close is
never an input. The eight rows are cumulative n-session return, mean simple
return, sample return std, fraction of strictly positive returns, distance from
SMA, distance from EMA, Wilder RSI and maximum trailing drawdown. Columns are
3,5,10,20,40,60 trading sessions. The array is1x8x6; numeric values remain
numeric. Train-only median imputation and individual cell standardization are
saved for inference. Warm-up dates are never silently removed.

## Common experimental controls

- Target: close(d+1)>close(d); ties are Not Up. Prediction cutoff16:00 Bangkok.
- Preserve the exact existing eligible development dates and outcome-date
  splits; compare all models on the same dates. Train+validation only; original
  test files may be read by legacy provenance/reference helpers, but no test
  prediction or test score is constructed by this comparison.
- Eight disjoint expanding outer blocks; initial55% of development, one-row
  purge; latest15% of each outer-training prefix is inner validation with its
  own preceding one-row purge. Assert training outcomes resolve strictly
  before the first validation prediction date.
- Fit every imputer, scaler, supervised selector and model within the
  appropriate training prefix. Inner settings select fresh outer refits.
- Common unweighted BCE, AdamW, fixed score threshold0.5; 100-epoch maximum,
  patience10; earlier epoch wins tied inner balanced accuracy.
- Twenty trials for each architecture/stock/fold; tune log learning rate
  1e-4..1e-2, log weight decay1e-6..1e-3 and batch32/64. Jia additionally selects
  20/60-session context. Architectures/dropout remain fixed. Refit seeds42/43/44
  and average sigmoid scores, without asserting probability calibration.
- Baselines: majority of that outer-training prefix (tie chooses Not Up);
  previous official-close direction available at cutoff, namely
  close(d-1)>close(d-2); and Logistic Regression using the corresponding
  preprocessed family, independently selecting C0.01/0.1/1/10 and Jia context
  on inner validation. This avoids using yesterday's unresolved next-session
  label as a supposedly available baseline.
- Report per-class recall, confusion matrices, BA, accuracy, F1, AUC,
  single-class folds, losses, seeds, capacity, runtime and GPU memory.
- Pooled BA and paired baseline improvements use aligned moving date blocks,
  length5, 10,000 resamples and95% intervals. They are descriptive, uncorrected
  for six model/stock comparisons or adaptive research decisions. They are not
  intervals for mean fold BA. No new deployment or significance gate is adopted.

## Verification and storage

Use existing Python3.11/PyTorch CUDA, one job, FP32, deterministic convolutions,
explicit failure if CUDA is unavailable, and bounded inference batches. Initial
smoke uses one trial/fold/seed, two epochs and100 bootstrap draws for all six
stock/model combinations. Smoke metrics cannot establish predictive quality.

Tests cover future/cutoff mutation invariance, unchanged date memberships,
label-realization purges, train-only selection/normalization, numeric feature
order, actual CPU/CUDA fitting, finite gradients/losses via training, and saved
model restoration. Implementation also runs relevant existing suites, Python
imports/syntax and repository whitespace checks. The verification record will
report actual outcomes and limitations rather than assuming passes.

All source belongs to `src/task2/paper_cnn_arch/`; the YAML, README, tests,
verification and small GPU smoke summary are reviewable. Detailed trial
records, predictions, manifests and model bundles remain in existing ignored
`reports`/`artifacts` paths, with fresh device/run subdirectories. Original
inputs and all previous results are preserved. Full-run budget is960 tuning
fits plus144 outer refits and baseline fits. No full run is authorized merely
by the implementation smoke checks. No commit or remote action is included.
