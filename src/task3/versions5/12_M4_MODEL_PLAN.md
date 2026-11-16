# Task 3 v5.2 — M4 Model Comparison Plan

- Status: `APPROVED` — the owner approved the full mandatory scope on 2026-09-10 and the
  run is preregistered in [EXP_M4_MODEL_COMPARISON_V52.md](experiment_specs/EXP_M4_MODEL_COMPARISON_V52.md)
  with machine values in [configs/phase4_v52.yaml](configs/phase4_v52.yaml). Approved as
  written except where §12 records a resolution or a correction.
- Draft date: `2026-09-10`; approved `2026-09-10`.
- Owner proposed ANN-1/2, GRU, TCN, Hurdle NN, optional ANN-3 and optional Small
  PatchTST, then approved the mandatory set of those. Where the sections below still
  read "proposed", the approval in §12 supersedes that wording; the two optional
  procedures stayed off and remain proposals.
- M3: accepted; [frozen feature registry](registries/feature_registry_v52.json).
- Final test: `LOCKED_NOT_READ`.

## 1. Questions and scope

M4 compares fixed model procedures and proposes at most two finalists per symbol
for M5. It does not broadly tune hyperparameters or establish untouched-test performance.

| Question | Comparison |
|---|---|
| Which model uses the frozen daily feature vector best? | Track A: linear, trees, boosting, ANN and Hurdle |
| Do the proposed dense architectures help? | ANN-1 versus ANN-2; ANN-3 only if enabled before results |
| Does temporal structure help beyond access to history? | Track B: GRU/TCN versus flattened-history MLP |
| Does modeling zero moves separately improve price RMSE? | Hurdle versus ordinary ANN and B0 on all scoring rows |

Track A preserves the 11-column M3 input. Track B adds lagged observations of
those columns: this is a representation expansion requiring protocol approval,
not a claim that it has exactly the same information as Track A.

Standalone LSTM is removed. TFT and Residual MLP are not in this proposed budget.
ANN-1 is the shallow MLP; the earlier 8-unit/tanh MLP is not an additional candidate.

## 2. Inherited contracts

Use [the protocol](03_PROTOCOL.md), [revision 5.2](06_V52_REVISION.md),
[target policy](09_TARGET_POLICY.md) and the accepted registries together.
The historical protocol's T1/F0 definitions are superseded for this revision;
they must not accidentally become M4 defaults.

| Contract | Required value / reference |
|---|---|
| Symbols | KBANK and ADVANC, independently fitted and selected |
| Working target | `T3_LOG_RETURN = log(C_t / L_t)` |
| Price inverse | `L_t * exp(predicted_log_return)` |
| Cutoff / deadline | 15:59 inclusive / before 16:00, Asia/Bangkok |
| Information sources | D0; [accepted information set](registries/accepted_information_set_v52.json) |
| Features | F0_V52_SCALE_FREE (7) + F1_MOMENTUM_REVERSAL (4), fixed order |
| Population | 1,119 eligible sessions; 741 OOF predictions per symbol and candidate |
| Population digest | `b749fb45e24de3db37889ebc211e38876b7877012c1ea3440d60b643759f9477` |
| Folds | [frozen expanding folds](registries/development_folds.json); 378/564/749/934 training rows in Track A |
| Primary metric | Pooled row-level price RMSE separately per symbol, not mean fold RMSE |
| Primary comparator | B0_NO_CHANGE on identical scoring rows |
| Other baselines | B1_TRAIN_MEAN and B2_OLS_F0 under revision 5.2, unchanged definitions |
| Test | 2025-08-26 through 2026-09-04, locked; development ends 2025-08-25 |

No new feature family, cross-symbol pooling, target replacement, tick rounding,
prediction clipping, imputation or candidate-specific scoring-row deletion.
F1's four variables remain together; feature and target sensitivity belong in M6.
Only existing physically separated development snapshots may be loaded.

The [M3 report](11_M3_FEATURE_SCREEN_REPORT.md) is the source for incumbent
anchor results. Reproduce its F0+F1 Ridge/ExtraTrees predictions separately with
their original training procedure. They are references, not newly selected M4 winners.
Pin their full-precision artifacts before comparing; do not gate against rounded report values.

## 3. Track A: fixed daily feature vector

All IDs below are proposed IDs, not registry entries or completed experiments.
Settings not enumerated here must be resolved explicitly in the approved machine
config and full estimator parameter dump before any development fit.

| ID suffix (`EXP_M4_`) | Model | Proposed fixed configuration |
|---|---|---|
| A01_RIDGE | Ridge | alpha=1, intercept, standardized X, solver=svd |
| A02_DT | Decision Tree | squared_error, depth=3, min_samples_leaf=20, all features |
| A03_ET | ExtraTrees | 300 trees, no depth limit, min_samples_leaf=5, max_features=1, bootstrap=false |
| A04_RF | Random Forest | 300 trees, no depth limit, min_samples_leaf=5, max_features=1, bootstrap=true |
| A05_XGB | XGBoost | squarederror, 300 rounds, depth=2, eta=0.03, min_child_weight=5, lambda=1, alpha=0, gamma=0, subsample=1, colsample_bytree=1, hist, base_score=0 |
| A06_LGBM | LightGBM | regression L2, 300 rounds, 7 leaves, depth=3, min_child_samples=30, learning_rate=0.03, reg_lambda=1, reg_alpha=0, subsample=1, colsample_bytree=1, deterministic CPU, force_col_wise=true |
| A07_CAT | CatBoost | RMSE, 300 iterations, depth=3, learning_rate=0.03, l2_leaf_reg=3, SymmetricTree, Plain boosting, no bootstrap, random_strength=1, border_count=128, has_time=true, use_best_model=false |
| A08_ANN1 | Shallow MLP | 11 → 32/ReLU → 1/Linear; 417 parameters including biases |
| A09_ANN2 | Two hidden layers | 11 → 32/ReLU → 16/ReLU → 1/Linear; 929 parameters |
| A10_HURDLE | Two separate networks | Move classifier and conditional signed-return regressor, each 11 → 32/ReLU → 1 |
| AX_ANN3 | Optional three hidden layers | 11 → 32/ReLU → 16/ReLU → 8/ReLU → 1/Linear; 1,057 parameters |

ANN-1/2/3 vary both depth and parameter count. Report this as an architecture
comparison, not a controlled estimate of the effect of depth alone.

CatBoost receives numeric inputs only; categorical encoding advantages are not
the hypothesis here. No boosting candidate receives the outer validation fold
as an early-stopping or best-iteration selection set.

## 4. Hurdle definition and inference

Let `z_t = 1[C_t != L_t]` using the original prices, without rounding or a tuned
near-zero band, and let `r_t = log(C_t/L_t)`.

1. Fit the classifier on every training row using binary cross-entropy with logits.
   No class reweighting, oversampling, probability calibration or tuned threshold.
2. Fit the regressor only on moving training rows (`z=1`), using squared loss on
   the standardized signed T3 target. It predicts signed return, not absolute magnitude.
3. At inference every scoring row goes through both networks. Undo target scaling
   on the regressor output to obtain `m_hat`, then form:

```text
p_hat = sigmoid(classifier_logit)
r_hat = p_hat * m_hat
price_hat = L_t * exp(r_hat)
```

Multiplying a standardized output by probability before undoing its centering is
incorrect. The classifier's training labels must never choose a validation route.
Validation subgroup scores are report-only; the primary score includes all 741 rows.

This procedure estimates a conditional mean in log-return space. It does not
estimate the conditional mean price exactly, because exponentiation is nonlinear.
No Jensen/smearing correction or hard zero prediction is added in M4.

Require both classes and at least 32 moving training rows in each fold. If this
preflight fails, mark the procedure ineligible and report counts; do not silently
replace it with a one-stage model. The threshold is a proposed support rule, not
an empirical finding. Register the auxiliary label and masked training procedure
as explicit protocol additions.

## 5. Track B: temporal representation

Proposed input: the last 20 **eligible** sessions, including the current session,
of the same 11 PIT features, in date order. A timestep is an eligible session,
not a calendar day; excluded sessions can create a longer elapsed calendar span.
No new time-gap feature or padded/imputed session is introduced.

Build windows within the existing 1,119-session development feature table.
Rows 0–18 are context-only and cannot be supervised sequence endpoints. Track B
therefore has 359/545/730/915 training endpoints in its four folds. All 741 outer
validation endpoints still have 20 sessions of context. Every Track B model and
its comparator use exactly these same windows and training endpoints.

This warm-up changes the training procedure relative to Track A and requires
approval along with the lagged representation. Do not describe an A/B score
difference as a pure architecture effect. This choice avoids accessing new
pre-development inputs or changing the frozen scoring population.

Validation windows may contain earlier validation-session features available at
their respective cutoffs, but never same-day labels or future features. Fit once
per outer fold; no updates from validation labels. Reset recurrent state for each
window and fold. Split supervision by endpoint date, not random window assignment.

| ID suffix (`EXP_M4_`) | Procedure | Proposed architecture |
|---|---|---|
| B01_FLAT_MLP | History comparator | Flatten 20×11 → 32/ReLU → 1/Linear; 7,105 parameters |
| B02_GRU | Small GRU | One unidirectional layer, hidden size 8, zero initial state, last output → Linear 1 |
| B03_TCN | Small TCN | 8 channels; three residual blocks with dilations 1/2/4; two kernel-3 causal convolutions + ReLU per block; 1×1 residual projection when needed; last timestep → Linear 1 |
| BX_PATCHTST | Optional, adapted Small PatchTST | See optional policy below |

The TCN receptive field is 29 steps, covering the 20-session window. Left causal
convolution padding is architectural padding inside a complete window, not
imputation of missing market observations. Future perturbation must not alter
earlier temporal representations.

Small PatchTST proposal: context=20, patch length=4, stride=4, shared channel
encoder, d_model=16, two attention heads, one encoder layer, feed-forward width=32,
dropout=0. Mean-pool encoded patches per channel, concatenate the 11 channel
embeddings, then Linear 1 to T3. All input patches end at or before the cutoff.
This is a **PatchTST-inspired regression adaptation**, not an unchanged reproduction
of the original forecasting head. No forecasting or reconstruction of future features.

## 6. Framework, preprocessing and training proposals

Framework proposal: **PyTorch** for all neural procedures, with one shared training
loop; scikit-learn for Ridge/DT/ET/RF; native XGBoost, LightGBM and CatBoost packages.
Framework selection is pending team approval under repository instructions.
No package is installed or added to requirements by this planning change.

After approval, record task-only dependencies in `../requirements_task3.txt`, pin
the actual runtime versions in the experiment environment evidence and verify
installation/imports in a clean Python 3.11 environment. Use CPU, one execution
thread where supported, fixed seeds and deterministic operations. Reproducibility
is checked in the pinned environment, not promised across hardware or releases.

Proposed preprocessing:

- Ridge and every NN: StandardScaler on X, fitted only from permitted training inputs.
- Trees: raw feature values; fail on missing/non-finite inputs even if a library
  could handle them internally.
- All candidate regressors: `y_std=(r-mu_train)/sd_train`, using population SD;
  undo this transform before the price inverse. Zero SD is a technical failure.
- Hurdle uses the full Track A training-target scaler for its conditional regressor;
  its classifier uses unscaled binary labels.
- Track B X statistics use each distinct context row from training windows once,
  not repeated overlapping-window occurrences. Its y statistics use supervised
  training endpoints only. Validation context never fits either scaler.
- Historical baseline/anchor reproduction keeps the original preprocessing.

Proposed NN training settings, identical unless the loss requires otherwise:

| Setting | Value |
|---|---|
| Optimizer | AdamW, lr=0.001, weight_decay=0.001, betas=(0.9,0.999), eps=1e-8 |
| Budget | 300 epochs per fitted network, batch size 64, keep final partial batch |
| Stopping | Fixed final epoch; no validation-selected checkpoint or early stopping |
| Order / state | Chronological batches, shuffle=false, no warm starts across folds |
| Regularization | No dropout; global gradient norm clip=1.0 |
| Numerics | float32 training; inverse and scoring in float64 |
| Seeds | Fold 1–4: 340,341,342,343; independently reset before every model fit |
| Initialization | PyTorch module defaults, resolved and recorded with pinned version |
| Failures | Non-finite training/predictions invalidate a cell; no adaptive retry or fallback |

For Hurdle, the regressor seed is fold seed + 1000. Count its two training loops
separately. Log loss traces, final gradients, epochs and support counts. A finite
fixed-budget NN result is reportable even if training loss is still falling;
label it budget-limited where applicable, without claiming convergence or extending
the budget after seeing validation scores. No sample weighting or price-loss
reweighting is introduced. These NN settings supersede the earlier proposed lbfgs
MLP in the conversation; optimizer choice is not another M4 search axis.

## 7. Budget and optional policy

An endpoint procedure produces one prediction per symbol/date. A fit is one
estimator/network trained for one fold. One Hurdle procedure needs two fits.
All main candidates must be registered together before the first M4 score.

| Work per pass | Procedures × symbols × folds | Actual fits |
|---|---:|---:|
| Track A mandatory | 10 × 2 × 4 = 80 | 88 (Hurdle adds 8) |
| Track B mandatory if representation approved | 3 × 2 × 4 = 24 | 24 |
| Mandatory candidate total | 104 endpoint evaluations | 112 |
| Original M3 anchors, verification only | 2 × 2 × 4 | 16 |
| B1 and B2 reference reproduction | 2 × 2 × 4 | 16 |
| B0 | no training | 0 |
| Total mandatory per pass | candidates + references | 144 |
| Optional ANN-3 | 1 × 2 × 4 | +8 |
| Optional Small PatchTST | 1 × 2 × 4 | +8 |

Two passes use identical configs and seeds: a primary pass and one reproduction.
Budget is **288 fits mandatory**, or **320 fits with both optional procedures**.
Same-seed reproduction is not independent evidence of seed stability. Seed
sensitivity is deferred to the predeclared M6 work, not searched in M4.

Optional switches default to `false`. To enable either, obtain approval, resolve
the full config, include its budget and freeze the switch **before any M4 result**.
Failure to approve Track B means it remains unrun, not that a smaller study silently
satisfies this complete plan. Revise scope explicitly if only Track A is wanted.

Maintain both logical trial counts and physical fit counts. The prior M3 report
discloses 132 fitted development cells (not fold fits). This plan adds 26
procedure×symbol cells, or 30 with both options: totals 158 or 162 under that
existing convention. Reference/reproduction fits do not add new hypotheses but
are still logged. Hurdle components are separately disclosed. Synthetic correctness
tests are outside the research fit budget and must not inspect development scores.

## 8. Proposed finalist rule

This is an M4-specific proposal; it does not silently reuse the Phase 0/M3 2% gate.
For each symbol, a candidate must have complete finite coverage, pass integrity
checks, and meet all four conditions against B0:

1. Pooled price RMSE strictly lower than B0.
2. Strictly lower fold RMSE on at least 3 of 4 folds.
3. No fold RMSE degradation greater than 5% relative to B0.
4. Pooled price MAE degradation no greater than 1% relative to B0.

For GRU/TCN/optional PatchTST, additionally require pooled price RMSE strictly below
the matched B01_FLAT_MLP to earn a sequence-architecture finalist slot. Otherwise
record that architecture benefit was not demonstrated; still report its scores.
The flattened-history comparator itself can qualify under the general gates.

Among eligible procedures, identify the minimum pooled RMSE `r_min`. Values
within `0.001*r_min` are a practical tie; choose by this predeclared simplicity
order: Ridge, DT, ANN-1, ANN-2, ANN-3, ET, RF, XGB, LGBM, CatBoost,
Hurdle, flattened MLP, GRU, TCN, PatchTST. This order is a project convention,
not a measured runtime ranking. Show the raw RMSE order alongside the decision.

Choose one finalist first. A second must belong to a different model family and
have RMSE <= `1.01*r_min`; choose it by the same tie rule applied to the remaining
eligible candidates. ANN-1/2/3 and flattened MLP share the dense-MLP family;
Hurdle is a distinct two-stage procedure. Maximum two finalists **total per symbol**,
not two per track. Selected input representation and training procedure travel
with the finalist into M5; M5 cannot silently change them.

Report gains against both B0 and each original F0+F1 M3 anchor. Claims about
architecture come from within-track comparisons; cross-track ranking compares
complete prediction procedures. MAE and stability are declared eligibility guards;
other diagnostics cannot override the primary rule. No eligible model means no
automatic advancement to tuning and no post-result threshold relaxation.
Owner acceptance is required before marking finalists promoted or M4 DONE.

## 9. Verification and deliverables

Before any score-bearing fit:

- Verify accepted registry statuses, input/code/config hashes, exact feature
  names/order, frozen dates, fold endpoints and final-test isolation.
- Verify price/target/scaler round-trips, pooled RMSE against a hand-computed
  reference, and train-only preprocessing using synthetic perturbations.
- Reproduce M3 anchors with original settings to absolute prediction tolerance
  1e-12 in the compatible environment; a mismatch blocks comparison and requires
  investigation, not a new reference chosen after results.
- Test full-versus-cutoff-truncated feature equality, post-cutoff/future-feature
  perturbation invariance, same-day-label feature invariance, rolling lookbacks,
  and sequence endpoint chronology. Permitted training labels affect fitting;
  forbidden validation labels must not affect predictions or training choices.
- For Hurdle test raw zero/nonzero label semantics, both-class support, soft
  mixing after inverse scaling, and absence of label-driven validation routing.

For each run retain predictions with row/date/fold IDs, pooled/per-fold metrics,
coverage and failures, training traces, parameter counts, fit/inference timing,
environment manifest, access log and all resolved hyperparameters. Retain rejects
and invalid runs. No output directory may be overwritten.

Primary and replicate prediction arrays must be identical in the same pinned
environment; differences require investigation before acceptance. Report RMSE,
MAE, OOS R²/B0, worst fold, bias, P95 error and the existing directional diagnostics.
Reuse M3's zero-move report-only decomposition and supporting block-bootstrap
settings if implemented; they cannot select finalists or imply multiplicity-adjusted
significance. This repeatedly used development set is not an untouched performance estimate.

After implementation run targeted tests, Python 3.11 imports/syntax and applicable
CI checks. Dependency changes require a clean install from task requirements.
Runtime evidence must distinguish inference from offline fitting; measure the
feature-build-to-prediction path as preparation for the existing deadline contract.

Planned later artifacts (not created by this draft): approved experiment spec,
phase4 config, candidate/finalist registries, comparison report and immutable runs
under `artifacts/task3/v5_2/<run-id>/`. Reuse existing verified feature/target/fold/
metric code without changing previous run implementations merely to support M4.

## 10. Approval and implementation sequence

| Step | Concrete completion condition |
|---|---|
| Design review | Approve framework, proposed numeric settings, optional switches, Hurdle auxiliary task, Track B warm-up and finalist rule |
| Protocol amendment | Add an explicit M4 section; permit Ridge/ET as new candidates despite historical §6 anchor-only wording; document Track B and Hurdle semantics |
| Preregistration | Write experiment spec, resolved phase4 config, trial registry, reference artifact hashes and environment pins before results |
| Implementation | Add model adapters/runner and focused tests; clean dependency installation and leakage gates pass |
| Comparison | Complete the registered fits and reproduction; preserve every result/failure |
| Acceptance | Review report; accept at most two finalists per symbol; only then open M5 |

The current planning change only adds this draft and its index link. It does not
alter approved protocol text, registries, configs, dependencies, experiment status
or test authorization. Approval to draft is not recorded as approval of the new
framework, expanded training representation, auxiliary target or experiment run.

## 11. Method references

- [scikit-learn Decision Trees](https://scikit-learn.org/stable/modules/tree.html):
  tree complexity controls; the numeric settings here are project proposals.
- [CatBoost parameter controls](https://catboost.ai/docs/en/concepts/parameter-tuning):
  fixed iterations, depth, regularization and best-model selection semantics.
- [PyTorch GRU](https://docs.pytorch.org/docs/stable/generated/torch.nn.GRU.html),
  [AdamW](https://docs.pytorch.org/docs/stable/generated/torch.optim.AdamW.html) and
  [reproducibility notes](https://docs.pytorch.org/docs/stable/notes/randomness.html):
  proposed implementation APIs, subject to compatible version approval.
- [TCN paper](https://arxiv.org/abs/1803.01271): causal convolutional sequence modeling.
- [PatchTST paper](https://arxiv.org/abs/2211.14730): patching/channel-independent
  encoder motivation; the single-target head in this plan is an adaptation.

These sources justify architecture descriptions, not expected gains on KBANK or ADVANC.

## 12. Approval record and resolutions

Approved 2026-09-10 by the owner: full mandatory scope (Track A and Track B), both
optional switches frozen to `false` before any result, PyTorch and the three native
booster packages installed into the project venv and pinned in
`../requirements_task3.txt`. The protocol amendment this plan asks for is
[03_PROTOCOL.md §10](03_PROTOCOL.md).

Three settings this plan left ambiguous were resolved in the config before the first
fit, and are preregistered rather than chosen after seeing a score:

| Plan text | Resolution |
|---|---|
| `max_features=1` for A03_ET and A04_RF | The float `1.0` (all 11 features), matching the frozen `A1_EXTRATREES` anchor. The integer 1 would be a different procedure |
| A02_DT "all features" | `max_features=null`, scikit-learn's all-features default |
| "population SD" | `ddof=0` for both the feature and target scalers |

One environment fact this plan did not anticipate: torch, xgboost, lightgbm and
catboost each ship their own OpenMP runtime, and a single process holding more than one
of them segfaults inside a booster fit or deadlocks inside a torch kernel. Setting
`OMP_NUM_THREADS=1` before any of those imports fixes both failures and is the same
single-threaded execution §6 already required, so the plan's own setting carries it.
`KMP_DUPLICATE_LIB_OK` does not fix the deadlock and is not used. Recorded in §10.6 of
the protocol and enforced in `pipeline/models_m4.py`.
