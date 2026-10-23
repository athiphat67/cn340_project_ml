# Pre-open spectrogram CNN v2 (research only)

Isolated successor to [v1](../preopen_spectrogram/README.md). It does not replace
any released predictor. The objective is >=60% chronological out-of-fold accuracy
**per symbol**, ADVANC and KBANK, predicting every eligible day. This is a goal,
not a claimed guarantee or a new decision threshold.

## Unchanged prediction contract

- `y = floor(raw official closing price in baht) % 2`: even=0, odd=1.
- Prediction cutoff is strictly before 08:30 Asia/Bangkok. This is the project
  deadline, not a claim about the actual exchange opening time.
- Daily feature rows are shifted once, so only previous completed sessions enter
  the target-day input. Prior EOD availability assumes 18:00; historical release
  timestamps and corporate actions are not independently established.
- Test starts 2026-06-12. Arrow filters dates before materializing price rows;
  hashing the complete immutable source is not evaluating its Test rows.
- Two independent history cohorts: SETSMART since 2021-01-04, or Yahoo since
  2016-08-25 followed by SETSMART. Calendar before 2021 is provider-inferred.

## Images and features

Each input is a 60-session window of 8–12 underlying price/state features.
The six initial feature profiles and all mutable choices are in
[config.json](config.json), inheriting v1's configuration. The candidate union is
15 features, not 15 simultaneous model inputs. Train-only constant/correlation
filtering may leave fewer than eight channels; report retained names explicitly.
No volume, target-day price, external input or numerical bypass enters the CNN.

The additional conditional state feature estimates the probability of next-day
odd given the latest known parity from 60 **completed** transitions, using
Beta(2,2) smoothing. It falls back to the unconditional smoothed probability when
fewer than ten transitions match; a missing session invalidates a transition.
Like every other feature, it is shifted once. Its historical labels are known
before the prediction cutoff, not the target day's unknown close.

For each normalized feature, compute uncentered, unpadded STFT with periodic Hann
or rectangular windows: FFT16/hop4 or FFT32/hop8. Right alignment always includes
the latest input; FFT32/hop8 omits the four oldest samples in a length60 window.
Let `Z = FFT(window * samples) / sqrt(sum(window**2))`. Compare:

- `power`: `log1p(abs(Z)**2)` (same operation order as v1 for exact control).
- `complex`: `asinh(real(Z))`, `asinh(imag(Z))`.
- `combined`: power plus the two signed complex components.

Unlike power alone, signed complex components retain coefficient sign/phase
before the network. This does not guarantee that a trained CNN exploits it.
Components are stacked as channels, not stock features: 10 underlying features
produce 10/20/30 image channels. Images are tensors, not annotated chart PNGs.
Matched controls hold the underlying features, scaler, window, training settings
and dates fixed, but extra channels increase the first convolution's parameter
count. They compare pipelines, not a parameter-count-matched causal effect of phase.

The sequence imputer, constant/correlation filter and Standard/Robust scaler fit
only unique training sessions, not repeated overlapping windows. Per-image-channel
mean/std then fit training images only. Fresh versions fit each inner and outer
training prefix and each early-stopping split. The image-only Conv2d architecture
reuses the existing trainer, without a raw-price or latest-feature skip branch.

## Frozen adaptive selection

Every outer training prefix runs its **own** adaptive search with two chronological
inner validation blocks of 60 days and a one-session gap. All trials average
seeds340/341/342; no seed is picked for its score. Rank by accuracy, then balanced
accuracy, then earlier registered trial. Decision threshold stays0.5.

1. Compare 24 image/history/window/resolution configurations using price10 and
   Standard scaling.
2. For the best candidate in each image mode, compare six 8/10/12-feature profiles
   and both scalers. Reuse identical trials only within the same training prefix.
3. For the top two candidates, compare six fixed learning-rate/width/dropout/
   weight-decay variants. The unmodified candidate remains eligible.
4. Greedily add/remove one feature within8–12 from the declared union. Up to two
   iterations; continue only if inner accuracy increases by at least1/120. The
   incumbent remains eligible, so **inner** best score cannot decrease.

Outer evaluation is four chronological 100-day blocks (2024-10-11..2026-06-11),
gap1. Outer predictions are saved for reproducibility but **not scored or used as
search feedback** until all searches and final refits finish. Report cumulative
round1–4, primary adaptive winner, secondary phase-only winner, matched image
controls, three individual seeds, prior-v1 saved OOF and causal simple baselines.
Do not interpret outer round improvements as guaranteed or monotonic.

Early stopping uses a chronological15% training tail (minimum60), gap1, up to100
epochs, patience12 and min_delta1e-4. Each selected seed is refit from scratch on
its entire permitted prefix using the chosen epoch count. A final Development
search/refit produces research weights, not a live or independently confirmed ML.

Repeated Development research is not an untouched Test. Selection across many
inner trials can overfit those inner scores. A point estimate >=60% here would
still require separately approved independent evaluation. Paired chronological
block-bootstrap intervals (10-day blocks,1000 draws) describe uncertainty, not
proof of future performance. Do not keep tuning against outer scores to reach60.

## Running and reproducibility

Use the existing Python3.11 CNN environment and approved PyTorch dependencies:

```powershell
.\.venv\cnn\Scripts\python.exe -u -B -m src.task1.preopen_spectrogram_v2.experiment
.\.venv\cnn\Scripts\python.exe -u -B -m src.task1.preopen_spectrogram_v2.experiment --resume
.\.venv\cnn\Scripts\python.exe -B -m unittest discover -s tests/task1/preopen_spectrogram_v2 -p 'test_*.py' -v
```

Resume requires the exact registered source/config/environment and refuses to
overwrite a completed experiment. Cache replay exposes only the original
decision prefix, never later-stage winners to earlier-stage parent selection.
Raw input and old artifacts are read-only. Outputs are ignored under
`result/task1/task1-preopen-spectrogram-v2-adaptive/`. No dependencies are added.

Registration freezes source/input/config hashes before fitting. Search JSONs
record candidates, feature names, train/validation bounds, seeds, early curves,
epochs and inner predictions. Final verification rechecks source/model hashes,
metrics, chronology, selection prefixes, paired comparisons, train-only image
transform reconstruction and label-free inference. PNGs illustrate earliest
training data only; their pixel labels never enter the model. See
[RESULTS_TH.md](RESULTS_TH.md) for actual results and limitations.

An earlier audit opened legacy metadata/diff entries containing sealed-period
values. They did not drive scores/selection. Therefore this project must not claim
that no sealed-period value has ever been visible anywhere in its research history.
