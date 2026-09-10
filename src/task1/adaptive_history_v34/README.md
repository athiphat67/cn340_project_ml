# Task 1 V3.4 adaptive history

V3.4 tests whether recent training windows or exponential time decay improve
the exact fold-specific V3 workflow. It freezes V3 data, features, estimator,
scenario, target transformation, folds, evaluation dates, seed, and threshold.
The policies are the original control, rolling 120/250/500 trading days, and
full-history exponential weights with half-lives of 120/250 trading days.

The history gate selects a policy inside each outer training fold using three
chronological inner folds. The corrected diagnostic reports target-symbol and
auxiliary-symbol in-sample scores separately and compares them with inner and
outer scores. It does not label their difference as a pure learning curve.

`PRICE_BASIS_AUDIT.md` verifies quote arithmetic and exact close overlap. It
records that the SETSMART archive lacks original publication timestamps and
corporate-action metadata, so retrospective adjustment validity remains
unproven. No SETSMART daily feature is added by V3.4.

```powershell
.venv\Scripts\python.exe -m src.task1.adaptive_history_v34.run --stage all
.venv\Scripts\python.exe -m src.task1.adaptive_history_v34.verify
```
