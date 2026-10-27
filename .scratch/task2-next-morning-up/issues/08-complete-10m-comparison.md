# 08: Complete the 10-minute comparison

**What to build:** Independently retune and validate all five model families for both stocks at 10 minutes after the verified 15-minute stage, extending the cumulative comparison.

**Blocked by:** 07 — Complete the 15-minute comparison.

**Status:** ready-for-agent

- [ ] Verify the preceding full stage is complete and restored before executing this stage.
- [ ] Build 10-minute inputs from the immutable M1 source, preserving labels, eligible dates, frozen splits and fixed trading-time horizons.
- [ ] Run fresh feature selection and all required tuning/training budgets for every stock/model combination without warm starts or promoted-only candidates.
- [ ] Verify training-only preprocessing, correct return weighting, eight purged development windows and family-specific thresholds/losses.
- [ ] Restore all bundles and extend the mean-balanced-accuracy-first report with separately labeled pooled metrics and baselines.
- [ ] Retain failed-stage diagnostics, reject output overwrite and keep historical-test scoring outside the campaign.
- [ ] Complete the authorized full stage with reproducibility and completion evidence.
