# 09: Run the real-data comparison and select winners

**What to build:** Execute the approved structural audit, selection studies, 50-trial tuning studies, three-fold expanding evaluations, negative controls, ablations, and final 85% refits on the real KBANK and ADVANC development data. Publish model-specific evidence and one combined comparison that selects a winner independently for each symbol.

**Blocked by:** 08: Add model-level leakage controls and intraday ablations.

**Status:** resolved

- [x] Structural leakage gates pass on the real raw bars before any score is accepted; a failure stops the run and is reported instead of bypassed.
- [x] Six selection records and six completed 50-trial Optuna studies exist, one for every symbol/model pair.
- [x] All 18 primary outer-fold evaluations complete with the agreed chronology and full metric and confusion metadata.
- [x] All required shuffled, shifted-target, and intraday-feature ablation evidence is generated and linked to the corresponding primary specification.
- [x] Six final local bundles are trained on the 85% development history and can be restored successfully.
- [x] The combined report ranks models separately for KBANK and ADVANC by mean outer-fold balanced accuracy, then lower fold standard deviation, then model simplicity.
- [x] Accuracy, balanced accuracy, F1-Up, confusion matrices, fold dates, row counts, thresholds, selected features, hyperparameters, seeds, and configuration identities are reviewable.
- [x] Selector and tuning scores are labeled as model-selection evidence rather than generalization estimates.
- [x] The final 15% test period is absent from all modeling, ranking, control, ablation, and reported metric inputs.
- [x] Generated experiment records and bundles follow repository artifact and immutability conventions.

## Answer

Completed the real-data audit and all six model candidates. The combined report selects MLP for KBANK and Logistic Regression for ADVANC without evaluating the reserved final test.
