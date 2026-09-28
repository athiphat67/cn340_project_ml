# Task 3 deployment bundles

This directory contains two **different forecast horizons** for KBANK and ADVANC.
The committed JSON files are the deployable procedures. No ignored `joblib`, raw
data, sealed evaluation artifact, credential or Git force-add is needed at runtime.

| Bundle | Target | Procedure | Research status |
|---|---|---|---|
| [v5_same_day_model.json](v5_same_day_model.json) | Official raw close of origin trading day `t` | Frozen v5.2 Ridge (v5 production branch) | M5/M6 accepted; v5.2 one-time final evaluation completed |
| [v53_next_day_baseline.json](v53_next_day_baseline.json) | Official raw close of the **next SET session** `n(t)` | `B0_NO_CHANGE`: predict the last eligible complete 1m close at `t` | M4 closed with `NO_ELIGIBLE_FINALIST`; **baseline, not an ML finalist**; v5.3 final evaluation has not run |
| [v53_next_day_provisional_ridge.json](v53_next_day_provisional_ridge.json) | Official raw close of the **next SET session** `n(t)` | Fixed `A01_RIDGE`, alpha 1, trained on all 1,118 frozen development pairs per symbol | **Provisional forced deployment override**, not an M4 finalist or M5-R champion; no v5.3 final evaluation |

Use `--version v5.3-ridge` to route to the provisional model. `--version v5.3`
continues to serve the accepted B0 baseline. The [exception record](../versions5_3/registries/provisional_deployment_exception_v53.json)
records the owner's urgent approval before fitting. The override does not
change the M4 `DONE + NOT_READY + REJECT` decision. In M4, Ridge's pooled RMSE
was **1.774595 vs B0 1.751544 for KBANK** (0/4 fold wins) and **3.153614 vs
B0 3.167402 for ADVANC** (2/4 fold wins); neither met the registered gates.

Outputs for the two horizons must be stored with distinct version, procedure, origin and target
dates. Never route a same-day prediction into the next-day target or compare their
RMSE as if the target were identical. See the [v5 final report](../versions5/20_M7_FINAL_REPORT.md)
and [v5.3 M4 report](../versions5_3/08_M4_REPORT.md) for measured evidence.

## Scoring interface

The [predictor](predict.py) accepts a feature-ready JSON request and writes one
prediction JSON. It uses the Python standard library, works with Python 3.11,
never reads an official close label, and refuses to overwrite an output path.

Each request must contain:

- `symbol`: `KBANK` or `ADVANC`.
- `origin_trade_date`: SET trading date in `YYYY-MM-DD` form.
- `asof`: timezone-aware time on the origin date, at or after `15:59:00` and before
  `16:00:00` in `Asia/Bangkok`.
- `last_bar_end`: timezone-aware end of the latest **complete** 1m bar. It must
  be on the origin date, no later than `15:59:00`, and no more than 15 minutes
  older than `asof`. A bar starting at `15:59` ends at `16:00` and is ineligible.
- `last_bar_complete`: JSON `true` only after the feed confirms completeness.
- `last_bar_close` and `cutoff_price`: the same finite, positive raw price in THB;
  `cutoff_price = L_t`.
- For v5 or `v5.3-ridge`, `features`: exactly the finite values in that
  bundle's `feature_names` list (eleven for v5, seven for v5.3 Ridge). Preserve
  names and the model's order. `L_t` is an inverse/price anchor, not an
  additional feature. The v5.3 B0 route needs no features.

The feed adapter must construct and validate features with the frozen
[F0 formulas](../versions5/pipeline/features_v52.py), plus
[F1 formulas](../versions5/pipeline/features_m3.py) for v5 only, using complete eligible
bars through the cutoff and **prior** official closes only. Same-day official
close, future bars, incomplete bars and adjusted prices are forbidden inputs.
Apply the v5 [data-quality rules](../versions5/pipeline/dayfacts.py) before
calling the predictor. The scoring function validates the supplied schema and
last bar metadata; it cannot prove that externally supplied feature numbers
were built point-in-time. The live feed/feature adapter is the team's integration
boundary and must be verified against historical replay before live use.

For v5.3, supply an official SET session calendar as a local JSON file with a
sorted, unique `dates` array that includes the origin and at least one following
session. The scorer chooses the immediately following session, accounting for
weekends/holidays. The calendar contains dates only, never future prices. It
must be refreshed from the team's approved calendar source before each run.

Example request for v5 (feature values below are **illustrative**, not a live
signal):

```json
{
  "symbol": "KBANK",
  "origin_trade_date": "2026-09-28",
  "asof": "2026-09-28T15:59:00+07:00",
  "last_bar_end": "2026-09-28T15:59:00+07:00",
  "last_bar_complete": true,
  "last_bar_close": 170.0,
  "cutoff_price": 170.0,
  "features": {
    "overnight_gap": 0.001,
    "previous_day_return": 0.002,
    "return_5d": 0.003,
    "volatility_20d": 0.01,
    "open_to_cutoff_return": 0.004,
    "intraday_range": 0.006,
    "realized_volatility_per_bar": 0.0005,
    "opening30_return": 0.001,
    "last30m_return": 0.002,
    "close_position_20d": 0.5,
    "cutoff_position_in_session_range": 0.5
  }
}
```

For v5.3 B0, use the same metadata fields and omit `features`. For v5.3 Ridge,
include the seven F0 features shown above and omit the four F1 features. Example calendar:

```json
{"dates": ["2026-09-25", "2026-09-28", "2026-09-29"]}
```

Example v5.3 Ridge feature block (values are illustrative; the live feed must
calculate them for the requested stock and origin date):

```json
{"features": {
  "overnight_gap": 0.001,
  "previous_day_return": 0.002,
  "return_5d": 0.003,
  "volatility_20d": 0.01,
  "open_to_cutoff_return": 0.004,
  "intraday_range": 0.006,
  "realized_volatility_per_bar": 0.0005
}}
```

Add this block to the metadata fields in the request example above.

Use one new output path per prediction:

```bash
python3.11 -m src.task3.deployment.predict \
  --version v5 --input /path/to/v5-request.json \
  --output /path/to/v5-prediction.json

python3.11 -m src.task3.deployment.predict \
  --version v5.3 --input /path/to/v53-request.json \
  --calendar /path/to/set-calendar.json \
  --output /path/to/v53-prediction.json

python3.11 -m src.task3.deployment.predict \
  --version v5.3-ridge --input /path/to/v53-ridge-request.json \
  --calendar /path/to/set-calendar.json \
  --output /path/to/v53-ridge-prediction.json
```

The JSON response includes `version`, `procedure`, `symbol`,
`origin_trade_date`, `target_trade_date`, `cutoff_price` and `predicted_close`.
The v5.3 response also includes `ml_finalist_status`; the Ridge response adds
`research_status` so it cannot be mistaken for an accepted finalist. Record the response,
request timestamp, source/bar IDs and bundle hash in the team's prediction log;
join the actual official close only after the prediction is stored.

## Model lineage and verification

The v5 JSON is a numeric export of the frozen
`artifacts/task3/v5_2/m5-tuning-run-a-20260911/calibrated_models.joblib` with
SHA-256 `1e06d2912fd769c7f82c981d38e3063866f23f82688e40c448e6c553e8ecc728`.
It carries the eleven ordered features, fitted X/y scaler statistics, Ridge
coefficients/intercepts, and the accepted price shrinkage factors. The original
joblib remains ignored; the export is tracked without bypassing `.gitignore`.
The exported scorer was compared with the frozen joblib for both symbols and
matched exactly on the local parity probe. The optional parity test runs when
the original local artifact is present.

The v5.3 baseline bundle records the accepted
[M4 decision](../versions5_3/registries/m4_decision_v53.json). Its B0 rule has
no fitted weights. Releasing this baseline does not imply M5, M6, final freeze
or final evaluation for v5.3. The separate provisional Ridge bundle was
refitted on development data only with the frozen M4 F0/D0/T1_GAP settings.
It stores the ordered features, train-only X/y means and population standard
deviations, coefficients, intercept, source hashes and training date bounds.
Its [export script](../versions5_3/pipeline/export_provisional_ridge.py) verifies
the pinned input digests, population and sealed isolation. Rerun from the repo
root with the frozen snapshot available:

```bash
python3.11 -m src.task3.versions5_3.pipeline.export_provisional_ridge \
  --output /tmp/v53-ridge-replay.json
cmp /tmp/v53-ridge-replay.json src/task3/deployment/v53_next_day_provisional_ridge.json
```

This deployment override is not an M5-R search, does not erase the baseline,
and has no evidence of improvement on the final period. Keep the procedure
and bundle hash in every prediction log; review live outcomes against B0.

Verify after checkout:

```bash
python3.11 -m pytest -q tests/test_task3_deployment.py
python3.11 -m compileall -q src/task3/deployment
```
