# Task 3 v5.2 — M2 Intraday Peer Data Readiness

- Status: `PASS`
- Audit: `artifacts/task3/v5_2/m2-intraday-readiness-20260910`
- Contract: `registries/data_source_contracts_v52.json`
- Snapshot: `data/final_data/task3-v5-peer-snapshot-v52`
- Population: 1,119 frozen development sessions, 2021-01-04 through 2025-08-25
- Final test: `LOCKED_NOT_READ`

## Outcome

Eleven of sixteen delivered peer releases pass every required schema, price,
session, population and date-availability gate. All accepted peers produce a
complete finite feature row on the unchanged 1,119-session population. No
imputation, forward fill, member-by-day fallback or population reduction occurs.

| Verdict | Symbols |
|---|---|
| `ELIGIBLE` | BBL, BDMS, CPALL, CPN, IVL, KKP, MINT, PTT, PTTEP, SCC, TISCO |
| `REJECT_FINAL_COVERAGE` | KTB |
| `REJECT_DEVELOPMENT_COVERAGE` | SCB, TRUE, TTB, TU |

KTB passes 1,119/1,119 development sessions but its delivered file ends before
the final-test contract ends, so a champion depending on it could not execute
the full locked period. It remains excluded before any model fitting.

## Physical isolation

Every original Parquet had one row group spanning development and final-test
dates. The trusted builder split each immutable 1m/5m source into physical
`development/` and `sealed/` files and verified source hashes before and after.
Normal readers require an explicit date range and a development path, reject a
sealed path, inspect row-group statistics before decoding, and push the date
predicate into the Parquet reader. The builder recorded only a date-availability
attestation for the sealed interval; it produced no held-out price or volume
statistics. Rows after 2026-09-04 were not copied into either experiment partition.

## Gate evidence

| Gate | Result | Evidence |
|---|---|---|
| Source and lineage | PASS | One immutable 1m/5m pair per symbol; source and derived SHA-256 recorded |
| Schema and invariants | PASS | Required 26-column contract, no required null, duplicate key, non-finite value, OHLC violation, nonpositive price or negative volume |
| Timestamp semantics | PASS WITH LIMITATION | `bar_end = timestamp + interval`; stored timezone is Asia/Bangkok; original source timezone was not independently supplied |
| Frozen calendar | PASS for 11 | Each accepted source is `OK` on the exact 1,119 frozen dates |
| Cutoff quality | PASS for 11 | Same 15-minute staleness, 30-minute first-bar/gap and 30-bar rules as target DQ |
| 1m → 5m reconciliation | PASS | Re-aggregation matches delivered 5m OHLC, summed volumes and maximum spread exactly |
| Price basis diagnostic | PASS WITH LIMITATION | Development ATC close matches the available raw daily peer panel on every overlap; report-only and never an eligibility rule |
| Final computability | PASS for 11 | Date-only attestation covers every required 2025-08-26–2026-09-04 session |
| Population integrity | PASS | Eligible-date digest remains `b749fb45e24de3db37889ebc211e38876b7877012c1ea3440d60b643759f9477` |

DQ06 label quality is inherited unchanged from `04_DATA_READINESS_REPORT.md`;
peer closes are never labels. Broker `volume`, `tick_volume` and `spread` are
diagnostics only in this experiment. Their semantics are not claimed to equal
official SET traded-share volume.

## Rejected-source detail

| Symbol | PIT sessions passing | Failure |
|---|---:|---|
| KTB | 1,119/1,119 | Delivered final coverage stops before 2026-09-04 |
| SCB | 806/1,119 | 313 development sessions have no origin; series starts after the window begins |
| TRUE | 598/1,119 | 521 development sessions have no origin after the corporate restructuring boundary |
| TTB | 1,036/1,119 | 81 no-origin sessions plus two session-quality failures |
| TU | 1,115/1,119 | Failures on 2021-11-16 and 2022-06-28 through 2022-06-30 |

The market basket is therefore frozen at 11 names. KBANK's eligible declared
sector members are BBL, KKP and TISCO. ADVANC has no eligible ICT member, so its
sector and individual-peer branches terminate as `DATA_UNAVAILABLE` rather than
scientific rejections.
