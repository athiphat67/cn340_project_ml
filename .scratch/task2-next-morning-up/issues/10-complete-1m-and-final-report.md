# 10: Complete the 1-minute comparison and final report

**What to build:** Finish the independently tuned 1-minute stage and deliver a verified comparison of all fifty stock/model/duration combinations, with complete reproducibility and validation evidence.

**Blocked by:** 09 — Complete the 5-minute comparison.

**Status:** ready-for-agent

- [ ] Gate the final full stage on successful verified completion of the 5-minute comparison.
- [ ] Use the original one-minute observations with missing clock slots retained; preserve the same target prices, samples, boundaries and fixed horizons as all earlier stages.
- [ ] Independently select, retune and train all five families for both stocks using the complete family-specific budgets and seed policies.
- [ ] Verify saved-model restoration and artifact/source/configuration hashes across all fifty requested combinations before claiming full completion.
- [ ] Rank candidates separately per stock by mean validation balanced accuracy, then mean validation accuracy, then lower variation; preserve exact ties.
- [ ] Report per-window and pooled metrics distinctly, class counts, F1/confusion matrices, baselines, selected settings, excluded dates/reasons and provenance limitations.
- [ ] Run the relevant full test suite and repository checks, complete standards/spec review and account for every changed file while preserving unrelated work.
- [ ] Keep historical-test scoring, production refits and live orders outside scope; publish honest partial/failure status if any required stage is unfinished.
- [ ] Complete execution only under the campaign authorization; report what was committed and any remaining limitations.
