# Pre-open spectrogram CNN v3: controlled resolution/readout study

Research-only successor to [v2](../preopen_spectrogram_v2/README.md), approved
2026-10-18. No historical source/artifact is overwritten and no live model is
replaced. See [RESULTS_TH.md](RESULTS_TH.md) for the completed results.

## Unchanged task and information boundary

Predict ADVANC/KBANK same-day `floor(raw official close in baht) % 2`, even=0,
odd=1, strictly before08:30 Asia/Bangkok. This is the assignment deadline, not a
claim about the exchange's opening time. Daily inputs are shifted exactly once,
using previous completed sessions. The inherited prior-EOD18:00 availability is
an assumption, not historical publication proof. The source loader filters prices
before2026-06-12 in Arrow before materialization; Test is not scored.

## Frozen four-way experiment

Fixed underlying price10 features, Standard scaling, extended Yahoo+SETSMART
history, 60-session inputs, periodic Hann, combined power/real/imaginary maps.
Price10 is documented by the inherited [configuration](../preopen_spectrogram/config.json).
No feature/scaler/image-mode/history/hyperparameter search accompanies this test.
Train-only median imputation and constant/correlation filtering remain unchanged;
report actual retained feature counts. Ten retained features produce30 image
channels, not30 underlying stock features.

| Candidate | FFT / hop | Readout |
|---|---|---|
| N16_original | 16 / 4 | Historical global and latest-frame frequency means |
| N8_original | 8 / 2 | Same historical readout |
| N16_frequency_bands | 16 / 4 | Ordered3-band global-time and latest-frame means |
| N8_frequency_bands | 8 / 2 | Same3-band readout |

Images are `[channels, frequency, time]`:30x9x12 or30x5x27 with all ten features.
Both resolutions use all60 historical observations, no padding/centering, and
include the latest completed observation. Frequency units are cycles per trading
session, not Hz. Inherited transform: `Z = FFT(window*x)/sqrt(sum(window**2))`;
channels concatenate `log1p(abs(Z)**2)`, `asinh(real(Z))`, `asinh(imag(Z))`.
Channel mean/std fit training images only, after train-only sequence transforms.

The convolutional trunk stays Conv2d(30,8,3), GELU/dropout, Conv2d(8,8,3),
GELU/dropout. Historical readout averages frequency entirely. The new readout
adaptively pools to three ordered frequency bands, both over all time and at the
latest STFT frame. Adaptive bands overlap when frequency bins are not divisible
by3; it preserves coarse frequency location, not all image positions. Neither
head has a raw/latest numerical bypass. Width8 parameter counts are2769/2801:
the32 extra weights mean this is not a parameter-matched causal isolation of
positional information. No improvement is guaranteed.

Band boundaries follow adaptive average pooling, implemented with explicit slice
means because the installed CUDA adaptive-pooling backward is nondeterministic.
Deterministic training remains enabled; CPU equivalence and GPU gradients are tested.

## Selection and evaluation

Use the existing four chronological100-day outer blocks, two60-day inner blocks,
gap1, threshold0.5 and seeds340/341/342 averaged without seed picking. Each outer
prefix selects independently per stock using INNER accuracy, balanced accuracy,
then the frozen table order. All four models remain reported, but the primary
result is the nested `selected` workflow, not the post-hoc best outer row.
Early stopping uses a15% training tail, minimum60, gap1, max100, min-run12,
patience12, min_delta1e-4. Fresh preprocessing/network refit the full permitted
training prefix at each seed's chosen epoch. Best epoch may be1.

Outer scores and old saved predictions are deferred until all searches and final
Development refits finish. Compare majority/previous-parity baselines and saved
v1/v2 OOF on identical dates/labels. N16_original must reproduce v2's matched
combined/extended control probabilities within1e-15. Report paired moving-block
bootstrap intervals (10 sessions,1000 draws), not just point estimates.

Repeated Development research is NOT an independent Test. Even >=60% would need
separately approved independent evaluation. No outer-score feedback drives this
experiment, but the choice to research v3 was informed by prior Development
results. Earlier legacy metadata inspection exposed sealed-period values; do not
claim no person/tool ever saw any such values. Pre2021 calendars remain
provider-inferred and corporate-action provenance is not independently verified.

## Files and reproducibility

The new factory-injected [training.py](training.py) serves both readouts without
monkeypatching or refactoring hash-frozen historical modules. Tests require
bitwise CPU trainer/full-control equivalence, causal feature mutation invariance,
train-only normalization, model gradients/position sensitivity, and end-to-end
artifact verification. Source/config/input/environment are registered before fit;
resume refuses changed registration or an already completed run.

```powershell
.\.venv\cnn\Scripts\python.exe -B -m unittest discover -s tests/task1/preopen_spectrogram_v3 -p 'test_*.py' -v
.\.venv\cnn\Scripts\python.exe -u -B -m src.task1.preopen_spectrogram_v3.experiment
.\.venv\cnn\Scripts\python.exe -u -B -m src.task1.preopen_spectrogram_v3.experiment --resume
```

Artifacts are ignored under `result/task1/task1-preopen-spectrogram-v3/`.
The joblib bundle is trusted-local research only, with no approved live API.
Intraday inventory checks local manifest existence/hash and existing publication
flags only, not price quality; no intraday data is admitted or downloaded. Further
data-quality/timestamp auditing and independent evaluation need separate approval.
No dependency, target, cutoff, shared split or metric changes are made.
