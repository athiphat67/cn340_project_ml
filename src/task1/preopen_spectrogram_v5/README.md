# Pre-open spectrogram V5: prior-session minute information

This is an isolated, provisional research experiment under the user's 2026-10-20
authorization to improve the image CNN. It does not change V4, the integer-baht
target, the 08:30 Asia/Bangkok exclusive deadline, or sealed Test from 2026-06-12.
It is not a live predictor or independent confirmation of forecasting skill.
Completed results and checks: [Thai report](RESULTS_TH.md).

## Data decision

The new stock preview has 28 dates, 2026-09-07..2026-10-15, entirely after the
sealed boundary. The S50 package has 107 unique presealed dates, no continuous
contract/roll policy and unconfirmed timezone. The two packages have no same-date
overlap. Both are inventoried with checksums/date columns only and excluded from
training and selection. Archive text is untrusted data, never executable advice.

Instead, audit the existing immutable MT5 1m source against official daily ranges
on 2021-01-04..<2026-06-12. Source SHA-256 is fixed in [config.json](config.json).
All rows must have finite positive consistent OHLC, unique symbol/timestamp keys,
one-minute duration, represented Bangkok dates, and closed historical intervals.
No input is repaired or overwritten. Range mismatches stop the experiment.
Timezone/start semantics are inherited, not independently confirmed by a broker;
matching official daily ranges cannot prove either semantics or publication time.
This source admission is provisional research only, with no volume/spread inputs.

## Frozen comparison

All three candidates use the same recent-history daily cohort (1,197 examples per
stock), 60-session inputs, Standard normalization, V4 compact shared multi-scale
CNN, Hann STFT16/hop4 plus STFT8/hop2, and power/real/imaginary image channels.
No raw numerical bypass. First-layer parameter count can vary with retained
channels, so this is a pipeline comparison, not a parameter-matched causal test.

| Candidate | Daily channels | Prior-minute channels | Total before train-only filtering |
|---|---:|---:|---:|
| daily10 | Original price10 | 0 | 10 |
| hybrid10 | Phase sin/cos, ATR20, baht move, close location, momentum5/ATR20 | Observed return, consecutive RV, late observed return, odd share | 10 |
| hybrid12 | Same 6 | Same 4 plus observed count and staleness | 12 |

Minute rows start at or after 10:00 and end at or before 15:45 on the **previous
session**. This conservative fixed observation window is not a market-hours or
complete-day assertion. Late return uses available bars ending in the final
60 minutes. RV only uses adjacent one-minute observations, never lunch/data-gap
jumps. No resampling, price interpolation, backfill, or forward-fill. Missing
days remain missing; observed count is zero, not claimed exchange completeness.
Summaries require at least two observed bars; fewer means no admitted summary
(and zero admitted count), not proof that no exchange trades occurred. All actual
admitted source dates in this run have at least104 eligible bars per stock.
Reindex on the full daily session grid BEFORE shifting exactly one session.
Do not carry an older observed day into an absent previous session.

Daily summary sequences, not irregular minute bars, become spectrogram images:
frequency units remain cycles/trading-session. Median imputation, constant and
correlation filtering, sequence scaling, and image normalization are fitted on
unique training observations only; early-stop preprocessing excludes its tail.
Full formulas/availability are generated in `feature_dictionary.csv`.

## Evaluation and reproducibility

Reuse V4 training, diagnostics, selection and worker checkpoint functions without
modifying them. Four outer blocks of100 and inner2x60, gap1, fixed threshold0.5,
AdamW/early-stop settings and seeds340/341/342 are unchanged. Every candidate
predicts all400 dates, 2024-10-11..2026-06-11, with no day removed for missing
minutes. Compare daily10 vs hybrids on matched recent history; historical V4
extended-history scores are secondary descriptive comparisons.

V4's inner qualification remains: both recalls>0, balanced accuracy>0.5,
accuracy strictly better than fold-trained majority; rank accuracy, balanced
accuracy, then registered order. No eligible candidate means None. A primary
selected400-day accuracy exists only if ALL four prefixes qualify. Final models
are stored for research only. No outer feedback until all searches/refits finish.
The reused helper calls its majority key `majority_extended` internally; the final
report correctly renames it `majority_train` because this run uses recent history.

```powershell
.\.venv\cnn\Scripts\python.exe -B -m unittest discover -s tests/task1/preopen_spectrogram_v5 -v
.\.venv\cnn\Scripts\python.exe -u -B -m src.task1.preopen_spectrogram_v5.experiment --prepare-only
.\.venv\cnn\Scripts\python.exe -u -B -m src.task1.preopen_spectrogram_v5.experiment --resume --worker ADVANC
.\.venv\cnn\Scripts\python.exe -u -B -m src.task1.preopen_spectrogram_v5.experiment --resume --worker KBANK
.\.venv\cnn\Scripts\python.exe -u -B -m src.task1.preopen_spectrogram_v5.experiment --resume
```

Workers can run independently after preparation; final assembly waits for both.
Fresh runs refuse existing outputs; resume requires identical registered source,
config and environment, and refuses completed runs. Outputs are ignored under
`result/task1/task1-preopen-spectrogram-v5-prior-minute/`. No new dependencies.
Verification reconstructs all search metrics, selections, chronology, transforms,
and label-free inference. Block-bootstrap intervals are descriptive, do not
correct multiplicity, and do not make reused Development an untouched Test.
Do not promise60% or promote a constant/even-only classifier based on accuracy.

## Remaining limitations

EOD18:00 historical availability is assumed, corporate actions are not fully
independently verified, absent minute bars cannot be distinguished from no trade,
and an earlier legacy audit saw sealed-period metadata. This run does not inspect
sealed price rows or use sealed scores, but whole-file hashes read input bytes.
No source downloads, installs, commits, pushes, merges, PRs or remote changes.
