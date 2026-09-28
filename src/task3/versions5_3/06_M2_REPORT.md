# Task 3 v5.3 — M2 Information Screen Report

- Protocol: `5.3-next-trading-day`
- Evidence run: `v53-m2-20260926-d`; reproduction run: `v53-m2-20260926-c`
- M2: `DONE + READY + FREEZE`
- Frozen information set: `D0_TARGET_STOCK_ONLY` for KBANK and ADVANC; owner `big` accepted on `2026-09-26`
- Target: `T1_GAP` for both symbols; 1,118 common origin/target pairs, 740 OOF rows per cell
- Final-test access: `SEALED_NOT_LOADED`; historical exposure: `PREVIOUSLY_EXPOSED`

## Source readiness

The v5.3 audit rechecked the delivered daily panel and all 16 delivered intraday peers on
the frozen v5.3 origins. The daily panel supports all 17 declared non-target members and
the common population. Eleven intraday peers pass schema, 1m/5m reconciliation, PIT
session quality, common-date coverage and the prior date-only final computability
attestation. KTB has complete development coverage but not the required final-date
attestation; SCB, TRUE, TTB and TU lack full development coverage. These five are
`DATA_UNAVAILABLE`, not scientific rejections. The eligible market proxy is an
equal-weight basket of 11 delivered peers, not the SET index.

KBANK's intraday sector has BBL, KKP and TISCO (three eligible members).
ADVANC has no eligible declared intraday sector peer, so E03 and E04 terminate as
`DATA_UNAVAILABLE`. The daily sector test remains available using JAS and THCOM.
The audit reads only physical `development/` partitions. Source verdicts and hashes
are in [data_source_contracts_v53.json](registries/data_source_contracts_v53.json).

## Development screen

All available rungs used the same frozen target, seven F0 features, four purged folds,
Ridge and ExtraTrees anchors, and B0 comparator. Pooled OOF RMSE is in THB:

| Symbol | Rung | Ridge | ExtraTrees | Decision |
|---|---|---:|---:|---|
| KBANK | D0 / E01 parent | 1.774595 | 1.780656 | reference |
| KBANK | D1D market daily | 1.788206 | 1.779740 | REJECT |
| KBANK | D2D sector daily | 1.778243 | 1.778145 | REJECT |
| KBANK | D3 liquidity | 1.781990 | 1.783189 | REJECT |
| KBANK | E02 market intraday | 1.754366 | 1.774620 | REJECT |
| KBANK | E03 market + sector | 1.771045 | 1.790711 | REJECT |
| KBANK | E04 + individual peers | 1.793292 | 1.788600 | REJECT |
| ADVANC | D0 / E01 parent | 3.153614 | 3.153901 | reference |
| ADVANC | D1D market daily | 3.156397 | 3.165604 | PARK |
| ADVANC | D2D sector daily | 3.154600 | 3.152988 | PARK |
| ADVANC | D3 liquidity | 3.152977 | 3.153996 | PARK |
| ADVANC | E02 market intraday | 3.171859 | 3.157635 | PARK |
| ADVANC | E03 / E04 sector peers | — | — | DATA_UNAVAILABLE |

B0 RMSE is 1.751544 for KBANK and 3.167402 for ADVANC. No challenger meets
Gate A's >=2% incremental improvement in both anchors with the required fold/MAE
limits. KBANK challengers also fail Gate B and are REJECT. ADVANC's four available
challengers fail Gate A but at least one anchor beats B0 by 0.06%–0.46%; they are
PARK, not accepted inputs. The PARK ledger is D1D, D2D, D3 and E02 for ADVANC.
The frozen information set remains target-stock-only for both symbols. Owner `big`
accepted this decision on `2026-09-26`, with all four ADVANC PARK items retained
for the protocol's later review. This acceptance makes M2 READY for M3.

## Verification and limits

- All 12 hard gates pass, including full 740-row coverage, finite matrices/predictions,
  train-label availability, train-only Ridge scaling, daily same-day PIT, peer cutoff
  invariance, exact pair/fold keys and sealed isolation.
- D0 and E01 reproduce every frozen M0 anchor row within `5.68e-14`; B0 predictions
  reproduce M1 exactly. The required tolerance is `1e-12`.
- Runs C and D have byte-identical predictions, metrics, coverage, comparisons,
  supporting diagnostics, verification, membership and construct-validity records.
  Timing and run-specific manifests are recorded separately.
- Runs A/B are retained as `INVALIDATED`: their earlier gate compared pooled RMSE
  but had not yet checked parent predictions row by row. The strengthened C/D gates
  preserve the same screening decisions.
- The development snapshot has no development-only SET index partition, so correlation
  of either proxy to a SET yardstick is `NOT_TESTABLE` here. The market baskets are
  delivered-stock proxies; their decisions do not establish a result for the SET index.
- Final computability of the daily panel relies on the prior accepted source contract
  and pinned immutable snapshot. No sealed daily prices were decoded in M2.

## Reproduction

```bash
.venv/bin/python -m src.task3.versions5_3.pipeline.m2_sources \
  --config src/task3/versions5_3/configs/phase2_v53.yaml
.venv/bin/python -m src.task3.versions5_3.pipeline.m2 \
  --config src/task3/versions5_3/configs/phase2_v53.yaml \
  --run-id <new-run-id>
```

The [information-set manifest](registries/accepted_information_set_v53.json) pins
the evidence artifacts, accepted per-symbol inputs and PARK ledger with status `FROZEN`.
