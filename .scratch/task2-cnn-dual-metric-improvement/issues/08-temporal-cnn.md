# 08: Temporal CNN

**What to build:** Demonstrate the bounded causal residual temporal family at thirty minutes with a matching-input linear comparator.

**Blocked by:** 07: Complete the smaller-head comparison.

**Status:** resolved

- [x] Demonstrate the bounded causal residual temporal family at thirty minutes with a matching-input linear comparator.
- [x] Use the specified fixed trading-minute history, bounded widths/depths and explicit missingness/session information.
- [x] Fit normalization only on earlier data and record actual candle support and dilation endpoints.
- [x] Preserve common outer identities and verify future invariance and restored decisions.

## Comments

Implemented in commit 333b93b; bounded campaign tests and the completed 100-combination real-source CUDA smoke demonstrated both stocks and all durations, including 30m. Focused future-invariance and support tests verify training-only normalization, ordered available history, missingness, actual candle-span runs and dilation/receptive-field endpoints. Restored temporal bundles and matching-input comparators passed. Full-budget performance is tracked by ticket 09.
