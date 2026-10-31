# 03: Tatane CNN with dual-metric selection

**What to build:** Apply the complete chronological dual-metric procedure to Tatane at thirty minutes.

**Blocked by:** 02: Proposed CNN with dual-metric selection.

**Status:** resolved

- [x] Apply the complete chronological dual-metric procedure to Tatane at thirty minutes.
- [x] Fit indicator selection and normalization only on the corresponding earlier prefix; refit before the decision block.
- [x] Preserve the original head and input representation as controls.
- [x] Restore ensembles and decisions and verify matching-input baseline parity.

## Comments

Implemented in commit 333b93b. Verified by the 382-test suite/regression evidence and the real-source CUDA smoke: all 100 combinations restored successfully, with historical references and chronological partitions checked. Full-budget performance evidence is tracked by the later campaign tickets.
