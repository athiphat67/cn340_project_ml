# EXP M0 — v5.3 Next-Session Target Screen

## Contract

- Forecast origin: SET session `t`, information available by `15:59 Asia/Bangkok`.
- Label: official raw close on the next SET session `n(t)`.
- Development origins: `2021-01-04`–`2025-08-25`, with `n(t) <= 2025-08-25`.
- Features: ordered `F0_V52_SCALE_FREE`; `L_t` is metadata for the inverse and B0 only.
- Candidates: T0–T3; price-space predictions are compared on identical origin/target pairs.
- Anchors: training-only scaled Ridge and frozen ExtraTrees settings from the approved protocol.
- Final/sealed price partitions are prohibited. The calendar input contains dates only.

## Prerequisite MD freeze

The runner must pass DQ01–DQ10, write the origin/target mapping, freeze the common scoring
population, and construct folds from the existing validation date boundaries. A training origin
is permitted only when its target date is strictly before the validation block start. Failed MD
gates stop the target screen.

## Selection

Each challenger is compared with T1 separately for both anchors. It must improve pooled RMSE by
at least 2%, win at least 3/4 folds, avoid any fold degradation above 5%, and keep pooled MAE
degradation within 1%. If none passes, recommend T1. Ties within 0.1 percentage point use
`T1, T2, T3, T0` inverse-simplicity order.

The configured T3 working proposal is not silently promoted. The produced target manifest remains
`AWAITING_OWNER_FREEZE` until the owner accepts the recommendation or records T3 as a structural
choice. This experiment does not authorize final-test access.

## Command

```bash
.venv/bin/python -m src.task3.versions5_3.pipeline.m0 \
  --config src/task3/versions5_3/configs/phase0_v53.yaml \
  --run-id <new-run-id>
```
