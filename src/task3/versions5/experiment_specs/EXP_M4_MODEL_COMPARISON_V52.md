# EXP_M4_MODEL_COMPARISON_V52 — Preregistration

- Milestone: `M4` (Phase 4, Model Comparison), revision `m4-model-v52`.
- Written before any M4 score exists. Plan of record: [12_M4_MODEL_PLAN.md](../12_M4_MODEL_PLAN.md).
- Machine-read values: [configs/phase4_v52.yaml](../configs/phase4_v52.yaml).
- Parent: `EXP_V52_M3_FEATURE_FREEZE` (F0_V52_SCALE_FREE + F1_MOMENTUM_REVERSAL, both symbols).
- Final test: `LOCKED_NOT_READ`.

## 1. Owner approval recorded before the run

| Item | Decision |
|---|---|
| Scope | Full mandatory scope: Track A (10 candidates) and Track B (3 candidates) |
| Optional `AX_ANN3` | `false` |
| Optional `BX_PATCHTST` | `false` |
| Framework | PyTorch for every neural procedure; scikit-learn, XGBoost, LightGBM and CatBoost for the rest |
| Dependencies | Installed into the project venv and pinned in `../../requirements_task3.txt` |
| Protocol amendment | [03_PROTOCOL.md §10](../03_PROTOCOL.md) added before the first fit |

Both optional switches were frozen to `false` before any M4 result existed, as the
plan requires. Enabling either one later is a new experiment, not this one.

## 2. Hypotheses

| ID | Hypothesis | Decided by |
|---|---|---|
| H1 | At least one fixed model procedure on the frozen 11-column input beats `B0_NO_CHANGE` on pooled price RMSE under all four gates, for at least one symbol | §5 finalist rule |
| H2 | A deeper dense network (`A09_ANN2`) reaches a lower pooled RMSE than the shallow one (`A08_ANN1`) | within-track comparison, report-only |
| H3 | Modelling zero moves separately (`A10_HURDLE`) lowers pooled price RMSE relative to `A08_ANN1` and `B0` | §5 gates plus a within-track comparison |
| H4 | Temporal structure (`B02_GRU`, `B03_TCN`) beats a flattened-history MLP given the same 20-session windows | §5 sequence gate against `B01_FLAT_MLP` |

H2, H3 and H4 are architecture comparisons, not controlled estimates of depth,
two-stage modelling or recurrence in isolation. Parameter counts and training
representation change alongside the architecture and this is disclosed, not corrected for.

## 3. Fixed inputs

| Contract | Value |
|---|---|
| Symbols | `KBANK`, `ADVANC`, fitted and selected independently |
| Target | `T3_LOG_RETURN`, price inverse `L_t * exp(r_hat)` |
| Features | 7 `F0_V52_SCALE_FREE` then 4 `F1_MOMENTUM_REVERSAL`, in that fixed order |
| Population | 1,119 eligible sessions; digest `b749fb45e24de3db37889ebc211e38876b7877012c1ea3440d60b643759f9477` |
| Folds | Frozen expanding folds; Track A trains on 378/564/749/934 rows |
| Track B endpoints | 359/545/730/915 supervised training endpoints; all 741 validation rows keep 20 sessions of context |
| Scoring rows | 741 per symbol per candidate; identical rows for every comparator |
| Primary metric | Pooled row-level price RMSE per symbol |
| Primary comparator | `B0_NO_CHANGE` |
| Cutoff | 15:59 inclusive, Asia/Bangkok |

## 4. Registered candidates and references

Track A: `A01_RIDGE`, `A02_DT`, `A03_ET`, `A04_RF`, `A05_XGB`, `A06_LGBM`,
`A07_CAT`, `A08_ANN1`, `A09_ANN2`, `A10_HURDLE`.
Track B: `B01_FLAT_MLP`, `B02_GRU`, `B03_TCN`.

References, which cannot be selected as finalists: `B0_NO_CHANGE`, `B1_TRAIN_MEAN`,
`B2_OLS_F0` (F0 only, unchanged 5.2 definition), and the two M3 anchors
`ANCHOR_A0_RIDGE` and `ANCHOR_A1_EXTRATREES`, reproduced on F0+F1 with their
original preprocessing and required to match the pinned M3 run within `1e-12`.

Every resolved hyperparameter lives in the config. Two settings the plan wrote
ambiguously are resolved there and repeated here so the resolution is preregistered:

- `max_features=1` for `A03_ET` and `A04_RF` is the float `1.0`, i.e. all 11 features,
  matching the frozen `A1_EXTRATREES` anchor. The integer 1 would be a different procedure.
- `A02_DT`'s "all features" is `max_features=null`.
- Both scalers use the population standard deviation (`ddof=0`).

## 5. Predeclared finalist rule

For each symbol, a candidate is eligible only if all four hold against `B0_NO_CHANGE`
on identical rows: pooled price RMSE strictly lower; strictly lower fold RMSE on at
least 3 of 4 folds; no fold RMSE degradation above 5%; pooled MAE degradation no
greater than 1%. `B02_GRU` and `B03_TCN` additionally need pooled RMSE strictly below
`B01_FLAT_MLP` to claim a sequence-architecture slot.

Among eligible candidates, take `r_min`, treat anything within `0.001 * r_min` as a
practical tie and break it by the predeclared simplicity order in the config. A second
finalist must be from a different family and satisfy `RMSE <= 1.01 * r_min`; the same
tie rule then applies to the remaining eligible candidates. At most two finalists per
symbol in total, across both tracks. No eligible candidate means no advancement to M5
and no post-result relaxation of any threshold.

## 6. Budget

144 fits per pass; two identical passes (primary and reproduction) for 288 fits total.
26 new procedure×symbol cells, bringing the disclosed cumulative total to 158 under the
convention used by the M3 report. The same-seed reproduction is a determinism check,
not independent evidence; seed sensitivity stays in M6.

## 7. What would invalidate the run

Any failed verification gate. The runner evaluates every gate, writes them all and
raises on any failure, so a `PASS` manifest means every gate actually ran. A gate
failure invalidates the comparison; it is never read as evidence against a candidate.

## 8. Deliverables

`predictions.parquet`, `metrics.json`, `comparisons.json`, `training_evidence.json`,
`support_failures.json`, `coverage.json`, `verification.json`,
`candidate_model_registry.json` and `run_manifest.json`, written to an immutable
`artifacts/task3/v5_2/<run-id>/` directory that is never overwritten, plus the
comparison report `13_M4_MODEL_COMPARISON_REPORT.md`.
