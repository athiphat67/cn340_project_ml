# 07: Complete the smaller-head comparison

**What to build:** Complete both smaller-head variants for both stocks across all five durations in descending order.

**Blocked by:** 06: Smaller Tatane heads.

**Status:** resolved

- [x] Complete both smaller-head variants for both stocks across all five durations in descending order.
- [x] Use fresh tuning, unchanged labels and matching-input controls at every duration.
- [x] Retain unsuccessful candidates and report incremental differences from the original-head procedure.
- [x] Audit full fitting budgets, restored artifacts and all baseline margins.

## Comments

All 20 full-budget head comparisons completed in `noon_dual_20261031`. The independent `heads_stage_audit.json` passed: 160 fold bundles/caches, 3,200 complete neural trials, ground truth, chronological partitions, shared identities and recomputed baseline margins. `heads/COMPARISON.md` and CSV report all 20 deltas against the original 100-unit control, including parameter counts and pass states. KBANK tatane16 at 10m/1m and ADVANC tatane16 at 15m pass both descriptive gates. No historical-test scoring occurred.
