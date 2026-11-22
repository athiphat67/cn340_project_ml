# Pre-open price-only spectrogram CNN

Approved isolated research for ADVANC / KBANK. Target remains
`floor(raw official same-day close in baht) % 2`: 0 Even, 1 Odd. Prediction cutoff
is strictly before **08:30 Asia/Bangkok**, not the SET opening time.

## Frozen question and inputs

Does a small 2D CNN on time-frequency power images improve over the existing
1D CNN architecture on identical price-only inputs? Does expanding training
history from 2021 to 2016 help? This is a **pipeline** comparison, not a proof
that a frequency representation alone causes an improvement: parameter counts,
pooling, and image-channel standardization differ and are recorded.

Use the existing registered SETSMART/Yahoo V1.1 master checksum. Before pandas,
Arrow excludes all dates from 2026-06-12. Whole-file hashing reads bytes, not
Test labels for scoring. Validate source-specific raw prices and tick alignment
without rounding, interpolation, adjusting labels, or replacing source files.
Yahoo before 2021, SETSMART thereafter; the release provenance declares raw
unadjusted prices. Original raw payloads are absent locally, so independent
corporate-action and publication-time revalidation is unavailable. Historical
availability remains the explicit prior-EOD 18:00 assumption. The pre-2021
calendar is provider-inferred. Volume is **not** an input to any candidate.

An earlier read-only source audit opened a historical release-diff document
containing some sealed-period entries. Do not claim sealed values have never
been materialized in this conversation. They did not enter model fitting,
selection or scoring; this experiment's price loader excludes those dates.

## Price-only feature extraction

Every row for target day t uses completed observations no later than t-1.
Reuse the causal, tested builders, but provide ONLY these ordered inputs:

| Profile | Channels |
|---|---|
| price8 | sin/cos of previous close modulo 2 baht; prior ATR20; previous signed baht move; previous close location; momentum5 / ATR20; mean absolute baht move20; previous high-low range |
| price10 | price8 + continuous upper/lower integer-boundary distance / ATR20 |
| price12 | price10 + prior official tick size; empirical Odd probability from 60 past baht-move scenarios |

Exact names/order are in [config.json](config.json). Formulas and provenance
are exported to `feature_dictionary.csv`. The scenario feature is a smoothed
historical approximation, NOT a calibrated forecast distribution. Boundaries
are continuous distances, not executable tick distances. Missing zero-range
close locations and insufficient-history features remain missing until imputed.

Median imputation, constant/correlation removal (abs r >= .98) and
Standard/Robust scaling fit **unique training-input session rows** only.
No supervised ranking. Profiles can retain fewer than 8/10/12 channels; record
each fit's names. The old builder may compute unused volume extras, but the
explicit catalog excludes them; tests mutate all volumes to prove independence.

## Spectrogram definition

One example contains 60 chronological feature rows, hence completed underlying
observations through t-1. Transform EACH feature separately; do not concatenate
unrelated features into a fictitious time signal. Stack maps as channels:
`[examples, retained features, frequency, STFT time]`.

Periodic Hann window, real FFT, no centering/padding/detrending:
`log1p(abs(STFT)**2 / sum(window**2))`. Frequencies are cycles per trading
session (0 through .5), not audio Hz. N16/hop4 gives 9 x 12 bins;
N32/hop8 gives 17 x 4. **Right-align** complete windows to the latest observation:
the latter begins four sessions into the 60-session input rather than silently
discarding the four latest sessions. No manufactured future samples.

After log power, fit per-channel image mean/std using TRAINING images only
(std floor 1e-6). Overlap weights these training image moments, but does not
create independent labels; sequence scaling still uses unique sessions.
No image-specific auto-contrast, RGB colormap, axis, title, or target is fed to
the CNN. PNGs are training-prefix scientific illustrations only.

Power images lose complex phase/sign: x and -x have identical power maps.
They cannot create information missing from prices or guarantee better parity
accuracy. No wavelet/Mel substitution, hybrid raw skip or extra features are
silently added. 2D CNN: two width8/kernel3 padded Conv2d/GELU/dropout.25 blocks,
global mean and latest-frame frequency mean pooling, one Odd logit. No raw
price bypass. The 1D control reuses `CausalCNN`, including its latest-state skip.

## Prespecified evaluation

36 candidates: 2 histories x 3 profiles x 2 scalers x (1D + 2 STFT settings).
Recent history independently recreates its 60-session warmup. Extended adds
eligible labels without changing the outer 4 x 100 scoring dates. Inner 2 x 60
dates are required identical across histories; gap1 throughout. All seeds
340/341/342 are averaged. Threshold .5, accuracy primary, balanced accuracy
then registered order break ties. No class weighting/seed picking/augmentation.

AdamW lr .001, decay .02, batch256, clip1; max100 epochs, patience12, min12
before stopping, delta1e-4. A chronological training tail (15%, at least60,
gap1) chooses each seed's best epoch; a fresh network and preprocessor refit
ALL permitted training rows. Tail sizes therefore differ with history length.
The selected epoch can be <12; min12 constrains stopping, not epoch selection.

Primary workflows choose the best sequence and best spectrogram using INNER
scores, including choice of history. Also report history-specific selections,
all individual seeds (diagnostics, never selection), majority for both histories,
and previous integer parity. Four fixed price10/Standard workflows (1D and
N16/h4 for each history) are descriptive controls, not outer-chosen winners.
Report every registered workflow, balanced accuracy/confusion/AUC/Brier and
paired moving-block10/bootstrap1000 uncertainty. No multiplicity correction or
independent research-reuse correction: intervals are descriptive.

Final research bundles select again using inner folds on full Development,
NEVER the largest outer result. Their future accuracy is unknown. Low-level
inference accepts y=None but this is **not a live clock-guarded adapter**.
No statistical promotion, independent Test score, or guaranteed improvement.

## Reproduce

Python 3.11, existing approved PyTorch environment; no dependency additions:

```powershell
.\.venv\cnn\Scripts\python.exe -B -m unittest discover -s tests/task1/preopen_spectrogram -p "test_*.py" -v
.\.venv\cnn\Scripts\python.exe -B -m src.task1.preopen_spectrogram.experiment
```

Run from repository root. Output `result/task1/task1-preopen-spectrogram-v1`
is ignored; existing output directories are refused. Registration freezes
source/config hashes BEFORE fitting; do not edit executable source during a
run. Includes cleaning, formulas, price-only frames, training PNGs, every inner
score/fit curve, OOF predictions, summary, final bundle, manifest/checksum and
independent reload/metric verification. Only load trusted local joblib files.

See [Thai results](RESULTS_TH.md). Existing code/results stay unchanged; no
installation, download, commit, push, merge or remote mutation is authorized.
