# V7: paper-motivated frequency/loss ablation

Research sources, limitations and code-to-paper mapping:
[RELATED_WORK_TH.md](RELATED_WORK_TH.md), [references.bib](references.bib).
The user requested literature-backed application and continued fitting on2026-10-21.
Completed results and verification: [RESULTS_TH.md](RESULTS_TH.md).

## Scope

Use admitted SETSMART daily data2021-01-04..<2026-06-12, integer-baht target,
strictly before08:30 Asia/Bangkok. No MT5/intraday/futures/new ZIP/older Yahoo
prices are used. The unanswered V6 timezone question remains unanswered; this
experiment does not infer provisional-minute permission. It does not resolve
the V6 source conflicts. Prior daily EOD18:00 availability remains an assumption.

Keep V5's daily10 features,60 sessions,Standard scaling,Hann,combined Fourier
power/real/imaginary images,STFT16/hop4+8/hop2 and compact shared CNN.
Sequence imputer/filter/scaler fit unique TRAIN observations; image moments fit
TRAIN images only. No raw numerical bypass or new underlying feature channels.

Four registered candidates: BCE control; three positive learned frequency gates
with BCE; focal gamma2; effective-count class-balanced focal gamma2/beta0.999.
The first change is architecture-only, the last two change the training objective
only. No combined gate+focal candidate or post-hoc hyperparameter search.
All epoch selection uses the same unweighted early-tail BCE as the old model.
Early-fit class weights use early-training labels only; refit weights use full
training labels only. Focal sigmoid outputs are not assumed calibrated confidence.

The old training runtime has no criterion hook and its hashes are frozen. A scoped
compatible loss adapter reuses preprocessing, architecture, early split, seeds,
metrics and qualification rules. CPU tests must reproduce old BCE states/curves;
real BCE OOF must reproduce V5 daily10 probabilities within1e-15. No monkeypatches.

## Fixed evaluation and safeguards

Outer4x100 and inner2x60 chronological blocks,gap1,seeds340/341/342,threshold0.5
and optimizer settings unchanged. Each candidate predicts all400 dates per stock,
2024-10-11..2026-06-11. Select only from inner scores using the approved V4 gate:
both recalls>0,balanced accuracy>.5,accuracy>fold-trained majority. Rank qualified
accuracy,balanced accuracy,then registered order. None means None; no fallback
constant winner. Primary selected accuracy exists only if all4 prefixes qualify.
Outer scores are deferred until all searches/refits finish. All final models are
research-only; never choose a live winner based on the largest outer table value.

Source/config/tests/literature/bibliography are frozen before training. No overwrite
of completed runs. Resume requires identical source/config/environment. Workers
are symbol-isolated. Learned gates are inspected descriptively, not causal feature
importance. Block-bootstrap intervals do not correct multiplicity or turn reused
Development into an untouched Test. Independent confirmation needs later approval.

```powershell
.\.venv\cnn\Scripts\python.exe -B -m unittest discover -s tests/task1/preopen_spectrogram_v7 -v
.\.venv\cnn\Scripts\python.exe -u -B -m src.task1.preopen_spectrogram_v7.experiment --prepare-only
.\.venv\cnn\Scripts\python.exe -u -B -m src.task1.preopen_spectrogram_v7.experiment --resume --worker ADVANC
.\.venv\cnn\Scripts\python.exe -u -B -m src.task1.preopen_spectrogram_v7.experiment --resume --worker KBANK
.\.venv\cnn\Scripts\python.exe -u -B -m src.task1.preopen_spectrogram_v7.experiment --resume
```

Configuration: [config.json](config.json). Generated artifacts are ignored under
`result/task1/task1-preopen-spectrogram-v7-research-loss/`.
Tiny32-example diagnostics use the FIRST outer TRAIN prefix only with500epochs,
lr0.01,dropout0,weight_decay0. These overrides are not forecast hyperparameters;
training memorization is not predictive accuracy. Nonfinite/missing gradients or
zero updates stop execution; failure to memorize95% is reported, not hidden.

No dependency installation, raw overwrite, old source/model modification, sealed
score access, commit/push/merge/PR or external write. No60% guarantee. Papers on
Shanghai regression, sensing or visual classification do not establish parity
predictability for ADVANC/KBANK. Earlier legacy audits saw sealed metadata; whole
file integrity hashing is not equivalent to analyzing sealed price rows.
