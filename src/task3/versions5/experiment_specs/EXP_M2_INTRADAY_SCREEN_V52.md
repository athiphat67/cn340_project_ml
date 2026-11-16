# M2 v5.2 — Intraday information screening

Status: APPROVED_FOR_READINESS_AND_DEVELOPMENT_RUN. Owner: big.
Approval: 2026-09-10, current task, “อนุมัติแผน M2 v5.2”.
This accepts T3_LOG_RETURN and F0_V52_SCALE_FREE as structural choices described in
06_V52_REVISION.md. It does not claim the target selection rule selected T3.
This specification extends the prior daily ladder; its existing evidence is retained.
No intraday prediction or score existed when this specification was written.

## Frozen contract

Read configs/phase2_v52.yaml and its base_config. Target, 7 F0 features, cutoff
15:59 Bangkok, four folds, population 1,119 and 741 OOF rows, seeds, Ridge alpha=1,
ExtraTrees 300/min_leaf=5/max_features=1, price-space metrics and gates remain fixed.
This specification governs this new run and supersedes the 5.1 target/transform
references in EXP_M2_DATA_SCREEN.md only for these new experiment IDs.

## Data readiness before screening

Snapshot builder is the only trusted reader of mixed development/holdout files.
It splits immutable 1m and 5m releases physically; source hashes are checked before
and after. No sealed price/volume statistics are produced. A date-only completeness
attestation is recorded during partitioning to implement FINAL_TEST_COMPUTABLE;
this proves date availability only, not held-out intraday quality. Data after the
declared final-test end is excluded from the snapshot.

Normal readers require explicit date bounds, a development path, and row-group
statistics proving no row group crosses the development boundary. Predicates apply
at read time. Schema/invariant and session gates run on authorized development only.
Post-cutoff rows within development are available solely for declared retrospective
diagnostics and PIT metamorphic tests; they never set the feature cutoff/population.

Audit every delivered peer on the same frozen 1,119 dates using the existing
15-minute staleness, 30-minute first-bar lateness, 30-minute gap and 30-bar minimum.
Lunch break is excluded from gaps. Reject a source that fails any required date;
do not shrink the population or silently change basket membership by day.
Check schema, duplicates, OHLC, finite positive prices, nonnegative volumes,
timezone/bar_end semantics, date alignment, warm-up and 1m-to-5m reconciliation.
Compare development ATC closes with existing approved raw daily references as a
report-only price-basis diagnostic; those peer closes never become a target or an
eligibility rule. Unverifiable basis is recorded as a source-contract limitation.
No claim of official traded-share volume or independent timezone proof from a
timestamp assigned at ingestion. DQ06 reuses the unchanged target-label evidence.

## Membership and hypotheses

All delivered peers passing the declared price/session gates and date-availability
attestation enter the market basket; both targets are excluded. Membership is frozen
from the audit before fitting. It is a delivered-stock equal-weight proxy, not SET.
Contemporary availability creates survivorship/selection limitations; membership is
not claimed to recreate historical SET constituents. There is no basket optimization.
Sector candidates and minimum sizes are fixed in config. Missing sector branches
terminate as DATA_UNAVAILABLE and their dependent peer branch cannot run.

| ID | Information | Comparison | Interpretation |
|---|---|---|---|
| E01_D0 | target only | saved v5.2 D0 and B0 | Reproduction control |
| E02_MARKET | D0 + market composite | E01 and B0 | Added cross-stock information |
| E03_MARKET_SECTOR | E02 + sector composite | E02 and B0 | Sector-resolved information conditional on market |
| E04_MARKET_SECTOR_PEERS | E03 + individual sector peers | E03 and B0 | Individually resolved information conditional on composites |

Sector constituents overlap the market basket. E03 and E04 therefore expose detail
of existing sources and cannot establish that an independent new data family helps.
E04 is the approved individual-peer representation diagnostic, not pure source-only
evidence. Every available rung runs once per frozen configuration, even if its
adjacent parent fails; the cumulative diagnostic is not automatic champion promotion.
Also report each rung vs E01. Owner acceptance is required to freeze the next-phase
information set. Four IDs maximum, two symbols, two anchors, four folds; repeat once
only for determinism. No parameter, subset, granularity or feature search.

## Fixed transformations

Every 1m member uses complete SET-window bars with bar_end <= cutoff. Let L be the
last close and O the first open. Compute return=L/O-1, range=(max high-min low)/L,
volatility=sqrt(sum(diff(log(close))^2)/(n-1)), relative=target return-member return.
Volatility matches features_v52.py exactly and needs at least two closes. Composite
columns are equal-weight means of member transforms, with breadth=fraction(return>0).
Never average over available members: every declared member must be present/finite.
Individual peer blocks use the same four transforms; no breadth per individual.
No new lookbacks or daily inputs are added. Existing target F0 keeps its 20-prior-close
warm-up. 5m is only a reconciliation channel derived from 1m, never another feature.

## Gates and output

Use the existing Gate A: >=2% pooled price RMSE improvement in both anchors,
>=3/4 fold wins in each, no fold >5% worse, MAE <=1% worse. Gate B: beats B0 in
at least one anchor. Both pass=PROMOTE recommendation; only one=PARK; neither=REJECT.
Integrity failure is technical FAIL, not a scientific rejection. Decisions per stock.
Block bootstrap 90% CI (2,000 repeats, 10 sessions, seed 340) and DM with HAC lag 10
are supporting diagnostics, with blocks restricted to folds and no multiplicity correction.
They never change a gate. The proxy's daily close-to-close correlation with the SET
yardstick is construct-validity context only; it does not validate an intraday proxy
against an intraday index that is unavailable.

Hard checks: pinned sources/config/spec/code, exact population/folds and row keys,
finite matrices/predictions, D0 reproduction at 1e-12, no peer labels, cutoff
full/truncated and future perturbation equality, target-label independence, train-only
scaling, explicit development bounds, and deterministic numerical artifacts across
two runs. Run manifests may differ in timestamps/run IDs.

Write data/source evidence, frozen membership, predictions, pooled/per-fold metrics,
coverage, comparisons, construct validity, verification and run manifest. Retain all
failures and reruns under distinct directories. Report readiness before fitting.
M2 remains AWAITING_ACCEPTANCE until the owner accepts the resulting decisions.
