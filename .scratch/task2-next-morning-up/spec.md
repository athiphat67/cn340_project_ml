# Predict next-session morning direction after today's close across five candle durations

Status: ready-for-agent

## Problem Statement

The researcher wants to predict whether the next trading session's price immediately before the lunch break will exceed that session's opening price. The current active Task 2 pipelines instead predict next-session final-close versus opening-price direction. Their targets, selected features, tuned parameters, loss-selection results and trained bundles cannot establish results for the new outcome.

The researcher also wants to compare MLP, Logistic Regression, HistGradientBoosting, Tatane CNN and Proposed CNN at 30-, 15-, 10-, 5- and 1-minute candle durations. Most current representations summarize daily data; merely changing an interval setting would leave several models' inputs effectively unchanged. A meaningful comparison needs intraday feature construction, matched daily samples and fixed trading-time horizons.

## Solution

Create a separate, reproducible Task 2 campaign for KBANK and ADVANC. On prediction date d, wait until today's complete session, including closing information, is available. Predict Up when the next observed trading session's 12:29 one-minute bar close exceeds that session's first recorded morning opening price, subject to the approved opening-time eligibility rule. Otherwise predict Not Up; equal prices are Not Up.

Construct the target once from the supplied one-minute release and reuse it across all candle durations. Independently select features, retune and train all five model families at each duration, in the order 30, 15, 10, 5 and 1 minute. Preserve their model architectures and default family-specific training recipes while adapting features to intraday candles. Use chronological development evaluation only and rank model/duration candidates separately per stock by mean validation balanced accuracy, then mean validation accuracy, then lower variation across validation windows.

## User Stories

1. As a researcher, I want to predict next-session morning direction, so that the outcome matches my intended prediction goal.
2. As a researcher, I want the next session's opening price to be the reference, so that Up describes that morning's open-to-pre-lunch movement.
3. As a researcher, I want equal opening and pre-lunch prices labeled Not Up, so that the strict greater-than rule is consistent.
4. As a researcher, I want predictions produced after today's close, so that all completed information from today can be used.
5. As a researcher, I want today's final closing information included, so that the earlier 16:00 information restriction does not silently remain active.
6. As a researcher, I want tomorrow's prices excluded from today's inputs, so that evaluation represents a prediction made before the outcome session.
7. As a researcher, I want tomorrow's opening and pre-lunch prices used only to resolve labels, so that supervised learning does not leak future prices into features.
8. As a researcher, I want the next observed trading session used as the Outcome date, so that weekends and holidays do not create calendar-day errors.
9. As a researcher, I want a session with an invalid outcome left unlabeled, so that the prediction is never silently reassigned to a later session.
10. As a researcher, I want KBANK evaluated separately, so that its selected model reflects its own history.
11. As a researcher, I want ADVANC evaluated separately, so that its selected model reflects its own history.
12. As a researcher, I want the designated local release used, so that the campaign uses the dataset I supplied.
13. As a researcher, I want every candle duration derived from the same one-minute source, so that different aggregation sources do not confound the comparison.
14. As a researcher, I want source files preserved and fingerprinted, so that the experiment can be reproduced without altering its inputs.
15. As a researcher, I want the morning close taken from the 12:29 bar ending at 12:30, so that afternoon observations cannot enter the target.
16. As a researcher, I want an opening observation within 09:55 through 10:00, so that a late first record is not mistaken for the session open.
17. As a researcher, I want strict target-price failures reported, so that exclusions remain visible.
18. As a researcher, I want MLP trained for the new outcome, so that the neural tabular candidate participates in the comparison.
19. As a researcher, I want Logistic Regression trained for the new outcome, so that a simple linear candidate participates.
20. As a researcher, I want HistGradientBoosting trained for the new outcome, so that a nonlinear tree-based candidate participates.
21. As a researcher, I want Tatane CNN trained with intraday-derived indicator images, so that its inputs actually respond to candle duration.
22. As a researcher, I want Proposed CNN trained with intraday-derived indicator/lookback inputs, so that it participates meaningfully in the timeframe comparison.
23. As a researcher, I want all five families evaluated at 30 minutes first, so that the baseline stage is complete before finer stages begin.
24. As a researcher, I want the full comparison repeated at 15, 10, 5 and 1 minute, so that I can compare progressively finer observations.
25. As a researcher, I want every family trained independently at every duration, so that weights and old winners are not carried across experiments.
26. As a researcher, I want hyperparameters retuned at every duration, so that each family can adapt to its new input representation.
27. As a researcher, I want the three tabular models to start from the same intraday feature candidates, so that Logistic Regression is not restricted to an unrelated daily-only pool.
28. As a researcher, I want feature selection learned separately within eligible training data, so that each model can select useful inputs without validation leakage.
29. As a researcher, I want fixed trading-time lookbacks across durations, so that finer candles do not silently shorten the available history.
30. As a researcher, I want lunch and overnight closures excluded from trading-time lookbacks, so that closed-market time is not treated as trading history.
31. As a researcher, I want completed earlier sessions available in full, so that known historical closing data is retained.
32. As a researcher, I want missing time slots preserved, so that sparse records do not compress indicator horizons.
33. As a researcher, I want nonempty partial candles retained without fabricated prices, so that ordinary source gaps do not automatically discard whole sessions.
34. As a researcher, I want insufficiently covered indicators marked missing, so that weak source coverage does not masquerade as a fully observed window.
35. As a researcher, I want imputation, scaling and supervised selection fitted only on training prefixes, so that future distributions and outcomes cannot influence fitting.
36. As a researcher, I want the same eligible daily sample identities and split boundaries across durations, so that performance differences do not arise from changing evaluation dates.
37. As a researcher, I want eight purged expanding development windows retained, so that temporal evaluation remains consistent with the existing protocol.
38. As a researcher, I want mean validation balanced accuracy to rank candidates first, so that performance across both classes drives selection.
39. As a researcher, I want mean validation accuracy to break balanced-accuracy ties, so that both requested metrics affect the ranking predictably.
40. As a researcher, I want variability and per-window results reported, so that a strong average cannot conceal unstable performance.
41. As a researcher, I want existing family-specific default losses preserved, so that this campaign does not add an unrequested loss-comparison experiment.
42. As a researcher, I want return-based training weights recalculated for the morning outcome, so that weights correspond to the new task.
43. As a researcher, I want appropriate development-only baselines, so that model scores have a meaningful reference.
44. As a researcher, I want historical-test outcomes excluded from selection and scoring in this campaign, so that the experiment remains focused on training and validation.
45. As a researcher, I want saved models restored and their predictions checked, so that reported scores are reproducible from delivered bundles.
46. As a researcher, I want fresh outputs, stage status and failure records, so that interrupted campaigns cannot appear complete or overwrite previous work.
47. As a collaborator, I want the new target and timing documented distinctly, so that older same-day and full-next-session experiments remain understandable.
48. As a collaborator, I want unrelated working-tree changes preserved, so that the campaign does not overwrite ongoing work.

## Implementation Decisions

- Use Prediction date for the completed session whose information produces the prediction and Outcome date for the following observed trading session. Introduce a distinct next-session morning Up term rather than silently redefining archived Next-session Up experiments.
- The user-approved target is strictly pre-lunch close on the Outcome date greater than that same session's open. Read the target prices independently from one-minute source data once, not from a duration-specific coarse bar. Require the 12:29 start-labelled minute and a first morning opening observation from 09:55 through 10:00 Bangkok. Require finite positive prices. Preserve the observed session calendar before eligibility filtering; an invalid next session must not be skipped.
- The last timing decision supersedes the earlier 16:00 prediction requirement. The information boundary is completion of today's entire session. Include completed closing records and use no records from later dates in today's features. Validate that the source day is complete rather than treating any last available row as proof of completion. The previously proposed five-minute freshness check relative to 16:00 no longer applies.
- A particular after-close wall-clock time was not separately approved. The earlier 17:00 suggestion is an operational option, not a replacement for verifying session completion. Any operational clock setting must be configurable and recorded.
- Use both stocks' one-minute Parquets from the designated release as immutable input. Existing supplied five-minute files are not an independent source for the duration comparison. Record data, configuration and implementation fingerprints.
- Build a separate campaign-level module with source loading/session validation, target construction, feature construction, estimator training, development comparison, prediction/restoration and reporting responsibilities. Reuse existing estimator adapters, neural architectures, train-only preprocessing, metrics, weighting and runtime interfaces when their contracts match. Avoid routing the new target through legacy validators that only accept earlier target families.
- Preserve old campaigns and their defaults. New source-derived data, detailed reports, predictions and bundles use fresh ignored output locations. Refuse accidental overwrite and record partial or failed stages accurately.
- Aggregate observed OHLCV into session-aware 30-, 15-, 10-, 5- and 1-minute candles. Do not merge observations across the lunch break or fabricate missing bars. Account for historical session-hour changes and record boundary/auction treatment consistently across durations. Preserve missing clock positions instead of using observed-row counts as elapsed trading time.
- Use a fixed trading-time axis for indicators. Scale baseline 30-minute periods by the ratio of 30 minutes to the selected candle duration; exclude lunch and overnight closures without compressing missing open-market slots. Validate equivalent nominal window spans across all durations and document partial-boundary behavior.
- Tatane retains its 21 indicator families at baseline periods 6 through 26, equivalent to 180 through 780 nominal trading minutes. Retain training-only selection of 225 values and the three-channel 15-by-15 image structure. Proposed retains eight indicator families at baseline periods 3, 5, 10, 20, 40 and 60, equivalent to 90, 150, 300, 600, 1,200 and 1,800 nominal trading minutes, with its one-channel eight-by-six structure. These are intraday adaptations rather than exact paper reproductions.
- The three tabular candidates share the existing fifteen-feature family's intraday adaptation as their starting pool. Convert rolling momentum, trend, oscillator, volatility and volume periods onto the same trading-time convention. Preserve session meaning for opening gap, opening-to-current-close return and session VWAP drift instead of blindly interpreting each candle's open as the session open. Opening-gap normalizers must use history available at the opening boundary. Record the feature formulas and all period mappings before fitting. The old stock-specific daily-only Logistic Regression pool is not the candidate pool for this campaign.
- Retain nonempty partial candles and leave empty slots missing. Require at least 80% coverage within an indicator's scheduled window, as well as its mathematical minimum observations; otherwise return a missing derived feature. Record the coverage denominator, missing-slot handling and calculation per indicator so gaps cannot be silently removed. Fit imputation only on each training prefix, handle all-missing training features explicitly, and never impute raw target prices.
- Freeze one common eligible daily sample set per stock across all models and durations. Preserve the released chronological 70/15/15 outcome-date boundary convention; freeze boundaries before the new quality and warm-up exclusions, and do not recompute them per duration. Record the exact boundaries, memberships, common sample hashes and exclusion reasons. No stock-to-stock date intersection is required.
- Retain eight purged expanding development windows over the first 85%, the existing 55% initial development prefix, chronological inner validation and established one-row purges. Every inner or outer training prefix must contain only outcomes already resolved by its prediction boundary. Never let a selection made from later development outcomes influence an earlier fold's fitted model.
- Independently redo feature selection, hyperparameter tuning and fitting for every stock/model/duration combination. Do not reuse old target winners, cached feature selections, tuned parameters, weights or fitted models. Baseline period mappings are fixed experiment settings, not an additional lookback search.
- Preserve existing tuning budgets: MLP and HistGradientBoosting each receive 50 trials per stock/model/duration, not 50 per outer fold; Logistic Regression retains its Standard/Quantile scaling and six-value regularization grid with training-safe backward selection; each CNN receives 20 trials per outer fold. Preserve existing search spaces, epoch caps, patience and seed policies unless a separately approved change is needed.
- Preserve MLP's weighted focal loss with gamma 2, weighted logistic loss and existing class weighting for Logistic Regression, weighted binary log loss for HistGradientBoosting, and default unweighted binary cross-entropy for both CNNs. Recompute return-based weights from pre-lunch close divided by session open minus one; re-anchor recency weighting independently within each fitted training prefix. Do not transfer prior per-stock weighted/unweighted CNN loss winners.
- Preserve family-specific threshold and preprocessing recipes: training-score median calibration for Logistic Regression, inner-validation threshold selection for MLP/HistGradientBoosting, and fixed 0.5 for the two CNNs. All reported validation metrics remain unweighted.
- Rank stock-specific model/duration candidates by arithmetic mean validation-window balanced accuracy, then arithmetic mean validation-window accuracy, then lower balanced-accuracy variation. Report all candidates and exact ties rather than inventing another unapproved superiority rule. Include per-window metrics, pooled metrics with clear labels, class counts, F1 and confusion matrices.
- Compare against training-majority and the last resolved morning-direction persistence baseline, using only information available at the prediction boundary. Preserve applicable existing same-input comparators without counting them as additional requested model families.
- Execute the five durations sequentially in the approved order; do not eliminate weaker families between stages. Require implementation verification and a bounded smoke run before full fitting. Stop on failure and retain diagnostic evidence rather than marking later stages complete. There are fifty requested stock/model/duration combinations, each with its own development evaluation.
- Use the existing Python 3.11 CUDA environment for neural fitting and the existing CPU estimators for Logistic Regression and HistGradientBoosting. Retain explicit device behavior, one GPU training worker and existing seed policies. No new dependency or system installation is planned.
- Reports and bundles must capture the target identifier, after-close information contract, source and sample identities, feature definitions, period mappings, coverage policy, split/fold boundaries, losses, thresholds, parameters, seeds, trial traces, baseline results, metrics, restoration verification and overall stage completion.
- Update Task 2's workflow documentation and the domain glossary for the new outcome/timing. Record the separate campaign and timing/representation trade-offs in a scoped architecture decision. Do not silently rewrite the meaning of archived experiments.

## Testing Decisions

- The user confirmed the public campaign entry point as the primary testing seam: one-minute sources through target/data preparation, the five model families, saved-model restoration and user-visible reports. Prefer observable outputs and invariants to private helper calls, implementation structure or exact internal call counts.
- Use focused lower-level tests only where necessary to establish target and trading-time boundary behavior accurately. Existing next-session target/cutoff audits, replacement-data builder/orchestration tests, paper-CNN future-invariance and train-only-selection tests, and saved-model restoration checks provide prior art.
- Test a small synthetic campaign with known next-session morning prices: strict greater-than, ties, missing/invalid prices, missing 12:29, late opening records, weekends, an invalid intermediate outcome session, and an unlabeled final prediction date. Assert that invalid sessions do not shift the Outcome date.
- Mutate tomorrow and later source prices and volumes: today's raw inputs and fitted preprocessing must remain unchanged, while tomorrow's target prices may intentionally change today's label. Mutating today's completed closing information must be allowed to affect today's inputs, proving that the superseded 16:00 restriction is absent.
- Test session-aware aggregation around lunch, historical afternoon-hour changes, auction/boundary records, partial and empty candles, and source immutability. Compare independently known OHLCV results and recorded exclusions rather than reimplementing the production calculation inside assertions.
- At the campaign boundary, verify identical labels, prediction/outcome identities, split memberships and outer evaluation dates across durations. Verify equivalent trading-time spans despite different candle counts, overnight/lunch exclusion, missing-slot preservation, coverage-threshold edges and insufficient-history behavior.
- Verify training-only imputation/scaling/selection and return-weight re-anchoring by changing held-out inputs/outcomes and checking that fitted training state does not change. Include all-missing feature handling and prevent warm-up exclusions from moving frozen split boundaries.
- Exercise all five estimator families through bounded fitting and restored-bundle prediction checks. Verify Tatane and Proposed retain their observable input contracts, and that changing candle duration can change every requested family's intraday-derived inputs.
- Verify ranking when balanced accuracy and accuracy disagree, accuracy tie-breaking, the subsequent stability comparison, and honest reporting of exact ties. Verify arithmetic fold means are distinguished from pooled metrics and historical-test metrics never enter ranking.
- Verify that a full run cannot claim completion with missing stock/model/duration combinations, reduced required tuning budgets, failed restoration, stale or mismatched provenance, failed stages, or incompatible bundles. Exercise failure handling through an injected executor or bounded runner rather than launching expensive full tuning inside unit tests.
- Run relevant new and existing tests, Python 3.11 imports and syntax checks represented in CI, documentation/link checks, whitespace checks and a final changed-file review. Dependency installation is unnecessary unless dependencies actually change; such a change requires separate scope approval.
- Smoke success proves execution and invariants only. The full fifty-combination campaign supplies train/validation performance evidence and must be reported separately from bounded tests. Historical-test scoring is not a verification step for this specification.

## Out of Scope

- Implementing or launching training merely as a consequence of publishing this specification. Implementation/campaign execution approval remains separate from this spec-publication request.
- Same-day targets, next-session full-day close targets, reversed inequalities, multiple predictions per session, or per-candle labels.
- Jia, Compact/Residual, spectral, GRU or other model families beyond the five requested candidates.
- Preserving daily-only inputs while presenting their repeated fits as a meaningful candle-duration experiment; changing the approved neural architectures or image dimensions.
- Warm-starting across durations, promoting only earlier winners, transferring old target/loss winners, adding a loss-comparison campaign, expanding search budgets or tuning lookback families beyond the fixed mappings.
- Historical-test scoring, tuning against test outcomes, claiming previously exposed dates are fresh confirmation, live orders, deployment or production refits.
- Fabricating raw prices, filling target prices, silently skipping an invalid outcome session, treating an observed-row count as trading time, or overwriting old data/model/report releases.
- Replacing the supplied feed with a new external provider, certifying official auction prices or traded-share volume, or resolving missing-trade versus missing-record provenance through unsupported assumptions.
- Dependency/framework changes, system installations, unrelated refactoring, commits, pushes, merges or repository-setting changes.

## Further Notes

- Design decisions were agreed in the grilling conversation on 27 October 2026. The final user correction explicitly selected prediction after today's close, allowing the entire completed day; it supersedes all earlier statements that today's post-16:00 prices must be excluded.
- The designated release is `D:\cn340_project_ml\master-1m-5m-ADVANC-KBANK-20261021`, with the two stock-specific Parquets in its `1m` subdirectory. Source coverage begins in April 2017 and ends on 21 October 2026. These are local historical sources, not evidence of a current market feed.
- Read-only inspection verified start-labelled one-minute bars with bar ends one minute later and no 12:30 source rows. Strict opening/12:29 eligibility gives 2,247 ADVANC and 2,257 KBANK outcome sessions before prediction-input and warm-up restrictions. Final usable development counts must be measured and reported.
- The source is broker-reported MT5 data normalized to Bangkok. Original timezone evidence is absent, volume is not certified SET traded-share volume, and absent minutes are not certified as either no trades or missing records. The opening price is the first recorded eligible morning open, a source proxy rather than a certified official auction price.
- SET's published trading-hours information establishes the 12:30 morning endpoint and randomized 09:55–10:00 morning open. Its March 2024 announcement records the afternoon schedule change effective 25 March 2024. Reference: https://www.set.or.th/en/market/information/trading-procedure/trading-hours and https://www.set.or.th/en/market/news-and-alert/newsdetails?id=86864800&symbol=SET .
- The existing glossary and early next-session ADR describe older close-to-close outcomes, while active workflow documentation uses full-next-session open-to-close outcomes. Neither describes this new morning target. Document the new campaign distinctly and preserve prior experiment interpretation.
- The existing environment was inspected successfully: Python 3.11.9, CUDA available, NVIDIA GeForce RTX 3060 Laptop GPU. No implementation tests, smoke campaign or full new-target training have been run during specification synthesis.
- GitHub CLI access could not resolve `athiphat67/cn340_project_ml` for the signed-in account. The repository's issue-tracker instructions document local Markdown publication as the fallback. This specification is therefore published locally with Status: ready-for-agent; no GitHub issue was created. The skill-specified ready-for-agent state and an existing local specification establish the triage vocabulary despite the tracker document's absent companion label file.
- Publishing this specification does not change application behavior, model artifacts, target defaults or documentation elsewhere. Existing modified and untracked work remains user-owned.
