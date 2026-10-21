# Three-CNN GPU smoke verification

Verified 2026-10-15, Asia/Bangkok. This is bounded implementation verification,
not a full accuracy campaign. Each stock/model combination received one inner
trial, one outer fold, at most two training epochs and one refit seed42.

Environment: Python3.11.9, PyTorch2.13.0+cu126, CUDA build12.6, NVIDIA GeForce
RTX3060 Laptop GPU6GiB, driver566.07. Existing installation reused unchanged.
Training and prediction ran on CUDA in FP32, one model at a time.

## Completed checks

| Stock | Pipeline | Smoke input | Parameters | Saved prediction restoration |
|---|---|---|---:|---|
| KBANK | Jia | 1x16x35 | 28,737 | Exact, maximum difference0 |
| KBANK | Tatane | 3x15x15 | 60,538 | Exact, maximum difference0 |
| KBANK | Proposed | 1x8x6 | 7,297 | Exact, maximum difference0 |
| ADVANC | Jia | 1x16x35 | 28,737 | Exact, maximum difference0 |
| ADVANC | Tatane | 3x15x15 | 60,538 | Exact, maximum difference0 |
| ADVANC | Proposed | 1x8x6 | 7,297 | Exact, maximum difference0 |

- All six inner studies and six fresh outer refits completed. Losses and
  gradient norms were finite. Outer predictions were reconstructed from
  saved preprocessing and CPU-stored weight tensors loaded onto CUDA.
- KBANK has1,739 eligible development rows; ADVANC has1,747. Their full
  date-identity hashes match the existing CNN evidence. The first evaluated
  fold's dates and labels match for all three pipelines.
- Changing the current label bar and every future session left current input
  arrays and the available previous-direction baseline unchanged. Both Jia
  context lengths were included in the mutation check.
- Original train/validation/test byte hashes were rechecked after training.
  No historical-test predictions or test metrics were produced.
- All six results retain `complete: false`; the manifest records
  `execution_finished: true`, `test_scored: false` and final hash verification.

## Largest configured input check

A separate synthetic64-example batch trained for one epoch per architecture,
including the60-session Jia input. This checks memory capacity and finite
optimization, not predictive quality or full-campaign wall time.

| Pipeline | Input | Batch | Parameters | Peak PyTorch allocated MiB |
|---|---|---:|---:|---:|
| Jia | 1x16x135 | 64 | 64,577 | 89.48 |
| Tatane | 3x15x15 | 64 | 60,538 | 21.20 |
| Proposed | 1x8x6 | 64 | 7,297 | 16.88 |

Allocation excludes driver/context memory and other applications. These
measurements establish successful execution of these cases, not a memory
guarantee for arbitrary concurrent workloads.

## Evidence and interpretation

Detailed local records are under
[implementation-smoke-v2](reports/cuda/implementation-smoke-v2/manifest.json),
with the generated [summary](reports/cuda/implementation-smoke-v2/SUMMARY.md)
and [capacity profile](reports/cuda/implementation-smoke-v2/gpu_capacity_profile.json).
Weights live in the corresponding ignored `artifacts/cuda/implementation-smoke-v2`
directory. An earlier smoke run remains preserved; v2 verifies the final
training/gradient-check implementation.

Five of six smoke predictions were single-class. That diagnostic is recorded,
not hidden, but a one-trial/two-epoch run does not establish final model quality.
No winner, significant edge, calibrated probability or deployment approval is
claimed. The960-trial/144-refit full campaign has not been run.
