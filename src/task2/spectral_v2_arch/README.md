# Signed spectral Next-session Up experiment

## Current target and execution

The active target is `Up(d) = final_close(d+1) > open(d+1)`, where
`d+1` is the next observed trading session. Prediction remains at 16:00
Bangkok on `d`, with completed bars through 15:30. Both tomorrow prices
are labels only; neither enters today's inputs. Ties are Not Up; missing
next-session prices remain unlabeled without skipping to a later session.

This corrected contract supersedes target descriptions in the archived
research specifications linked below. Architectures, representations,
train-only preprocessing, chronological split boundaries, folds, losses
and tuning budgets are preserved. Existing outcome-date memberships are
reused where prices are valid; label values and return weights change.

Neural training and refits default to explicit CUDA, with no silent CPU
fallback. Use the existing Python 3.11 GPU environment. New outputs are
under `reports/next_session_open_close` and
`artifacts/next_session_open_close` (plus existing device/run subfolders).
Old results, weights and incompatible references are not reused.
Historical-test scoring remains outside these CNN development workflows.

Before a full spectral comparison, run the corrected `cnn_arch` full
campaign to generate the target-matched residual reference under
`../cnn_arch/reports/next_session_open_close`. Missing or old-target
references fail explicitly. Fixture-based GPU smoke checks can verify
the new training path without claiming a complete reference campaign.


This separate experiment tests information-preserving spectral inputs for KBANK
and ADVANC. Each stock uses only its own cutoff-visible close history. The exact
existing train/validation prediction dates and eight outer folds are
reused with corrected labels. Prior results and datasets are preserved; model
and representation definitions remain unchanged.

## Setup and commands

GPU execution is now the default. Use the isolated CUDA environment for this
experiment; the existing CPU environments and CPU evidence remain available.
The laptop's RTX 3060 has 6 GiB of GPU memory. The task-local
[GPU requirements](requirements_gpu.txt) pin PyTorch 2.13.0 with CUDA 12.6 from
the official PyTorch wheel index, using the existing NVIDIA driver.

From the repository root, GPU setup is:

```powershell
.venv/Scripts/python.exe -m venv src/task2/spectral_v2_arch/.venv/gpu
src/task2/spectral_v2_arch/.venv/gpu/Scripts/python.exe -m pip install -r src/task2/spectral_v2_arch/requirements_gpu.txt
```

The downloaded CUDA wheel is large. The verified installation used task-local
temporary/cache directories on D: because Windows' default C: temporary drive
had insufficient space. No existing user files or caches were deleted.

From `src/task2`, run GPU checks using:

```powershell
spectral_v2_arch/.venv/gpu/Scripts/python.exe -B -m spectral_v2_arch.run_comparison --smoke --device cuda --jobs 1
```

CUDA is explicit and fails clearly if unavailable. `--device cpu` selects CPU;
`--device auto` permits an automatic choice. A single GPU uses one worker to
avoid competing jobs on its 6 GiB memory. Training transfers batches from host
memory; validation and prediction use bounded inference batches. FP32, focal
loss, split rules and the 0.5 threshold are preserved. No mixed precision is
introduced. Runtime provenance records the CUDA build, GPU and execution
device. GPU profiles synchronize work and record peak allocated memory; timings
exclude host-to-device batch transfers, validation and input construction.

New CLI outputs add `cuda` or `cpu` below the target-specific report and matching
artifact directories. Prior CPU outputs are preserved. The archived original reference
remains a frozen CPU result for its old target; device changes can alter numerical behavior, so it
is context rather than a claim of bitwise equivalence across hardware.
Earlier-target GPU evidence is documented separately in
[GPU_VERIFICATION.md](GPU_VERIFICATION.md) and
[GPU_SMOKE_REPORT.md](GPU_SMOKE_REPORT.md).

For CPU execution, use Python 3.11 and the existing PyTorch framework. From the repository root:

```powershell
.venv/Scripts/python.exe -m pip install -r src/task2/spectral_v2_arch/requirements_spectral_v2.txt
```

The [task requirements](requirements_spectral_v2.txt) include root shared
requirements and declare existing task training/test dependencies. PyWavelets
1.9.0 is the only added dependency; it computes signed wavelet coefficients and
supports Python 3.11 and an explicit CWT precision setting. The original v3 task
requirements have an unresolved relative shared-requirements include, so this
new file includes the actual root requirements directly without editing v3.

From `src/task2`, with that environment active:

```powershell
python -m spectral_v2_arch.run_comparison --audit-only --device cpu
python -m spectral_v2_arch.run_comparison --smoke --device cpu --jobs 2
```

The CLI requires an explicit mode. The current authorized work covers
implementation, audits, tests and smoke profiling. The following full campaign
command is available for a separately approved run:

```powershell
spectral_v2_arch/.venv/gpu/Scripts/python.exe -m spectral_v2_arch.run_comparison --full --device cuda --jobs 1
```

Run the workflow tests from the repository root:

```powershell
.venv/Scripts/python.exe -B -m pytest src/task2/spectral_v2_arch/tests -q -p no:cacheprovider
```

## Inputs and numerical contracts

The [configuration](config_spectral_v2.yaml) declares both 20/60-session contexts,
all transform settings, capacity/search bounds, training settings and outputs.
Each context has 200/600 completed bars from the original ten-bar session
template, plus one earlier close for return construction. Latest inputs are
15:30 canonical bars completed by the 16:00 Bangkok cutoff. All 16:00 label bars
are excluded from inputs, including historical sessions.

| Input | Construction | Channels x frequency/scale x time |
|---|---|---|
| Original reference | Log1p power of log-return STFT | 1 x 17 x 22/72 |
| Complex-return control | Real and imaginary STFT of log returns | 2 x 17 x 22/72 |
| Complex price path | Real and imaginary STFT of log(C / first visible C) | 2 x 17 x 22/72 |
| Signed wavelet map | Real and imaginary Morlet CWT of that price path | 2 x 16 x 200/600 |

Fourier transforms use periodic Hann length 32, hop 8, one-sided FFT, no
padding/demeaning, and window-energy scaling. Price paths use the 200/600 visible
prices; the leading price is used only for return construction. No RGB mapping,
image resizing, raw-feature branch, peer input or pretrained weights are used.

The CWT uses `cmor1.5-1.0`, sixteen geometric scales from 4 to 32 observations,
precision 12 and FFT convolution. Frequencies must remain within Nyquist. Direct
and FFT convolution are compared numerically. The bounded prefix is zero
extended by the backend: large-scale coefficients near both edges remain
boundary affected. This is a fixed, documented transform assumption rather than
an estimate of unavailable future prices. Scale frequencies and wavelet support
widths are recorded. Neither complete reconstruction nor superiority of these
settings is claimed. The dependency's distribution and module version strings
are both recorded because the inspected wheel reports them differently.

Channel/frequency or channel/scale normalization fits training tensors only.
During tuning it fits the purged inner-training prefix; before outer refitting
it fits the outer-training prefix. Constant-bin standard deviations have the
same numeric floor as the original experiment.

## Two-stage comparison

Stage A evaluates the three new representations using the original residual
layout, adapted only for two input channels. Its original one-channel
return-power results supply the fourth reference candidate. Reuse requires
matching original input hashes, configuration/source fingerprints, row
identities, trial completeness, dates and labels; original records are never
rewritten.

Within each outer fold, the representation with the highest residual inner
balanced accuracy is selected; ties favor the stable candidate order (original
power first, followed by the configured new candidates). Stage B tunes compact
Inception-inspired and Xception-style models on that inner-selected
representation. Each architecture independently tunes 20/60-session lookback.
Outer outcomes never choose its representation, hyperparameters or stopping
epoch. The input selected for a stock can consequently differ across folds.

All models use a small classification head and restrained downsampling on
native maps. Inception uses reduced-channel parallel 1x3, 3x3 and 3x7 branches.
Xception uses a regular convolution stem followed by separable residual blocks.
These are small adaptations, not literal InceptionTime, Xception or ResNet18/50.
The parameter ceiling is declared in configuration and checked before fitting.

Each new study has 50 trials selected by unweighted inner balanced accuracy,
40 maximum epochs and six-epoch patience. The existing weighted focal loss
gamma 2, recency weighting and optimizer/scheduler behavior are retained. The
classification threshold remains 0.5. Inner training adds the already-approved
one-row purge; every training outcome must precede the first validation cutoff.
Fresh outer models use seeds 42/43/44 and average their sigmoid scores. Scores
are not claimed to be calibrated probabilities.

The full budget is 2,400 Stage A plus 1,600 Stage B trials, with 240 newly fitted
outer seeded models. Original reference models are reused. Smoke uses one trial,
one outer fold, two epochs and one seed per new study: ten new trials/models
across both stocks. Full-budget reference inner scores can win against these
smoke studies, so smoke rankings are not fair research comparisons.

## Reporting, resuming and verification

Detailed JSON, trial traces, audits and runtime profiles live in ignored
`reports/`; saved model/normalization bundles live in ignored `artifacts/`.
Checkpoints reject changed code/configuration/inputs/reference provenance, missing
bundles and changed bundle checksums. Failures preserve trial traces and a clear
partial-status failure record. A matching checkpoint resumes without refitting.
For changed experiment settings, use a config with fresh output directories.

Reports show the original reference, fixed-representation runs, inner-selected
residual control and the two architecture challengers. They include balanced
accuracy, AUC, confusion matrices, single-class prediction counts, seed metrics,
score ranges, parameters, runtime and tensor storage. Moving-block intervals
describe pooled outer predictions, not the mean of fold balanced accuracies.
Input tensor bytes measure tensor storage, not total process memory.

The final architecture ranking retains worst fold, mean balanced accuracy,
lower variability, AUC and lower parameter count. Mean balanced accuracy
strictly above 0.5 counts as observed research success for the selected model,
separately per stock. Smoke, supplied fixtures, failed/incomplete studies and
missing/stale audit receipts never assess that success. Statistical significance
and deployment remain separate; no historical test is scored or used to tune.

Smoke profiling discards synthetic max-width training models at every native
input shape. The seven-/forty-epoch scenarios project the full serial 4,000-trial
budget using measured batch-step times. They exclude validation/preparation and
are not wall-clock bounds; actual stopping, batch size and parallel throughput
can differ. The full campaign requires a later review of those costs and approval.

The actual smoke evidence and verification limits are recorded in
[VERIFICATION.md](VERIFICATION.md) and [SMOKE_REPORT.md](SMOKE_REPORT.md).

## Separate historical-test evaluation

Historical scoring is a separate approved step using the shared
[historical evaluator](../historical_test_scoring.py). After all full campaigns
finish, it freezes the last development fold's inner-selected parameters,
representation and epoch count for each representation/model candidate.
The selected-representation residual, Inception and Xception candidates keep
their development decisions; test performance cannot replace them.

Fresh three-seed CUDA refits fit normalization and return/recency weights only
on development rows whose outcomes resolve before the first test prediction.
Unresolved boundary labels are purged without removing test dates. The
threshold remains 0.5. Frozen decisions, restored-model checks, immutable input
hashes, a development-majority baseline, per-row predictions and descriptive
test metrics are saved separately from the unchanged development records.
See the [base CNN instructions](../cnn_arch/README.md#separate-historical-test-evaluation)
for the command and combined result-table location. Historical test results
do not drive tuning, architecture selection or live-order approval.

## References and why they informed the experiment

- [SciPy STFT](https://docs.scipy.org/doc/scipy/reference/generated/scipy.signal.ShortTimeFFT.html)
  defines complex coefficients and squared-magnitude spectra. Linearity explains
  identical power under global sign inversion; retaining real/imaginary values
  tests this information loss.
- [PyWavelets CWT](https://pywavelets.readthedocs.io/en/latest/ref/cwt.html) describes
  time/scale coefficients, sampling limits and backend precision. It motivates
  the signed map and numerical checks, not a financial accuracy claim.
- [Torrence and Compo](https://paos.colorado.edu/research/wavelets/bams_79_01_0061.pdf)
  explain edge effects, motivating explicit bounded-prefix boundary handling.
- [InceptionTime](https://arxiv.org/abs/1909.04939) motivates multiple temporal
  filter sizes; its original evidence is 1D classification, so the 2D adaptation
  is an engineering choice.
- [Xception](https://arxiv.org/abs/1610.02357) motivates separate spatial filtering
  and channel mixing; its image results do not establish stock predictability.
- [ResNet](https://arxiv.org/abs/1512.03385) supports residual optimization, while
  its overfitting example cautions against adding depth without evidence.

The [full research note](../../../docs/research/spectrogram-alternatives-and-cnn-architectures.md)
also discusses financial studies and their metric/horizon limitations. No cited
source guarantees >0.5 balanced accuracy on this exact two-stock protocol.
