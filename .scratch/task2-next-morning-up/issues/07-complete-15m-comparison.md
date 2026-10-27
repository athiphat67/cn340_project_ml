# 07: Complete the 15-minute comparison

**What to build:** After all five 30-minute model results are complete, independently retune and validate all five families at 15 minutes and produce a cumulative two-duration comparison.

**Blocked by:** 03 — 30-minute MLP comparison; 04 — 30-minute HistGradientBoosting comparison; 05 — 30-minute Tatane CNN comparison; 06 — 30-minute Proposed CNN comparison.

**Status:** ready-for-agent

- [ ] Require successful, fully verified 30-minute results for both stocks and all five model families before beginning this full stage.
- [ ] Aggregate 15-minute candles from the same one-minute source while preserving exact target labels, eligible sample identities, split boundaries and evaluation dates.
- [ ] Verify numerically that indicator/return trading-time horizons match the 30-minute stage, including partial and missing candle boundaries.
- [ ] Redo each family's feature selection, tuning and fresh fitting using all required budgets, defaults and seed policies; do not transfer winners or weights.
- [ ] Verify restoration for every new fold bundle and report fold means, pooled metrics, baselines and per-stock rankings across completed durations.
- [ ] Keep full and smoke evidence distinct; failures stop later stages and never produce a successful completion marker.
- [ ] Execute the full stage only after campaign execution is authorized and record exclusions, hashes and stage status.
