# CNN implementation verification

Date: 2026-10-14. Python: 3.11.9. Runtime: existing PyTorch 2.13.0 CPU and
Optuna 4.9.0. No dependency installation or framework change was needed.

## Correctness checks

- Twelve CNN workflow tests passed, including both architectures, exact reference
  row coverage, stock/label-bar isolation, purged inner timing, fixed-threshold
  arithmetic, train-only normalization, outer-label isolation, deterministic
  repeats, stale-input checkpoint rejection, failed-study traces and per-stock
  report/ranking behavior.
- The combined v3, next-session and CNN suites passed: 126 tests.
- The separate v2 suite passed: 56 tests. The separate Logistic Regression and
  HistGradientBoosting suites passed: 2 tests. Total across the suites: 184.
- Existing small-fixture quantile warnings occurred in legacy tests; the suites
  completed successfully.
- Python syntax/compilation checks passed for project source, excluding nested
  local virtual environments. The shared dependency import check used by CI
  passed in the existing Python 3.11 environment.
- The real-input audit passed for 1,398 train plus 341 validation KBANK rows and
  1,406 train plus 341 validation ADVANC rows. Both 20/60-session representations
  preserve all those dates and all original outer-fold memberships.
- The original manifest's canonical row hashes verified. Exact Parquet byte
  hashes are separately recorded and checked before and after each run.
- All four real-input architecture/stock smoke runs passed and are labeled
  partial, with research success unassessed.
- Independent standards and spec code reviews initially found six issues. They
  were corrected and re-reviewed; both final reviews reported no remaining
  actionable findings. The reviews were read-only.

## Verification limits

- Repository-root test discovery encountered pre-existing import collisions
  between deployment copies and source modules, plus a legacy nested fixture
  plugin restriction. All actual test suites were run in compatible groups
  instead; no existing test setup or deployment source was changed.
- The literal local CI compile command traversed an ignored nested environment
  containing a PyTorch Python-3.12-only fixture. Project source compilation was
  rerun successfully with virtual environments excluded. A clean CI checkout
  does not include that local environment.
- Static type checking is not configured and neither mypy nor pyright is
  installed in the existing environment. No static-type-check pass is claimed.
- The dependency-install CI step was not repeated because requirements did not
  change; the existing-environment import check passed.
- The exposed historical test is not scored. Sigmoid scores are not claimed to
  be calibrated probabilities. Above-chance development performance is not a
  final generalization or deployment claim.

## Full development campaign

The full campaign completed on 2026-10-14. All four stock/architecture runs
completed eight original outer folds with 50 completed trials per fold:
1,600 completed trials, zero failed/pruned trials, and 96 fresh outer models
across seeds 42, 43 and 44. The original input hashes remained unchanged.

An independent reconstruction checked every original fold's dates, row counts,
targets and reported metrics, all 1,600 completed trial records, and current
configuration/source fingerprints. All 96 saved models were restored and their
three-seed averaged predictions matched the saved scores within 1e-7.

The residual family is selected for both stocks by the confirmed consistency
ranking. KBANK mean fold balanced accuracy is 0.50764, satisfying the user's
observed-above-0.5 criterion; ADVANC is 0.49466 and does not satisfy it. KBANK's
pooled prediction BA is 0.5054 with a 95% moving-block interval of approximately
[0.4719, 0.5391]. This interval includes 0.5 and concerns pooled predictions,
not the mean fold statistic. No statistically established edge is claimed.

The full figures, per-fold evidence, hashes and uncertainty scopes are in
[EXPERIMENT_REPORT.md](EXPERIMENT_REPORT.md). No original model was replaced,
and no historical test was scored.
