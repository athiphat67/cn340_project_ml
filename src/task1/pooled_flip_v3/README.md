# Task 1 pooled parity-flip V3

This is a Development-only research pipeline for predicting the official SET
closing-price tick parity of ADVANC and KBANK at 15:45 Asia/Bangkok. It does
not evaluate the sealed Test beginning 2026-06-12 and does not promote a
production model.

## What changed

- The target is decomposed into the parity at 15:45 and whether parity flips
  before the official close:

  \[
  F_t = Y_t \oplus Q_t,\qquad
  P(Y_t=1)=\begin{cases}P(F_t=1),&Q_t=0\\1-P(F_t=1),&Q_t=1\end{cases}
  \]

  where `Y` is final odd parity and `Q` is cutoff odd parity.
- The pooled candidates add BBL, KTB, SCB, TRUE, and TTB to estimate the flip
  mechanism. A target symbol is still scored only on its original 300 locked
  dates.
- Every auxiliary training row is earlier than the target validation period.
  Same-day auxiliary outcomes are never visible to a validation prediction.
- Seven predeclared scenarios and eight predeclared model specifications are
  selected by three inner chronological folds. Outer scores never choose the
  model used on that outer fold.
- Threshold is fixed at 0.5. The primary `nested_joint` workflow chooses the
  scenario and model together using inner-fold Balanced Accuracy, Accuracy,
  AUC, Brier score, feature count, then config order.

## Data contract

The immutable inputs are `data_1-5M.zip` and
`data_setsmart_reference.zip`, each pinned by SHA-256 in
`configs/task1_pooled_flip_v3.yaml`. The Development interval is
2021-09-06 through 2026-06-11. The generated feature table contains 7,560
symbol-days and no row on or after the sealed boundary.

The ADVANC/KBANK daily reference prices and parity match the approved primary
SETSMART table exactly on all 2,308 overlapping rows. Auxiliary files declare
an adjusted price basis, so pooled-label results remain provisional despite
at least 99% parity agreement with the last minute observation for every
auxiliary symbol.

## Feature families and mathematics

Let `G(P)` be the global SET tick coordinate, `q_i = G(P_i) mod 2`, and
`d_i = G(P_i)-G(P_{i-1})` for contiguous observed one-minute bars.

| Family | Examples | Purpose |
|---|---|---|
| State | `cutoff_parity`, cyclic `sin/cos(2*pi*G(P)/4)`, previous parity | Encodes the current tick-lattice state without treating parity as ordered |
| Displacement | `G(P_cutoff)-G(P_previous_close)`, 30-minute and last-bar tick moves | Measures how far the price has travelled on the official tick grid |
| Parity path | mean of `q_i != q_(i-1)` over 5/15/30 minutes; odd-state occupancy | Measures observed switching and state occupancy before cutoff |
| Path geometry | `sum(abs(d_i))`, reversal rate, `abs(sum(d_i))/max(sum(abs(d_i)),1)`, revisit rate | Separates directional motion from noisy back-and-forth movement |
| Range/activity | tick range, late/early variation ratio, observation coverage, maximum gap, staleness | Measures volatility while exposing missing-observation risk |
| Lagged flip | shifted rolling means over 20/60/250 prior days; Beta(1,1)-smoothed conditional flip rate | Estimates prior flip probability without using the current outcome |
| Cross-sectional | seven-symbol return mean/std/rank/odd share and BANK/ICT peer aggregates | Tests whether same-cutoff market or sector state changes flip probability |
| Identity/calendar | symbol one-hot and cyclical weekday/month | Allows stable intercept/seasonality effects in pooled fits |

The complete machine-readable catalog is written to
`data/processed/task1-pooled-flip-v3/feature_catalog.csv`. All rolling target
features use `shift(1)` before the rolling calculation. All market and peer
features use source bars whose end time is no later than 15:45.

## Reproduce

Run from the repository root with Python 3.11:

```powershell
.venv\Scripts\python.exe -m src.task1.pooled_flip_v3.run --stage all
.venv\Scripts\python.exe -m src.task1.pooled_flip_v3.set_tick_sample
.venv\Scripts\python.exe -m src.task1.pooled_flip_v3.verify
```

The dataset builder refuses to overwrite its output. To reproduce from
scratch, use a fresh output/run ID in a copied config instead of deleting an
audited result in place.

## Result

The honest primary result is 54.67% Accuracy for both ADVANC and KBANK. The
80% gate was not reached, the paired confidence intervals include zero, and
all Holm-adjusted comparisons against cutoff parity have p=1.0. See
`RESULTS_TH.md` and the generated `result/task1/task1-pooled-flip-v3/REPORT.md`.

