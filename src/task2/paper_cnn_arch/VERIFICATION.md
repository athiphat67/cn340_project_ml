# Implementation verification

Verified 2026-10-15, Asia/Bangkok. Scope: the three isolated CNN pipelines,
GPU-capable comparison runner, tests, specification and bounded GPU smoke
checks. No full tuning campaign or production refit was started.

## Changes and source boundaries

All executable additions are in this package:

- `features.py`: causal indicator calculations and numeric spectral filters.
- `data.py`: original reference membership, aligned targets, cutoff histories,
  available-direction baseline and mutation/purge checks.
- `preprocessing.py`: train-only median imputation, standardization and ANOVA/MI
  selection, with a serializable restoration state.
- `models.py`: the three convolution layouts and binary heads.
- `training.py`: bounded FP32 CPU/CUDA fitting, finite loss/gradient checks,
  inner stopping and fresh fixed-epoch outer refits.
- `comparison.py`, `evaluation.py`, `reporting.py`: nested tuning, matched-family
  baselines, paired date-block uncertainty, provenance and small summaries.
- `predict.py`: saved preprocessing and weight restoration for trusted local
  development-fold bundles.
- `config.py`, `config_three_cnn.yaml`, `run_comparison.py`, `__init__.py`:
  explicit modes, fixed protocol/budgets and fresh output locations.
- `tests/test_paper_cnn_workflow.py`: behavioral correctness and device tests.
- `README.md`, this record and `GPU_SMOKE_REPORT.md`: usage and actual evidence.

The new [experiment specification](../../../docs/research/three-cnn-experiment-spec.md)
records paper-specific assumptions, formulas, native-input differences and
interpretation boundaries. Existing files outside this package were not
edited. In particular, shared requirements, raw/split datasets, previous
experiments and deployment rules were preserved.

## Checks executed

1. Initial package suite: **15 passed**. This included actual CPU and CUDA
   fitting/restoration for each architecture.
2. Expanded combined suite for `paper_cnn_arch`, `v3_arch`, `next_day_arch`,
   `cnn_arch` and `spectral_v2_arch`: **169 passed**,174 warnings,104.90seconds.
   The warnings came from existing small-sample QuantileTransformer fixtures
   reducing their requested quantile count. No test was skipped in the CUDA
   environment. The first combined collection encountered a duplicate test
   filename; the new test was renamed, then the combined run passed. No old
   test or source was changed to fix collection.
3. Final focused suite after strengthening the full-campaign budget guard:
   **19 passed in14.67seconds**. It includes three integration tests that
   invert outer evaluation truths while verifying unchanged tuning parameters,
   epochs, selected feature names, fitted preprocessing and predictions.
4. Shared CI imports passed in Python3.11.9: joblib, matplotlib, numpy, pandas,
   sklearn, yaml and dotenv. In-memory syntax compilation passed for **571
   source files**, excluding virtual environments/caches and without writing
   bytecode. This matches CI syntax coverage without polluting the workspace.
5. Two bounded six-combination real-data CUDA smoke runs completed. The final
   run verifies the finished source, finite gradients/losses, restored weights,
   date memberships, future/cutoff invariance and unchanged source-data hashes.
   Full details are in [GPU_SMOKE_REPORT.md](GPU_SMOKE_REPORT.md).
6. Maximum configured input/batch checks completed on CUDA, including the
   longer Jia input; largest measured PyTorch allocation was89.48MiB.
7. Existing `.gitignore` rules were checked: generated manifests, detailed JSON
   predictions and bundles stay ignored. No ignore exception or forced add was
   introduced. `git diff --check` passed; new-file whitespace and local Markdown
   links were also checked before final reporting.

Representative commands, run from the repository root:

```powershell
$env:PYTHONPATH = "$PWD\src\task2"
$gpuPython = "$PWD\src\task2\spectral_v2_arch\.venv\gpu\Scripts\python.exe"
& $gpuPython -B -m pytest src/task2/paper_cnn_arch/tests src/task2/v3_arch/tests src/task2/next_day_arch/tests src/task2/cnn_arch/tests src/task2/spectral_v2_arch/tests -q -p no:cacheprovider
& $gpuPython -B -m paper_cnn_arch.run_comparison --smoke --run-name implementation-smoke-v2
```

The recorded run name already exists; choose a fresh name to repeat a run.

## Limitations and unrun work

- Full960-trial tuning,144 seeded outer fits and full baseline comparisons
  were not run. Smoke scores cannot demonstrate an above-random edge.
- These are adaptations, with explicitly chosen missing paper details;
  different inputs prevent an architecture-only interpretation.
- The existing canonical label-close contract was reused. Agreement with an
  independently acquired official exchange feed was not newly verified.
- Historical MT5 volume/provenance limitations remain; the Tatane candidate
  uses the supplied cutoff-visible volumes without silently correcting them.
- Development outcomes have previously been examined. Uncorrected descriptive
  bootstrap intervals do not provide fresh confirmation or correct adaptive
  model selection/multiple comparisons. Block-length sensitivity and fresh
  forward confirmation remain follow-up work.
- Automatic campaign resume and production/full-history bundles are not
  implemented. Failed/interrupted runs preserve completed local records, and
  fresh run names prevent overwrite.
- No dependency installation/clean-environment rebuild was needed or run:
  requirements are unchanged and existing runtime imports were verified.
- No unrelated v2/task1/task3 model suites or external-service checks were run;
  their source was not touched. No commit, push, merge, PR or remote mutation
  occurred.

Next step, after separate approval: invoke the full GPU campaign described in
the README. Passing implementation verification does not itself authorize that
run or any trading action.
