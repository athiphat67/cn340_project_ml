# GPU execution verification

Date: 2026-10-14. Approved scope: isolated CUDA setup, GPU execution for the
signed spectral experiment, correctness checks, real-data smoke studies and
runtime profiling. The full 4,000-trial campaign was not run.

## What changed

The default device is CUDA, with explicit CPU and automatic options. An explicit
CUDA request fails when CUDA is unavailable. Training moves bounded batches to
the GPU; validation and saved-model prediction also use bounded batches. CUDA
timing is synchronized. Execution remains FP32, with deterministic convolution
choices and TF32 disabled; no mixed precision was introduced.

Targets, cutoff, original train/validation rows, eight outer folds, inner purge,
loss, sample weights, selection rule, search budget and threshold are preserved.
New CLI results have device-specific directories. The original experiment,
CPU environments, original datasets and previous CPU results are preserved.
The frozen original reference remains CPU evidence, and GPU numerical behavior
can differ from CPU behavior.

Changed existing package files: `config.py`, `config_spectral_v2.yaml`,
`training.py`, `comparison.py`, `benchmark.py`, `reporting.py`,
`run_comparison.py`, `tests/test_spectral_v2_workflow.py` and `README.md`.
Added files: `runtime.py`, `requirements_gpu.txt`, this verification note and
[GPU_SMOKE_REPORT.md](GPU_SMOKE_REPORT.md). Generated evidence and the isolated
environment remain ignored under the package's `reports`, `artifacts` and
`.venv` directories. Shared dependencies and previous model source were not edited.

## Environment and checks

- Python 3.11.9; PyTorch **2.13.0+cu126**, CUDA build 12.6.
- NVIDIA GeForce RTX 3060 Laptop GPU, **6 GiB**, existing driver 566.07.
  CUDA availability and an actual GPU matrix operation passed.
- A clean isolated environment at `.venv/gpu` installed successfully from
  [requirements_gpu.txt](requirements_gpu.txt). `pip check` found no broken
  requirements. The initial install ran out of space in Windows' C: temporary
  location; a retry used task-local temporary/cache directories on D:. No user
  files or existing caches were deleted, and no system driver was installed.
- The new suite passed **24 tests**, including GPU stopping, refitting,
  validation, bounded inference, saved-model restoration and CPU restoration
  for all three model families. The CPU environment independently passed
  21 spectral tests and skipped the three CUDA-only cases.
- The combined v3, Next-session Up, original CNN and new spectral suite passed
  **147 tests**, with three CUDA-only skips. The separate v2 suite passed
  **56 tests**; Logistic Regression and HistGradientBoosting passed **2 tests**.
  Together these cover **208 distinct cases**, with the three GPU cases executed
  in the isolated CUDA suite. The first combined run had one existing failure:
  `test_backward_selection_retrains_each_candidate_and_scores_three_features`
  compares transient NumPy object addresses, which Python can reuse. It passed
  alone and on the complete rerun. No legacy source/test was changed. The initial
  Logistic Regression/HistGradientBoosting collection omitted their task import
  path; adding `src/task2` to `PYTHONPATH` produced the successful run.
- CI shared-package imports and compilation of **558 project Python files**
  passed under Python 3.11.9. Ignored virtual environments were excluded from
  source compilation. No static type-check pass is claimed; it is not configured.
- Real-data audits passed: KBANK **1,398 train + 341 validation** rows; ADVANC
  **1,406 train + 341 validation** rows. Exact original folds/labels, stock
  isolation, cutoff/label-bar/future invariance and baseline provenance passed.
- Ten real GPU smoke studies and ten new outer models completed: one trial,
  one fold, at most two epochs and one seed per study. Each result is partial,
  research success is unassessed and the historical test is unscored.
- Independent reconstruction verified all ten bundle SHA-256 checksums,
  implementation/configuration/audit fingerprints, fold row identities and
  labels. GPU predictions exactly matched saved scores; the largest CPU-restore
  difference was **1.1921e-7**, within the 1e-5 cross-device tolerance. Dataset
  file hashes remained unchanged after reconstruction.
- The largest configured wavelet input, width 16 and batch 128, completed a GPU
  training step for all three models. PyTorch peak allocated memory was
  956.19 MiB residual, 876.07 MiB Inception and 975.20 MiB Xception. The 24-shape
  runtime profile's maximum allocated peak was 1,208.54 MiB. These are PyTorch
  allocation measurements, not total GPU/process memory or guarantees for every
  concurrent workload.

## Measured reduction in training cost

The fresh CPU comparison uses the same CUDA-enabled PyTorch release executing
on CPU, the same max-width models, native tensor sizes and batch 64 as the GPU
profile. Each of the 24 shapes has one warm-up and two synchronized measured
steps. Models are synthetic and discarded; this measures training cost, not
predictive performance. No other training/test job was active during the fresh
CPU comparison.

| Assumed epochs per trial/refit | CPU serial training hours | GPU serial training hours | Reduction factor |
|---:|---:|---:|---:|
| 7 | 105.03 | 4.03 | 26.09x |
| 40 | 600.17 | 23.01 | 26.09x |

These scenarios project 4,000 trials plus 240 seeded outer models. They are
**not wall-clock completion estimates**: input construction, validation,
host-to-device batch transfers, reports and other overhead are excluded.
Stopping epochs, chosen width/batch/lookback, power/temperature and competing
workloads affect elapsed time. Individual measured step speedups range from
1.89x to 36.48x; the larger signed wavelet maps benefit most. The full campaign
has not established either elapsed time or >0.5 balanced accuracy.

Detailed ignored evidence is under `reports/cuda/smoke`: `input_audit.json`,
both stock comparison files, `runtime_profile.json`,
`cpu_runtime_comparison.json` and `bundle_reconstruction_check.json`.
Prior CPU evidence remains in [VERIFICATION.md](VERIFICATION.md) and
[SMOKE_REPORT.md](SMOKE_REPORT.md).

## References and why they informed setup

- [Official PyTorch previous-version instructions](https://pytorch.org/get-started/previous-versions/)
  list the PyTorch 2.13.0 CUDA 12.6 wheel command for Windows/Linux. This supports
  selecting a CUDA build of the same PyTorch release as the original CPU
  reference, rather than changing model framework or release unnecessarily.
- [NVIDIA CUDA minor-version compatibility](https://docs.nvidia.com/deploy/cuda-compatibility/minor-version-compatibility.html)
  documents the CUDA 12.x driver compatibility range and its limits. It motivated
  checking the existing driver first. Successful CUDA import and actual GPU
  operations provide the local compatibility evidence; a driver listing alone
  would not establish working execution.

No reference guarantees a speedup or financial prediction improvement. The
26.09x factor above comes from local synthetic training measurements.

Final independent Standards and Spec reviews found no remaining actionable
findings. Local documentation links, package whitespace checks and
`git diff --check` passed; final working-tree status retained the same four
untracked directories and no tracked-file edits.

No commit, push, merge, remote issue or external-service change occurred.
The next step is to approve a full or reduced training budget before running
further development-data studies.
