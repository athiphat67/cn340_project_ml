# Pre-open spectrogram CNN V4 — compact multiscale research

Approved successor to [V3](../preopen_spectrogram_v3/README.md), not a live model.
See [config.json](config.json) and [RESULTS_TH.md](RESULTS_TH.md).
The user approved the new INNER eligibility rule; historical protocols are not modified.

## Unchanged contract

ADVANC/KBANK target: `floor(raw official close in baht) % 2`, even0/odd1,
strictly before08:30 Asia/Bangkok. This is a project deadline, not the exchange's
actual opening time. Preserve price10, Standard normalization, extended history,
60-session lookback, combined power/real/imaginary images, periodic Hann and
seeds340/341/342. Preprocessing fits training only, on unique input sessions.
The inherited Arrow loader excludes prices from2026-06-12 before materialization.
No target-day features, raw numerical bypass, threshold tuning or new data.

## Four fixed candidates

| Name | STFT FFT/hop | Encoder/readout | Parameters with10 retained features |
|---|---|---|---:|
| control_N16 | 16/4 | Exact historical width8, global/latest means | 2769 |
| compact_N16 | 16/4 | Width4, ordered3x3 tiles and latest3 frequency bands | 1281 |
| compact_N8 | 8/2 | Same compact network | 1281 |
| compact_multiscale | 16/4 +8/2 | Same shared compact encoder; average embeddings | 1281 |

The compact model preserves coarse frequency AND time location, not every pixel.
Adaptive-bin boundaries may overlap. Explicit slice means support deterministic
CUDA backward. Width/readout change together versus control: pipeline comparison,
not a parameter-matched causal isolation. Multiscale adds no parameters; it is two
views of the same60 observations, not extra independent data or new features.

Images are numerical tensors, not annotated PNGs. In multiscale, each separately
train-normalized image is packed into a30x9x39 tensor (with all10 features).
The model crops9x12 and5x27 BEFORE convolution. Frequency padding and the join
never enter a convolution; no resizing/interpolation of spectral coefficients.
Single-scale images match historical preprocessing bitwise.

## Training diagnostics, not forecast scores

Before searching, use the first outer TRAINING prefix only: first16 examples of
each class, sorted chronologically. For control and compact_multiscale, check
finite gradients and nonzero optimizer changes for every parameter tensor.
Then attempt to memorize these32 training examples for1000 epochs, seed340,
lr0.01, dropout0, weight decay0; report whether training accuracy reaches95%.
These are diagnostic overrides, NEVER forecast hyperparameters. Memorization is
not generalization. Nonfinite/missing gradients or absent updates stop execution;
failure to reach memorization95% is reported explicitly, not silently called PASS
and not used to select a stock predictor. No validation/test examples enter this check.

## Approved INNER selection rule

Keep outer4x100 and inner2x60 chronological blocks, gap1, threshold0.5,
AdamW/early stopping/three-seed averaging as in V3. Compare combined INNER OOF120
days to the majority predictor fitted separately on each INNER training prefix.
To qualify, a candidate must have both class recalls>0, balanced accuracy>0.5,
and accuracy strictly greater than this fold-trained majority baseline. Rank
eligible candidates by accuracy, balanced accuracy, then registered table order.
The rule does NOT require each individual inner block to pass independently.

If none qualify, selection is `None`, NOT the best constant classifier. Every
fixed candidate and its seed members still predicts every outer date. A primary
`selected`400-day workflow exists only when all four outer prefixes have an
inner-qualified choice; otherwise primary accuracy is null and the report says
`NO_FULL_COVERAGE_QUALIFIED_WORKFLOW`. Never score only the passing days/folds.
An inner-qualified model may still collapse or fail on outer dates; report that
failure without switching to a post-hoc outer winner. Final Development search
also may returnNone. Store all four final candidate models for research only;
an unqualified model is never designated the final winner/live predictor.

## Reproducibility and execution

Use existing Python3.11/PyTorch dependencies. V4 reuses V3's optimizer via its
factory argument; it does not copy the optimizer or modify hash-frozen old source.
Source/config/tests/input/environment are registered before any real diagnostics
or fitting. Old saved OOF feedback and all outer scores are deferred until every
search/final refit has completed. Compare fixed candidates against prior V2/V3,
majority/previous-parity baselines on identical dates. Control must reproduce
V3's N16_original probabilities within1e-15. Paired10-day block bootstrap1000
draws describes uncertainty, not independent confirmation or multiplicity correction.

```powershell
.\.venv\cnn\Scripts\python.exe -B -m unittest discover -s tests/task1/preopen_spectrogram_v4 -p 'test_*.py' -v
.\.venv\cnn\Scripts\python.exe -u -B -m src.task1.preopen_spectrogram_v4.experiment
```

Optional identical-source parallel execution: first run `--prepare-only`, then
two separate `--resume --worker ADVANC` / `--resume --worker KBANK` processes,
wait for BOTH to finish, and run `--resume` to assemble/defer-score/verify.
Worker files are symbol-isolated. Resume requires identical registration and
refuses completed experiments. Artifact path: `result/task1/task1-preopen-spectrogram-v4/`.
Trust only locally generated joblib bundles.

## Limitations

The Development cohort has already informed earlier research; it is not an
untouched Test. Even60% here requires separately approved independent confirmation.
Prior EOD18:00 availability is assumed, not historical publication proof.
Pre2021 calendars are provider-inferred; corporate actions not independently
verified. An earlier audit saw sealed-period legacy metadata, so never claim
no person/tool ever saw any sealed value. No sealed scores drive this experiment.
No intraday/context/volume admission, dependency installation or Git/remote action.
