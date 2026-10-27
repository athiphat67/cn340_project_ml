# 02: 30-minute Logistic Regression comparison

**What to build:** Produce independently tuned, reproducible 30-minute Logistic Regression validation results and restorable models for both stocks, using the shared intraday tabular candidate pool.

**Blocked by:** 01 — Audited after-close reference campaign.

**Status:** ready-for-agent

- [ ] Adapt the shared fifteen-feature family to fixed trading-time horizons while preserving session opening-gap, opening-to-close and VWAP meanings.
- [ ] Enforce 80% scheduled-window source coverage, preserve missing time and use exact historical price boundaries; fit imputation only on training prefixes.
- [ ] Retune Standard/Quantile scaling and all six regularization values with training-safe greedy backward selection, independently per stock.
- [ ] Preserve weighted logistic loss, existing class weighting and fitted-training-score median threshold calibration.
- [ ] Evaluate eight expanding windows without allowing later outcomes to choose an earlier model's inputs or settings.
- [ ] Record fold and explicitly labeled pooled metrics; rank by mean balanced accuracy, then mean accuracy, then lower variation.
- [ ] Save and restore every fold model, verifying identical scores and recording bundle hashes and selected features.
- [ ] Verify held-out outcome mutation cannot alter fitted preprocessing or predictions; complete the required 30-minute validation run after campaign execution is authorized.
