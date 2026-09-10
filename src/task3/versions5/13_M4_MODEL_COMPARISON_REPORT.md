# Task 3 v5.2 — M4 Model Comparison Report

- Status: `AWAITING_OWNER_ACCEPTANCE`. Report date `2026-09-10`.
- Preregistration: [EXP_M4_MODEL_COMPARISON_V52.md](experiment_specs/EXP_M4_MODEL_COMPARISON_V52.md);
  plan [12_M4_MODEL_PLAN.md](12_M4_MODEL_PLAN.md); rule [03_PROTOCOL.md §10](03_PROTOCOL.md).
- Runs: primary `m4-model-run-a-20260910`, replicate `m4-model-run-b-20260910`. Both `PASS`.
- Final test: `LOCKED_NOT_READ` and not read by this work.

## 1. Headline

**No candidate qualifies as a finalist, for either symbol.** All 13 registered
procedures fail the predeclared eligibility rule, and every one of them fails on the
same gate: pooled price MAE may degrade by at most 1% against `B0_NO_CHANGE`, and the
smallest degradation any candidate achieved is **+5.00%**.

This is not a near miss on a close call. It is a structural property of the target,
explained in §4, and it applies to the models that clearly *improve* the primary metric
as much as to the ones that do not.

Under the rule as written, M4 does not advance to M5. The rule is not relaxed here.
What to do about it is §7, and it is the owner's decision, not this report's.

## 2. What ran

Full mandatory scope, both optional switches frozen `false` before any result.

| Track | Candidates |
|---|---|
| A — frozen 11-column daily vector | `A01_RIDGE`, `A02_DT`, `A03_ET`, `A04_RF`, `A05_XGB`, `A06_LGBM`, `A07_CAT`, `A08_ANN1`, `A09_ANN2`, `A10_HURDLE` |
| B — 20 eligible-session windows of the same 11 features | `B01_FLAT_MLP`, `B02_GRU`, `B03_TCN` |
| References, not selectable | `B0_NO_CHANGE`, `B1_TRAIN_MEAN`, `B2_OLS_F0`, `ANCHOR_A0_RIDGE`, `ANCHOR_A1_EXTRATREES` |

741 scoring rows per symbol per procedure, 36 cells, 144 fits per pass, two passes.
Wall time 209 s and 199 s. Environment: Python 3.11.15, torch 2.14.0, xgboost 3.2.0,
lightgbm 4.7.0, catboost 1.2.10, scikit-learn 1.9.0, single-threaded CPU.

## 3. Results

Pooled out-of-fold price RMSE in baht, against `B0_NO_CHANGE` on identical rows.
`G4` is the pooled-MAE gate; `→` marks the reason a candidate is ineligible.

### KBANK — B0 RMSE 0.493206, B0 MAE 0.340760

| Procedure | RMSE | vs B0 | MAE | Fold wins | Worst fold | MAE degradation | Verdict |
|---|---:|---:|---:|---:|---:|---:|---|
| `A03_ET` | 0.488189 | +1.02% | 0.36690 | 3/4 | +2.4% | +7.67% | → G4 |
| `A01_RIDGE` | 0.490863 | +0.48% | 0.36590 | 2/4 | +2.5% | +7.38% | → G2, G4 |
| `A07_CAT` | 0.491148 | +0.42% | 0.36350 | 2/4 | +3.8% | +6.67% | → G2, G4 |
| `A04_RF` | 0.492013 | +0.24% | 0.37140 | 2/4 | +4.1% | +8.99% | → G2, G4 |
| `A05_XGB` | 0.496755 | −0.72% | 0.36815 | 2/4 | +4.9% | +8.04% | → G1, G2, G4 |
| `A02_DT` | 0.501732 | −1.73% | 0.36847 | 1/4 | +5.5% | +8.13% | → G1, G2, G3, G4 |
| `A06_LGBM` | 0.509728 | −3.35% | 0.38497 | 2/4 | +11.1% | +12.98% | → G1, G2, G3, G4 |
| `A08_ANN1` | 0.525926 | −6.63% | 0.39783 | 1/4 | +20.5% | +16.75% | → all |
| `A10_HURDLE` | 0.532305 | −7.93% | 0.40557 | 1/4 | +16.5% | +19.02% | → all |
| `B01_FLAT_MLP` | 0.583236 | −18.25% | 0.44759 | 0/4 | +22.6% | +31.35% | → all |
| `B02_GRU` | 0.609303 | −23.54% | 0.46400 | 0/4 | +28.4% | +36.17% | → all + G5 |
| `A09_ANN2` | 0.613184 | −24.33% | 0.46807 | 0/4 | +27.5% | +37.36% | → all |
| `B03_TCN` | 0.761142 | −54.33% | 0.60178 | 0/4 | +65.7% | +76.60% | → all + G5 |

### ADVANC — B0 RMSE 1.029589, B0 MAE 0.717949

| Procedure | RMSE | vs B0 | MAE | Fold wins | Worst fold | MAE degradation | Verdict |
|---|---:|---:|---:|---:|---:|---:|---|
| `A01_RIDGE` | 1.008408 | +2.06% | 0.76047 | 4/4 | −0.0% | +5.92% | → G4 only |
| `A03_ET` | 1.012439 | +1.67% | 0.76329 | 3/4 | +1.2% | +6.31% | → G4 only |
| `A07_CAT` | 1.015338 | +1.38% | 0.75385 | 3/4 | +1.1% | +5.00% | → G4 only |
| `A05_XGB` | 1.016721 | +1.25% | 0.76176 | 3/4 | +3.8% | +6.10% | → G4 only |
| `A06_LGBM` | 1.029960 | −0.04% | 0.77702 | 3/4 | +0.4% | +8.23% | → G1, G4 |
| `A04_RF` | 1.032716 | −0.30% | 0.76992 | 3/4 | +2.6% | +7.24% | → G1, G4 |
| `A02_DT` | 1.052789 | −2.25% | 0.77417 | 1/4 | +3.8% | +7.83% | → G1, G2, G4 |
| `A10_HURDLE` | 1.093741 | −6.23% | 0.81442 | 0/4 | +7.0% | +13.44% | → all |
| `A08_ANN1` | 1.108278 | −7.64% | 0.83592 | 0/4 | +10.5% | +16.43% | → all |
| `B01_FLAT_MLP` | 1.236618 | −20.11% | 0.94041 | 0/4 | +30.7% | +30.99% | → all |
| `B02_GRU` | 1.308084 | −27.05% | 0.99410 | 0/4 | +32.8% | +38.46% | → all + G5 |
| `A09_ANN2` | 1.328740 | −29.06% | 1.00281 | 0/4 | +47.6% | +39.68% | → all |
| `B03_TCN` | 1.682285 | −63.39% | 1.24610 | 0/4 | +80.4% | +73.56% | → all + G5 |

Fold RMSE for the four ADVANC procedures that clear G1–G3:

| Procedure | F1 | F2 | F3 | F4 |
|---|---:|---:|---:|---:|
| `B0_NO_CHANGE` | 0.7222 | 0.8574 | 1.0942 | 1.3376 |
| `A01_RIDGE` | 0.7219 | 0.8305 | 1.0689 | 1.3103 |
| `A03_ET` | 0.7310 | 0.8320 | 1.0701 | 1.3157 |
| `A07_CAT` | 0.7300 | 0.8271 | 1.0940 | 1.3086 |

`A01_RIDGE` on ADVANC beats `B0` in all four folds with no fold degradation at all, and
is still ineligible.

## 4. Why the MAE gate binds

`B0` predicts the cutoff price. On this population that prediction is not merely good on
typical days, it is **exactly right** on a large share of them:

| Symbol | Rows | Days where the official close equals the cutoff price | Median absolute gap |
|---|---:|---:|---:|
| KBANK | 741 | 43.2% | 0.50 |
| ADVANC | 741 | 39.3% | 1.00 |

`B0`'s absolute error on those ~40% of days is zero. Any continuous predictor moves off
the cutoff price and books a positive absolute error there, and no amount of skill
recovers it. Decomposing MAE for the leading procedure on each symbol:

| Symbol / procedure | MAE on zero-gap days | `B0` | MAE on moving days | `B0` |
|---|---:|---:|---:|---:|
| KBANK / `A03_ET` | 0.1099 | 0.0000 | 0.5622 | 0.5998 |
| ADVANC / `A01_RIDGE` | 0.2571 | 0.0000 | 1.0860 | 1.1822 |

The models genuinely win the moving days — 6.3% better MAE for KBANK `A03_ET`, 8.1% for
ADVANC `A01_RIDGE` — and lose the whole gain and more on the days that never moved.
Squared error weights the large moving-day errors heavily, so RMSE improves while MAE
degrades. A 1% MAE tolerance is therefore not a quality bar that these models narrowly
missed; on a target with a ~40% exact-zero mass, no continuous predictor can meet it.

This is the same mechanism recorded earlier in the project: the zero-gap third is a
variance problem, and the gain lives on the moving days.

## 5. The four registered hypotheses

| ID | Hypothesis | Answer |
|---|---|---|
| H1 | Some procedure passes all four B0 gates | **No**, for both symbols. Four ADVANC procedures pass G1–G3; none passes G4 |
| H2 | `A09_ANN2` beats `A08_ANN1` | **No.** Worse on both symbols, and by a wide margin (KBANK 0.6132 vs 0.5259, ADVANC 1.3287 vs 1.1083) |
| H3 | `A10_HURDLE` beats `A08_ANN1` and `B0` | **Mixed and never against B0.** Better than `A08_ANN1` on ADVANC (1.0937 vs 1.1083), worse on KBANK (0.5323 vs 0.5259); loses to `B0` on both |
| H4 | `B02_GRU`/`B03_TCN` beat `B01_FLAT_MLP` on matched windows | **No.** Both sequence models are worse than the flattened-history MLP on both symbols, so no sequence-architecture slot is earned |

The Hurdle preflight passed in every cell — both classes present, 245 to 580 moving
training rows against a required 32 — so its result is a real outcome, not a support
failure. Its mean predicted move probability on KBANK fold 1 was 0.564.

A separate observation worth carrying forward: the ordering is monotone in how much
freedom a procedure has. Ridge and the shallow tree ensembles sit at the top, the fixed
300-epoch neural procedures sit at the bottom, and the sequence models sit below the
flattened MLP that sees the same 20 sessions. 29 of the 40 neural fits were still
reducing training loss at the final epoch and are labelled budget-limited; that is the
declared fixed budget behaving as declared, and the budget was not extended after seeing
these scores.

## 6. Verification

Every gate in both runs passed; the runner raises on any failure, so `PASS` means each
gate actually ran.

- Both M3 anchors reproduce the pinned `m3-feature-run-a-20260910` predictions with a
  maximum absolute difference of **0.0** across all 1,482 rows each, well inside the
  1e-12 tolerance.
- 1,119 finite feature rows per symbol, columns exactly the 7 F0 then 4 F1 names.
- Point-in-time: full equals cutoff-truncated; a ×1000 perturbation of every post-cutoff
  bar changes nothing; perturbing the same-day official close changes no feature on any
  probed date.
- Track B: 359/545/730/915 supervised training endpoints as planned, all 741 validation
  rows carry a full 20-session window, every window ends on its own endpoint, and no
  training window reaches past its fold's training rows. TCN receptive field 29 ≥ 20.
- Scalers fit from training rows only, verified by perturbing validation rows and
  confirming the fitted statistics are unchanged.
- Target round-trip exact; pooled RMSE matches a hand computation; parameter counts
  417 / 929 / 7,105 as registered; 741 rows in all 36 cells; all predictions finite.
- No rounding, no clipping, no imputation, no population change. Optional switches off.
- **Reproduction: the replicate pass is bit-identical.** Maximum absolute prediction
  difference 0.0 over all 26,676 rows, and `metrics.json` hashes match. This shows the
  pipeline is deterministic in the pinned environment; it is not evidence of seed
  stability, which stays in M6.

## 7. What this leaves for the owner

The rule was preregistered and it was applied. Three options, and only the first two
keep the evidence clean:

1. **Accept the result as it stands.** M4 finds no finalist, M5 does not open, and the
   project's answer remains that nothing beats `B0` under the full v5.2 rule.
2. **Amend the finalist rule as a new preregistered decision, then re-run M4 unchanged.**
   The MAE guard was written as a stability guard against procedures that win RMSE by
   trading away typical-day accuracy. On a target with a ~40% exact-zero mass it instead
   rejects every continuous procedure regardless of skill, which is a different thing
   from what it was meant to catch. A replacement guard would have to be chosen on the
   argument in §4 and fixed **before** re-reading any score — for example an MAE
   tolerance derived from the zero-gap share, or a moving-day MAE guard, or dropping G4
   and keeping G1–G3. Whatever is chosen, the amendment must name why, and the re-run
   must be registered as a new experiment, not as a re-decision of this one.
3. Not an option: relaxing G4 after seeing these numbers and calling the survivors
   finalists. That is the post-result threshold relaxation the plan forbids, and this
   report does not do it.

If option 2 is taken, §3 already shows what it would produce: on ADVANC, four procedures
clear G1–G3, `A01_RIDGE` most cleanly at +2.06% RMSE with 4/4 fold wins; on KBANK only
`A03_ET` clears G1–G3, at +1.02%. Those figures are stated so the decision is informed,
not to pre-empt it — they carry no finalist status under the rule in force.

## 8. Artifacts

`artifacts/task3/v5_2/m4-model-run-a-20260910/` and `.../m4-model-run-b-20260910/`, each
holding `predictions.parquet`, `metrics.json`, `comparisons.json`, `training_evidence.json`,
`support_failures.json` (empty), `coverage.json`, `verification.json`,
`candidate_model_registry.json` and `run_manifest.json` with per-artifact SHA-256, code
digests and the environment manifest. Neither directory is overwritten by any later run.
