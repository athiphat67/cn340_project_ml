# 04: Paired uncertainty and stability reports

**What to build:** Save aligned scores and decisions for candidate and refreshed baselines.

**Blocked by:** 02: Proposed CNN with dual-metric selection.

**Status:** resolved

- [x] Save aligned scores and decisions for candidate and refreshed baselines.
- [x] Report equal-window means, pooled metrics separately, binding baseline margins and per-window dual-pass counts.
- [x] Compute conditional paired moving-block intervals with the specified budget, seed and block-length sensitivity.
- [x] Recompute baseline maxima per metric in each replicate and disclose degenerate or unpaired comparisons.
- [x] Test known arithmetic and preserve outer-window/date alignment.

## Comments

Implemented in commit 333b93b. Verified by the 382-test suite/regression evidence and the real-source CUDA smoke: all 100 combinations restored successfully, with historical references and chronological partitions checked. Full-budget performance evidence is tracked by the later campaign tickets.
