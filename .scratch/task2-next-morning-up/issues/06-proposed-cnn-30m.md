# 06: 30-minute Proposed CNN comparison

**What to build:** Deliver the Proposed CNN's intraday indicator/lookback pipeline with independently tuned 30-minute validation results and restored bundles for both stocks.

**Blocked by:** 01 — Audited after-close reference campaign.

**Status:** ready-for-agent

- [ ] Derive eight indicator families from intraday information available after the Prediction date's close, replacing the old daily-close-only input.
- [ ] Preserve baseline periods 3/5/10/20/40/60 as fixed 90/150/300/600/1,200/1,800-minute horizons and the one-channel 8×6 input structure.
- [ ] Apply training-only preprocessing, the agreed source coverage gate and missing-time rules without fabricating raw prices.
- [ ] Preserve the existing architecture, unweighted BCE, 0.5 threshold, epoch/patience caps and three-seed refits.
- [ ] Run 20 fresh tuning trials per outer fold per stock, using only inner validation for model decisions.
- [ ] Report eight-window metrics and baselines on the shared sample identities and verify saved-bundle restoration.
- [ ] Pass future/held-out-outcome mutation tests and complete the full-budget 30-minute run after campaign execution is authorized.
