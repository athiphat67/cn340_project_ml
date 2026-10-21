# Signed spectral implementation verification

Date: 2026-10-14. Scope: implement the separate experiment, verify correctness,
run smoke studies and profile CPU cost. The full 4,000-trial campaign remains
unrun and requires separate approval.

## Executed checks

- The new workflow suite passed: 20 tests, including all three representations,
  three model families at native sizes, sign retention, FFT/direct CWT agreement,
  exact memberships/folds, stock/label/future isolation, outer-truth mutation,
  inner-only selection, saved-model restoration, changed input/bundle rejection,
  failure traces, report contents and full-budget runtime projection.
- The combined v3, Next-session Up, original CNN and new spectral suites passed:
  146 tests. The separate v2 suite passed 56 tests; Logistic Regression and
  HistGradientBoosting passed 2. Total distinct cases: **204 passed**.
- The 20 new tests also passed independently in a newly created Python 3.11.9
  environment installed from the new task requirements, without system-site
  packages. The first installation encountered a network timeout; retrying
  completed successfully. Its `pip check` reported no broken requirements.
- The existing environment uses PyTorch 2.13.0 CPU and Optuna 4.9.0. The clean
  dependency check resolved PyTorch 2.14.1 and Optuna 4.9.0 within declared
  bounds. Real-data smoke/profile evidence uses the existing environment, keeping
  the previous reference's training runtime. Both environments installed the
  pinned PyWavelets 1.9.0 distribution. The inspected wheel's module version
  string says 1.8.0; the CWT precision signature and numerical backend agreement
  were checked, and both version identifiers are recorded.
- Real-input audit passed for KBANK's 1,398 train + 341 validation rows and
  ADVANC's 1,406 train + 341 validation rows. Every original row has both
  20/60-session inputs for every new representation; all original outer folds
  and label-availability boundaries are preserved.
- The audit checked exact original file/row hashes, original baseline provenance,
  own-stock isolation, label-bar invariance, future-row invariance, a meaningful
  pre-cutoff mutation and direct/FFT wavelet numerical agreement. Original
  dataset byte hashes remained unchanged.
- Ten real-data smoke studies completed, with one trial/fold and one seeded
  outer model each: six representation studies and four architecture studies.
  All are partial, with research success unassessed and no historical-test
  scoring. The original reference's full-budget inner scores selected return
  power in these smoke folds; this is not a fair full-budget representation
  result. Two-channel native-map models are additionally exercised by the tests.
- An independent reconstruction restored all ten real-input smoke bundles,
  verified their SHA-256 checksums, exact fold labels and row identities, current
  implementation fingerprints and matching audit receipts. Recomputed averaged
  scores matched saved predictions within **1e-7**. Original input hashes were
  verified again after reconstruction.
- CPU profiling covers all three model families, all four input types including
  the reference, and both lookbacks at the largest declared width. These
  synthetic timing models are discarded and provide no accuracy evidence.
  Profiling was repeated after the correctness suites finished to avoid their
  resource contention. The measured serial cost scenarios are in
  [SMOKE_REPORT.md](SMOKE_REPORT.md).
- Shared imports represented in CI passed under Python 3.11. Project-source
  compilation passed with ignored virtual environments excluded. Local links,
  newline/trailing-whitespace checks, untracked-file whitespace checks and
  `git diff --check` passed.

## Review

The implement skill's independent reviews were performed against initial HEAD
`77296e39a0ddf0e43ed6b476ad77388a4f081c4c`, restricted to the new untracked
spectral package. Standards review found a duplicated sampler; it now reuses the
existing helper. Spec review found missing bundle integrity checks and missing
reference/uncertainty output; checksums and report tables were added with
regression coverage. Both re-reviews found no remaining actionable findings.
The two-stock report table layout was also corrected and its targeted regression
passed. Final real-input audit/smoke and reconstruction were rerun after that
formatting change to match the final implementation fingerprint.

A possible duplicated inner-training loop remains a non-blocking maintainability
observation. The existing trainer constructs only the original models, while
the new one accepts the new architectures and records executed epoch timing.
Shared loss, fixed-epoch refitting, parameter sampling, normalization, metrics,
targets and folds are reused. A broader shared-trainer refactor was not included
in this approved scope.

## Limits and follow-up

- Legacy v3 tests rely on unqualified `conftest` imports and an external task
  import path; importlib-mode collection is unsuitable for them. The combined
  successful run supplied `src/task2` on `PYTHONPATH` and used ordinary imports.
  The new tests have a package namespace so their fixtures do not shadow legacy
  fixtures. Legacy v2 requires its own test root. No existing test configuration
  or deployment source was edited.
- Literal repository compilation can traverse an ignored nested environment
  containing Python-3.12-only library fixtures. Source compilation excluded
  those local environments; a clean checkout does not contain them.
- Static type checking is not configured and mypy/pyright are unavailable in
  the existing environment. No static type-check pass is claimed.
- Tensor byte counts describe input storage and profiling batch allocation,
  not total process peak memory. CPU cost scenarios use seven/forty assumed
  epochs, max-width measured steps and expensive representation choices. They
  omit validation/preparation and are not wall-clock completion guarantees.
- The fixed wavelet zero-extension edges remain a representation limitation.
  Corporate-action handling is inherited from existing input provenance; this
  experiment does not rebuild or alter raw/split data.
- Smoke results cannot establish >0.5 research success, a statistically reliable
  improvement or deployment eligibility. The exposed historical test is never
  used for selection. Repeated development comparisons still require unseen
  forward confirmation for a generalization claim.

Only the new package, its configuration/dependency declarations, tests and
documentation were added. The previous experiment and original data are
unchanged. No commit, push, merge, remote issue or service change occurred.
The next step is to review the verified CPU costs and approve a full or reduced
campaign budget before further development-data training.
