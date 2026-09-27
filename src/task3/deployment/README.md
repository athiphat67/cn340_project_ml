# Task 3 deployment bundles

This directory contains two **different forecast horizons** for KBANK and ADVANC.
The committed JSON files are the deployable procedures. No ignored `joblib`, raw
data, sealed evaluation artifact, credential or Git force-add is needed at runtime.

| Bundle | Target | Procedure | Research status |
|---|---|---|---|
| [v5_same_day_model.json](v5_same_day_model.json) | Official raw close of origin trading day `t` | Frozen v5.2 Ridge (v5 production branch) | M5/M6 accepted; v5.2 one-time final evaluation completed |
| [v53_next_day_baseline.json](v53_next_day_baseline.json) | Official raw close of the **next SET session** `n(t)` | `B0_NO_CHANGE`: predict the last eligible complete 1m close at `t` | M4 closed with `NO_ELIGIBLE_FINALIST`; **baseline, not an ML finalist**; v5.3 final evaluation has not run |

The two outputs must be stored with distinct version, procedure, origin and target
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
- For v5 only, `features`: exactly the eleven finite values in the committed
  model's `feature_names` list. Preserve names and the model's order. `L_t` is
  an inverse/price anchor, not an additional feature.

The feed adapter must construct and validate v5 features with the frozen
[F0 formulas](../versions5/pipeline/features_v52.py) and
[F1 formulas](../versions5/pipeline/features_m3.py), using complete eligible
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

For v5.3, use the same metadata fields and omit `features`. Example calendar:

```json
{"dates": ["2026-09-25", "2026-09-28", "2026-09-29"]}
```

Use one new output path per prediction:

```bash
python3.11 -m src.task3.deployment.predict \
  --version v5 --input /path/to/v5-request.json \
  --output /path/to/v5-prediction.json

python3.11 -m src.task3.deployment.predict \
  --version v5.3 --input /path/to/v53-request.json \
  --calendar /path/to/set-calendar.json \
  --output /path/to/v53-prediction.json
```

The JSON response includes `version`, `procedure`, `symbol`,
`origin_trade_date`, `target_trade_date`, `cutoff_price` and `predicted_close`.
The v5.3 response also includes `ml_finalist_status`. Record the response,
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

The v5.3 bundle records the accepted
[M4 decision](../versions5_3/registries/m4_decision_v53.json). Its B0 rule has
no fitted weights. Releasing this baseline does not imply M5, M6, final freeze
or final evaluation for v5.3. If the team later approves M5-R and finds an
eligible ML system, publish it as a new, separately named bundle.

Verify after checkout:

```bash
python3.11 -m pytest -q tests/test_task3_deployment.py
python3.11 -m compileall -q src/task3/deployment
```
