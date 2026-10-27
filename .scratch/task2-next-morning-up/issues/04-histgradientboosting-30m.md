# 04: 30-minute HistGradientBoosting comparison

**What to build:** Add independently selected and tuned 30-minute HistGradientBoosting predictions, validation results and verified bundles for both stocks.

**Blocked by:** 02 — 30-minute Logistic Regression comparison.

**Status:** ready-for-agent

- [ ] Use the common fifteen-feature intraday pool with independent training-safe feature selection and imputation.
- [ ] Run 50 fresh tuning trials total per stock using the existing parameter search space.
- [ ] Preserve weighted binary log loss, existing CPU estimator behavior and seed policy; re-anchor morning-return weights on each training prefix.
- [ ] Preserve inner-validation threshold selection and eight purged expanding outer windows without tuning on test outcomes.
- [ ] Produce fold/pooled metrics, appropriate baselines and reproducibility records on the shared sample identities.
- [ ] Save and restore every fold model and record its hash and prediction verification.
- [ ] Pass campaign-boundary tests and complete the required 30-minute validation run after campaign execution is authorized.
