# Task 2 deployment handoff

Package date: 2026-09-27

This archive contains the frozen winners from two different Task 2 prediction
contracts. They must be deployed as separate signals. Do not ensemble their
probabilities or compare their thresholds directly.

## Packaged candidates

| Contract | Symbol | Frozen winner | Artifact | Features | Threshold | Historical result | Deployment state |
|---|---|---|---|---|---:|---:|---|
| Next trading session | KBANK | Logistic Regression | `current_next_session/artifacts/KBANK_logreg_all_history.joblib` | `off_upfrac60`, `off_dist_ema40`, `off_dist_sma60`, `off_std20` | 0.497179 | test balanced accuracy 0.5392 | paper-trading candidate; live orders disabled |
| Next trading session | ADVANC | Logistic Regression | `current_next_session/artifacts/ADVANC_logreg_all_history.joblib` | `off_mean20`, `off_std20`, `peer_off_upfrac60`, `peer_off_dist_sma60` | 0.525388 | test balanced accuracy 0.4929 | no-trade; live orders disabled |
| Previous v3 same-day | KBANK | MLP, three seeds | `previous_same_day_v3/artifacts/KBANK_mlp_development.joblib` | `gap_atr`, `gap_rv_ratio`, `r_open_to_cutoff`, `vwap_drift` | 0.55 | final-test balanced accuracy 0.8864 | accepted evaluation winner; production refit still required |
| Previous v3 same-day | ADVANC | Logistic Regression | `previous_same_day_v3/artifacts/ADVANC_logreg_development.joblib` | `gap_atr`, `r_open_to_cutoff`, `vwap_drift` | 0.66 | final-test balanced accuracy 0.8437 | accepted evaluation winner; production refit still required |

The next-session bundles were refitted on all labeled history through
2026-08-28. The previous v3 bundles are the exact frozen development artifacts
used by the consumed final test and end on 2025-03-25/26. Preserve them as audit
artifacts. Before deploying v3, create separately named all-history production
refits using the frozen features, parameters, seeds, loss, weighting, and
thresholds. Do not tune against the consumed test period.

## Prediction contracts

### Current next-session signal

- Prediction timestamp: 16:00 Asia/Bangkok after the canonical 15:30 feature
  bar is complete.
- Target: `Up` when the following trading session's official close is strictly
  greater than the current session's official close. A tie is `Not Up`.
- Official-close features are lagged. The current session's closing-auction
  close must not enter the feature row.
- ADVANC peer features require aligned KBANK history. Fail closed if either
  symbol is missing, stale, duplicated, or on a different trading date.
- The target session date is calendar-dependent. Obtain it from the exchange
  calendar; never assume the next calendar day.

### Previous v3 same-day signal

- Prediction timestamp: 16:00 Asia/Bangkok after the canonical 15:30 feature
  bar is complete.
- Target: `Up` when the current trading session's official closing-auction
  close is strictly greater than the previous trading session's official close.
- The canonical 16:00 label bar covers the closing auction and is never a
  feature. It is used only later to settle the outcome.
- This is a different horizon from the next-session signal even though both are
  emitted at the same cutoff.

## Environment

Use Python 3.11. From the extracted archive root:

```powershell
py -3.11 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements/requirements_v3.txt
$env:PYTHONPATH = (Resolve-Path source).Path
```

The requirements file includes PyTorch because the previous KBANK winner is an
MLP. Pin and scan exact dependency versions in the deployment image; the files
here reproduce the project constraints but are not a production lockfile.

## Integrity verification

Run this before loading any artifact:

```powershell
$bad = @()
Get-Content SHA256SUMS.txt | ForEach-Object {
    $expected, $relative = $_ -split '  ', 2
    $actual = (Get-FileHash -Algorithm SHA256 -LiteralPath $relative).Hash.ToLowerInvariant()
    if ($actual -ne $expected) { $bad += $relative }
}
if ($bad.Count) { throw "SHA-256 mismatch: $($bad -join ', ')" }
```

`MANIFEST.json` is the machine-readable source of model identity, target,
features, thresholds, gates, and artifact hashes. Treat a hash mismatch as a
hard failure, not a warning.

## Loading the frozen bundles

All selected bundles have the shape `model`, `states`, and `metadata`. Always
construct the input matrix in `metadata.features` order.

For Logistic Regression:

```python
from pathlib import Path
import joblib
import numpy as np

bundle = joblib.load(Path("current_next_session/artifacts/KBANK_logreg_all_history.joblib"))
names = bundle["metadata"]["features"]
matrix = feature_frame.loc[:, names].to_numpy(dtype="float64", copy=True)
probability_up = bundle["states"][0].predict_proba(matrix)[:, 1]
prediction = probability_up >= float(bundle["metadata"]["threshold"])
```

For the previous KBANK MLP:

```python
from pathlib import Path
import joblib
import numpy as np
from v3_arch.mlp_adapter import MLPAdapter

bundle = joblib.load(Path("previous_same_day_v3/artifacts/KBANK_mlp_development.joblib"))
names = bundle["metadata"]["features"]
matrix = feature_frame.loc[:, names].to_numpy(dtype="float64", copy=True)
adapter = MLPAdapter(training={}, model={}, device="cpu")
member_probabilities = [adapter.predict_proba(state, matrix) for state in bundle["states"]]
probability_up = np.mean(member_probabilities, axis=0)
prediction = probability_up >= float(bundle["metadata"]["threshold"])
```

Do not replace a stored threshold with 0.50. Do not fit a scaler at inference
time; preprocessing is already embedded in each saved state.

## Data adapter requirements

The deployment input must reproduce the training schema exactly:

1. Ingest timezone-aware Asia/Bangkok bars and retain exchange trading dates.
2. Validate the complete SET session before feature calculation. Reject missing,
   duplicated, out-of-order, zero-volume, or off-grid bars according to the
   existing session rules.
3. Build the canonical 30-minute grid and use only bars through 15:30 for the
   16:00 prediction.
4. Use the repository feature implementations under `source/v3_arch` and
   `source/next_day_arch`; do not reimplement formulas in the broker adapter.
5. Select columns in bundle metadata order and reject NaN, infinity, wrong
   dtype, wrong feature count, or a stale prediction date.
6. Store the raw-input identity, feature vector, artifact SHA-256, probability,
   threshold, decision, and gate state for every signal.

The archive intentionally contains no raw market data. The deployment engineer
must connect an approved final SET/broker feed and demonstrate that its session
semantics match the MT5-derived research input.

## Signal and order gates

Keep signal generation separate from order execution. The initial service must
write signals only.

- Current KBANK: permit paper-trade logging; block live orders.
- Current ADVANC: emit diagnostics if useful, but enforce `no_trade`.
- Previous v3 winners: preserve as accepted research candidates, but block live
  orders until all-history production refits and forward validation are signed
  off.
- Fail closed when input validation, artifact integrity, feature construction,
  market calendar lookup, model loading, or logging fails.
- Never silently fall back to another model, feature set, threshold, or last
  known signal.

Live authorization should require a separately reviewed policy with transaction
costs, slippage, liquidity, position sizing, exposure limits, market-state
checks, a kill switch, and a rollback procedure. Model classification accuracy
alone is not evidence of trading profitability.

## Recommended deployment sequence

1. Verify the package hashes and record the archive hash in the release ticket.
2. Build an immutable Python 3.11 image with pinned dependencies.
3. Implement the feed-to-canonical-grid adapter and compare feature vectors with
   an offline reference run.
4. Add a deterministic prediction command/API that returns probability,
   threshold, label, model version, artifact hash, data timestamp, and gate.
5. Replay historical inputs and require exact parity with the packaged example
   outputs where applicable.
6. Run shadow mode with no orders, then forward paper trading with realistic
   costs and rejected/missing-session tests.
7. Add drift monitoring for feature ranges, missingness, predicted-up rate,
   probability distribution, calibration, and delayed realized balanced
   accuracy.
8. Define alerting, daily reconciliation, audit-log retention, rollback, and
   incident ownership.
9. Obtain explicit approval before changing any gate to live execution.

## Monitoring and rollback minimums

Monitor feed latency, last complete bar, symbol/date synchronization, rejected
sessions, feature drift, prediction drift, realized outcomes, paper P&L after
costs, and model-service errors. Alert on any missing daily signal or unexpected
change in predicted-up rate.

Deploy artifacts by immutable version and SHA-256. Keep the previous service
version available for rollback, but rollback must not bypass a `no_trade` or
fail-closed state. If the input contract changes, stop signals until parity and
leakage tests pass again.

## Evidence and known limitations

- Current results and gates: `current_next_session/reports/`.
- Previous one-shot final test and provenance: `previous_same_day_v3/reports/`.
- Example outputs are historical snapshots, not current trading signals.
- The current historical test had already been exposed by an earlier smoke run;
  it is descriptive rather than pristine.
- Current ADVANC did not beat the 0.50 historical-test baseline.
- The previous v3 evaluation used a local MT5-derived feed rather than an
  approved official SET final feed, and its audit supplement records incomplete
  dirty-tree provenance.
- No candidate in this archive has completed unseen forward validation with
  transaction costs and slippage. Therefore this is a deployment-engineering
  handoff, not authorization to place live orders.

