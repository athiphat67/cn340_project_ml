# 05: Complete the original-CNN comparison

**What to build:** Complete full-budget original Tatane and Proposed comparisons for both stocks at thirty, fifteen, ten, five and one minute in order.

**Blocked by:** 03: Tatane CNN with dual-metric selection, 04: Paired uncertainty and stability reports.

**Status:** resolved

- [x] Complete full-budget original Tatane and Proposed comparisons for both stocks at thirty, fifteen, ten, five and one minute in order.
- [x] Retune independently at every duration with eight outer windows, twenty trials per neural case and three final seeds.
- [x] Keep frozen references and refreshed baselines; do not skip poor-performing candidates.
- [x] Verify source/configuration fingerprints, all restored bundles, result completeness and both score margins.

## Comments

### Execution update - 31 October 2026

The first full run was interrupted after seven complete records, with no live process or terminal exception on inspection. Its results are preserved under `noon_dual_20261030`. The unchanged full-budget campaign restarted in the fresh ignored `noon_dual_20261031` folder. At that restart this ticket remained claimed pending full-stage completion.

### Full-stage verification

All 20 original-CNN comparisons completed in `noon_dual_20261031`. The independent `original_stage_audit.json` passed: 160 fold bundles and 160 training caches verified, 3,200 completed neural trials, exact source-derived labels/next-session dates, common identities, chronological partitions and independently recomputed baseline margins. Recorded restoration error was zero. KBANK Tatane at 15/1 minutes and ADVANC Proposed at 15 minutes pass both descriptive gates; their conditional 95% margin intervals include zero. No historical-test scoring occurred.
