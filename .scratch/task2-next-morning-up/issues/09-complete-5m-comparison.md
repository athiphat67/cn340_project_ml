# 09: Complete the 5-minute comparison

**What to build:** Produce complete, independently retuned 5-minute results for both stocks and all five model families after the verified 10-minute stage.

**Blocked by:** 08 — Complete the 10-minute comparison.

**Status:** ready-for-agent

- [ ] Gate execution on the preceding full stage's successful completion and restoration evidence.
- [ ] Derive 5-minute inputs from the same M1 source, preserving common target/sample identities, splits and trading-time lookbacks.
- [ ] Repeat independent feature selection, full tuning budgets, fresh seeded training and eight-window validation for all ten stock/model combinations.
- [ ] Keep training-only preprocessing, 80% coverage, no raw-price filling and the default loss/threshold rules intact.
- [ ] Save and restore every fold bundle and include the new results in per-stock rankings and baseline comparisons.
- [ ] Record source/configuration/artifact fingerprints and honest stage status; stop on failure and do not score historical test.
- [ ] Complete the authorized full stage and update user-facing run/report documentation where necessary.
