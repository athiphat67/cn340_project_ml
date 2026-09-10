# Task 3 v5.2 — M2 Intraday Information Screening Results

- Status: `ACCEPTED` — owner accepted the REJECT on 2026-09-10;
  `registries/accepted_information_set_v52.json`
- Valid runs: `m2-intraday-run-c-20260910`, `m2-intraday-run-d-20260910`
- Superseded runs: A/B; supporting bootstrap sampled fold 1 only. Primary
  predictions, metrics, gates and decisions were unaffected.
- Target/features: `T3_LOG_RETURN` / `F0_V52_SCALE_FREE`
- Final test: `LOCKED_NOT_READ`

## Decision

No tested intraday information block passes the preregistered 2% gate or beats
`B0_NO_CHANGE`. The M2 champion therefore remains `D0_TARGET_STOCK_ONLY` pending
owner acceptance. This result applies to the delivered, frozen transformations
and membership; it does not establish that market or sector information can
never help under another representation.

### Pooled OOF price RMSE (THB; 741 rows per cell)

| Symbol | Experiment | Ridge | ExtraTrees | Decision vs adjacent parent |
|---|---|---:|---:|---|
| KBANK | E01 D0 | 0.502515 | 0.504754 | Reference |
| KBANK | E02 + market | 0.504630 | 0.503622 | REJECT |
| KBANK | E03 + sector composite | 0.502085 | 0.499909 | REJECT |
| KBANK | E04 + individual peers | 0.505365 | 0.500853 | REJECT |
| ADVANC | E01 D0 | 1.033758 | 1.050271 | Reference |
| ADVANC | E02 + market | 1.041414 | 1.050426 | REJECT |
| ADVANC | E03/E04 | — | — | DATA_UNAVAILABLE |

`B0_NO_CHANGE` is 0.493206 for KBANK and 1.029589 for ADVANC. Every fitted cell
above remains worse than B0.

### Incremental change vs adjacent parent

Positive values are RMSE improvements.

| Symbol / rung | Ridge | Fold wins | ExtraTrees | Fold wins |
|---|---:|---:|---:|---:|
| KBANK E02 vs E01 | -0.42% | 2/4 | +0.22% | 1/4 |
| KBANK E03 vs E02 | +0.50% | 2/4 | +0.74% | 3/4 |
| KBANK E04 vs E03 | -0.65% | 1/4 | -0.19% | 2/4 |
| ADVANC E02 vs E01 | -0.74% | 1/4 | -0.01% | 2/4 |

KBANK E03 is the closest result, but both anchors remain far below the 2%
materiality threshold and neither beats B0. Its supporting block-bootstrap 90%
intervals for parent-minus-child squared loss include zero: Ridge
`[-0.00028, 0.00538]`, ExtraTrees `[-0.00004, 0.00748]`. Every other supporting
interval also includes zero; DM diagnostics do not reject equal predictive loss.
These diagnostics are supporting evidence and do not override the primary gate.

## Integrity and reproducibility

All checks pass: source contracts and hashes, unchanged 1,119-session population,
finite matrices, exactly 741 OOF rows per available cell, full-vs-truncated PIT
equality for all 11 peers, development-only paths, no peer label, and D0 RMSE
reproduction within 1e-12 (observed absolute difference 0 for all four anchor cells).

Runs C and D have identical SHA-256 for predictions, metrics, comparisons,
supporting diagnostics, coverage, construct-validity context, verification and
frozen membership. Run manifests differ only in run identity/timestamp.

## Why the families were rejected — where the loss actually moved

The pooled RMSE hides what the information block does. Decomposing model-minus-B0
squared error over the same 741 rows, split by whether the session's gap was zero
(THB², positive means the model beat B0):

| KBANK | gap = 0 days (43.2%) | moving days | net |
|---|---:|---:|---:|
| E01 D0, Ridge | −1.44 | **−5.43** | −6.87 |
| E03 +market+sector, Ridge | **−5.42** | **−1.13** | −6.55 |
| E01 D0, ExtraTrees | −3.34 | **−5.20** | −8.54 |
| E03 +market+sector, ExtraTrees | **−4.52** | **−0.42** | −4.93 |

The sector block closes most of the moving-day gap — 79% of it for Ridge, 92% for
ExtraTrees — and then pays the whole gain back on the 43.2% of sessions where the
official close equals the cutoff price and B0's error is zero by construction. A
model that predicts a non-zero move every day cannot win those sessions, and there
are enough of them to erase any moving-day edge of this size.

Directional accuracy on moving days moves the same way, 0.489/0.468 at E01 to
0.544/0.537 at E03, but per fold it swings between 0.51 and 0.61 on roughly 100 rows
per fold. That is an observation, not evidence.

**The supported reading of this REJECT is narrow: this representation shows no
reliable predictive benefit.** Losing to B0 by less on moving days is not evidence that
a signal exists — E03 still loses to B0 on that subset with both anchors, and every
supporting interval for the improvement over the parent includes zero. Nothing here
establishes that market or sector information is real and merely untranslatable; it
establishes that this representation did not turn into a measurable gain.

Note also what the zero-gap mass does and does not imply. Under squared loss the
optimal prediction is `Ĉ = L + E[C − L | X]`, which may take fractional-tick values
even though realised prices sit on the tick grid and often do not move. A large point
mass at zero therefore does not make a continuous regression structurally unable to
win: it means the conditional mean is near zero and any estimation error is paid
against a comparator whose error is exactly zero on those days. It follows that tick
rounding, or replacing the regression with a move/no-move formulation, is **not**
guaranteed to reduce RMSE — rounding moves the prediction away from the conditional
mean, which is the MSE-optimal point predictor.

Two limits on this section, stated so it cannot be quoted as more than it is. Both
tables are post-hoc slices of validation predictions that were already spent on the
preregistered gate, so they select nothing and refit nothing, but they are also not
admissible evidence for promoting E03 — which is why E03 is rejected above. And
acting on them later, by adopting `T4_TICK_GAP` or a two-part model, is a new
hypothesis that needs its own pre-registration, with the fact that validation
informed the choice recorded at that time.

## Interpretation limits

The 11-name equal-weight basket is a delivered-stock co-movement proxy. It is not
SET, is not capitalization weighted, and is affected by availability/survivorship
selection. An exact intraday SET comparator is unavailable. The earlier daily
sizing study is retained only as context because its baskets differ from this one.

KBANK's sector composite uses BBL, KKP and TISCO, which already occur in the market
basket. E03 measures sector-resolved detail conditional on that basket. E04 changes
the representation from a group composite to individual member blocks, so it is a
peer-resolution diagnostic rather than pure evidence from a wholly new source.
ADVANC's lack of eligible ICT peers prevents any claim about its sector information.

## Target sensitivity

The decision above is measured under `T3_LOG_RETURN`, which the owner declared, while
the frozen selection rule of `06_V52_REVISION.md` §3.2 recommends `T1_GAP`. Run
`v52-t1-20260910` re-ran M1 and the daily M2 ladder with `T1_GAP` declared in
`configs/phase0_v52_t1.yaml`. Every daily family is `REJECT` under `T1_GAP` as well,
best incremental +0.40% at ADVANC `D1D` ExtraTrees with 3/4 fold wins, still failing
both the 2% threshold and the B0 gate. The accepted information set does not depend on
the target divergence.

That run also removed the project's one positive result: ADVANC `B1_TRAIN_MEAN` beats
B0 by 0.11% under T3 but by −0.01% under T1. Under the protocol's own recommended
target, nothing in this project beats `B0_NO_CHANGE`.

The intraday ladder was not re-run under T1. `phase2_v52.py` pins its
`PARENT_REPRODUCTION_1E12` reference to the T3 daily screen, and editing that file
would break the code digest recorded by runs C and D, so a T1 intraday ladder has to
be a fork rather than an edit.

## Accepted freeze

Accept `D0_TARGET_STOCK_ONLY` for both symbols as the information set entering M3.
Keep the tested M2 families rejected for this representation and retain no PARK
candidate: none beats B0, none reaches 2% in both anchors, and all supporting
intervals include zero. Owner accepted this on 2026-09-10; `registries/accepted_information_set_v52.json`
records the freeze and the M3 entry gate is open.

## Correction — 2026-09-10

The "Why the families were rejected" section previously concluded that *"the
information is real but this target converts none of it into an RMSE gain"*, and
attributed the failure to a structural incompatibility between a continuous
regression and a quantised outcome with a point mass at zero.

Both claims exceeded the evidence and are corrected above. The decomposition shows
E03 losing to B0 by a smaller margin on moving days than E01 does; it does not show
E03 beating anything, and the supporting intervals include zero. The point-mass
argument was also wrong as stated: the MSE-optimal predictor is the conditional mean,
which is unconstrained by the tick grid, so the point mass penalises estimation error
rather than continuity itself.

No number, gate, prediction or decision changes. `M2` remains `REJECT` for every
tested family and `D0_TARGET_STOCK_ONLY` remains the accepted information set. What
changes is the strength of the claim the report is entitled to make, and the
downstream inference: the decomposition is **not** a reason to expect `T4_TICK_GAP` or
a two-part model to help. See `09_TARGET_POLICY.md` §6 and `10_M3_FEATURE_PLAN.md` §13.
