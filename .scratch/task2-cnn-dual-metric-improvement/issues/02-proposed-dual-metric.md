# 02: Proposed CNN with dual-metric selection

**What to build:** Demonstrate the complete Proposed comparison at thirty minutes with bounded fitting for both stocks.

**Blocked by:** 01: Isolated reference campaign.

**Status:** resolved

- [x] Demonstrate the complete Proposed comparison at thirty minutes with bounded fitting for both stocks.
- [x] Separate purged fitting, selection, refitting and decision blocks; reject unresolved outcomes and invalid class partitions.
- [x] Select trials and epochs using both margins; select the final threshold for the exact frozen seed ensemble.
- [x] Give Logistic Regression comparable tuning and decision opportunities; retain default-threshold controls and infeasible results.
- [x] Verify held-out-label invariance and restored predictions through the campaign boundary.

## Comments

Implemented in commit 333b93b. Verified by the 382-test suite/regression evidence and the real-source CUDA smoke: all 100 combinations restored successfully, with historical references and chronological partitions checked. Full-budget performance evidence is tracked by the later campaign tickets.
