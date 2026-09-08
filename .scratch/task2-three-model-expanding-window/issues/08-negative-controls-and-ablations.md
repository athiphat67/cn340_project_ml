# 08: Add model-level leakage controls and intraday ablations

**What to build:** Extend the leakage audit through the model-evaluation seam with shuffled-target and one-day-shift controls, plus ablations that remove the strongest open-to-cutoff return and then both intraday features. Record the evidence for every symbol/model without changing the frozen primary comparison specifications.

**Blocked by:** 05: Evaluate and refit the MLP with three expanding folds; 06: Add Logistic Regression as a complete comparison candidate; 07: Add HistGradientBoosting as a complete comparison candidate.

**Status:** resolved

- [x] Every symbol/model can run a reproducibly seeded shuffled-target control through the chronological evaluation seam.
- [x] Every symbol/model can run both positive and negative one-day target-shift controls without misaligning feature dates internally.
- [x] Control results are clearly marked as audit evidence and cannot enter feature selection, Optuna decisions, threshold selection, model ranking, or final bundles.
- [x] An ablation removes only the open-to-cutoff return while retaining the frozen primary model parameters and remaining selected features where applicable.
- [x] A second ablation removes both agreed intraday features and records any resulting unavailable-feature or minimum-feature condition explicitly.
- [x] Ablation outputs report the same fold-level primary metrics and chronology needed to compare them with the frozen primary run.
- [x] The audit report distinguishes structural pass/fail gates from diagnostic performance controls.
- [x] A deliberately leaked fixture is detected, while valid synthetic fixtures exhibit chance-like negative-control behavior within a stated tolerance.

## Answer

Generated shuffled, non-circular prior/future-day, and both intraday-feature ablation records for every symbol/model. Shuffled and future controls are near chance; the report explains prior-label predictability from lagged r1.
