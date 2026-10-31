# 06: Smaller Tatane heads

**What to build:** Demonstrate sixteen- and thirty-two-unit dense heads at thirty minutes against the unchanged original control.

**Blocked by:** 05: Complete the original-CNN comparison.

**Status:** resolved

- [x] Demonstrate sixteen- and thirty-two-unit dense heads at thirty minutes against the unchanged original control.
- [x] Keep selected indicator inputs, training procedure, seeds and budgets consistent.
- [x] Report parameter counts, default/tuned decisions and all baseline comparisons.
- [x] Verify exact variant restoration and isolate the head-size change.

## Comments

Implemented in commit 333b93b and demonstrated for both stocks by campaign-boundary tests and the completed 100-combination real-source CUDA smoke, including both 16/32-unit variants at 30 minutes. The original 100-unit control, inputs, parameters, decisions and restored variants are explicit. The complete full-budget comparison and its audit are recorded separately in ticket 07.
