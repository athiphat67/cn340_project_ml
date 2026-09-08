# 02: Enforce chronological partitions and structural leakage gates

**What to build:** Provide the shared chronological data protocol and an executable structural leakage audit. The protocol must create the agreed expanding outer folds and inner decision splits, anchor training weights to the relevant training end, trace feature inputs to raw timestamps, verify label timing and day alignment, and stop downstream modeling when a structural gate fails.

**Blocked by:** None (can start immediately).

**Status:** resolved

- [x] The three outer folds train on the first 70%, 75%, and 80% of the full history and validate on the immediately following disjoint 5% blocks.
- [x] The reserved final 15% is excluded from every development fold and is not exposed through development workflow outputs.
- [x] Each outer-training prefix has a chronological inner-validation tail equal to the agreed 15% of that prefix, with no overlap or reversed dates.
- [x] Recency weights are calculated relative to the applicable training-end date and remain unchanged when later validation dates are added or altered.
- [x] The audit traces every assembled feature to raw 10-minute observations strictly before the label-bearing closing interval.
- [x] Mutating any bar at or after 16:00 leaves all feature values unchanged within the defined tolerance, while an appropriate pre-cutoff control mutation changes an expected feature.
- [x] Target values are traced to the later closing bar and align with the correct symbol and trade date across warmup and split boundaries.
- [x] A deliberately contaminated fixture fails with actionable gate evidence and prevents the modeling callback from running.
- [x] A valid fixture produces machine-readable and human-readable passing evidence.

## Answer

Added exact expanding-fold and chronological-inner-split primitives, training-end weight reanchoring, raw timestamp lineage, pre/post-cutoff mutation controls, target timing/alignment gates, and fail-fast orchestration.
