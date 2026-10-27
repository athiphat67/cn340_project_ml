# 05: 30-minute Tatane CNN comparison

**What to build:** Deliver the intraday-adapted Tatane indicator-image pipeline from source data through independently tuned 30-minute predictions, validation reports and verified saved models.

**Blocked by:** 01 — Audited after-close reference campaign.

**Status:** ready-for-agent

- [ ] Compute 21 indicator families at baseline periods 6–26 using fixed 180–780-minute trading-time horizons and the agreed missing/coverage policy.
- [ ] Fit imputation, scaling and ANOVA/MI selection only on the current training prefix; select 225 nonconstant values into three identical 15×15 channels.
- [ ] Retain the existing Tatane architecture, unweighted BCE, 0.5 threshold, 100-epoch cap, patience 10 and seeds 42/43/44.
- [ ] Run 20 fresh tuning trials per outer fold for each stock, with inner-only epoch selection and fresh outer refits.
- [ ] Report eight-window metrics, appropriate baselines and the existing same-input Logistic Regression comparator on common sample identities.
- [ ] Verify future-data invariance, insufficient-coverage handling, image contracts and saved-model restoration through bounded campaign tests.
- [ ] Complete the full-budget 30-minute validation run after campaign execution is authorized; document that this is an intraday adaptation rather than an exact paper reproduction.
