# Task 2 spectrogram-only CNN experiment

Status: ready-for-agent

## Problem Statement

The researcher wants to test whether a CNN can learn features directly from stock spectrograms and predict Next-session Up better than the 0.5 chance reference. The existing next-session experiment uses tabular features and other model families, so it does not establish whether spectrogram-only CNN inputs are useful.

The new experiment must remain independently valuable even if the existing experiment achieves better accuracy. ADVANC must use only ADVANC observations and KBANK only KBANK observations. Replacing the saved datasets or silently dropping dates would undermine the comparison and violate the researcher's requirement to reuse the exact existing train and validation data.

## Solution

Deliver a separate, reproducible comparison of a compact 2D CNN and a small residual 2D CNN. Each stock is modeled independently using only a single-channel log-power spectrogram of its own cutoff-visible log returns. Both networks learn their features directly from spectrograms, without tabular features, peer inputs or combination with the existing models.

Reuse the established daily row identities, Next-session Up targets, outcome-date split assignments and eight purged expanding development windows. Within each outer-training prefix, use chronological inner validation with a newly approved one-row inner purge. Give each architecture and stock 50 Optuna trials per outer fold to select the 20- or 60-session lookback and bounded model/training settings. Retain existing sample weights and focal loss, and classify at a fixed 0.5 score threshold.

Report each stock and architecture separately. The selected CNN counts as observed above-chance research success when its mean unweighted outer-development balanced accuracy is strictly greater than 0.5. Report uncertainty and fold variability without equating this criterion with statistical significance, paper-trading eligibility or permission for live orders. Preserve all previous experiment results and model selections.

## User Stories

1. As a Task 2 researcher, I want a separate spectrogram experiment, so that its results remain useful even when the existing experiment performs better.
2. As a Task 2 researcher, I want ADVANC modeled from ADVANC alone, so that its CNN does not depend on KBANK information.
3. As a Task 2 researcher, I want KBANK modeled from KBANK alone, so that its CNN does not depend on ADVANC information.
4. As a Task 2 researcher, I want the CNN to learn features directly from spectrograms, so that the experiment measures a spectral representation rather than handcrafted tabular inputs.
5. As a Task 2 researcher, I want both a compact CNN and a small residual CNN evaluated, so that the architecture choice has development evidence.
6. As a reviewer, I want both architectures to use identical eligible observations and folds, so that differences are attributable to the candidates rather than sample selection.
7. As a reviewer, I want original train and validation files preserved, so that the experiment cannot alter the existing work.
8. As a reviewer, I want row identities and outcome-date assignments checked against the established dataset, so that reusing a percentage split cannot disguise different observations.
9. As a reviewer, I want Next-session Up to retain its official-close comparison and tie policy, so that the new experiment answers the same prediction question.
10. As a reviewer, I want prediction dates and outcome dates reported distinctly, so that the horizon and information boundary are auditable.
11. As a reviewer, I want current-session input prices restricted to the completed canonical bars available at the cutoff, so that label prices cannot become features.
12. As a researcher, I want 20- and 60-session histories evaluated on the same prediction dates, so that Optuna can compare lookbacks fairly.
13. As a reviewer, I want insufficient history or invalid bars to stop the workflow with specific evidence, so that observations are not silently removed or filled from the future.
14. As a researcher, I want numeric log-power spectrograms rather than rendered chart images, so that plotting conventions do not become unintended model inputs.
15. As a reviewer, I want the loss of directional sign in power spectra documented, so that an inherent representation limitation is visible.
16. As a researcher, I want Optuna to select bounded model and training settings, so that the comparison is not restricted to arbitrary untuned defaults.
17. As a reviewer, I want equal trial budgets for both architectures, so that one is not favored through more tuning opportunities.
18. As a reviewer, I want tuning confined to each outer fold's inner partition, so that reported outer results are not used for parameter selection.
19. As a reviewer, I want a one-row inner purge and explicit label-availability checks, so that training does not use an outcome unavailable at the first inner-validation cutoff.
20. As a reviewer, I want preprocessing fitted on training tensors only, so that validation distributions cannot alter learned normalization.
21. As a researcher, I want the existing recency/return-magnitude weights and focal loss retained, so that the primary experimental changes are the representation and architecture.
22. As a reviewer, I want validation metrics unweighted, so that the reported score represents the evaluated sessions rather than training priorities.
23. As a researcher, I want a fixed 0.5 classification threshold, so that threshold search is not another changing factor.
24. As a reviewer, I want fresh seeded fits and training-state isolation, so that model state cannot pass between folds or stocks.
25. As a researcher, I want results for the existing three seeds, so that apparent improvements are not based on a favorable initialization alone.
26. As a researcher, I want mean and worst-fold balanced accuracy, ordinary accuracy, F1, ROC AUC and confusion matrices, so that aggregate performance does not hide weak periods or class behavior.
27. As a reviewer, I want uncertainty and the chance reference included, so that a small observed improvement is not presented as proven predictive ability.
28. As a researcher, I want success assessed separately for each stock, so that one stock's strong result cannot hide another's failure.
29. As a reviewer, I want architecture selection based only on development results, so that the exposed historical test cannot choose the winner.
30. As a reviewer, I want reproducible experiment provenance and standalone outputs, so that the CNN results can be inspected without overwriting previous work.
31. As a maintainer, I want reusable scripts or modules and configuration, so that notebooks are not the only way to run the experiment.
32. As a reviewer, I want a lightweight synthetic end-to-end check, so that workflow correctness can be verified without executing a full tuning campaign.
33. As a researcher, I want failed or inconclusive runs recorded explicitly, so that a run is not declared successful merely because its best score exceeds 0.5.
34. As a maintainer, I want this research result kept separate from deployment eligibility, so that an exploratory success cannot enable orders or replace existing deployment gates.

## Implementation Decisions

- Build one isolated spectrogram experiment package with a callable comparison workflow and configuration. Separate loading, representation construction, target/row metadata, model fitting and evaluation internally while exposing one high-level comparison entry point.
- Reuse the canonical data loader, session grid, established next-session dataset metadata, target builder and development-fold construction. Existing tabular feature computation may establish the reference eligible row universe, but tabular values must never enter CNN tensors or fitted states. Avoid copying shared target, split, weighting or metric implementations.
- Preserve all original dataset contents, hashes and ordered eligible row identities. Preserve the established 70/15/15 outcome-date memberships and the eight outer folds. The first 55% of development initializes the training prefix; eight disjoint outer blocks evaluate the remaining development rows; each outer boundary retains its existing one-row purge.
- Keep ADVANC and KBANK independent. Their original split boundaries differ and must not be pooled. Current files yield 1,406 train plus 341 validation rows for ADVANC, and 1,398 train plus 341 validation rows for KBANK. Verify identities, not counts alone; both begin with prediction date 2017-07-20 and outcome date 2017-07-21.
- Preserve Next-session Up: the following trading session's final close must be strictly greater than the current session's final close. Ties are Not Up; missing reference or outcome closes remain unlabeled. Retain the distinction between prediction date and outcome date.
- Preserve the 16:00 Asia/Bangkok prediction cutoff and current-session bars through the canonical 15:30 bar. Do not include the current final-close label bar. Use the same ten cutoff-visible canonical bars in each historical input session; historical context remains within the modeled stock and available before prediction.
- Represent each sample as one channel of log-power STFT values computed from consecutive cutoff-visible log returns. Use the modeled stock only. Do not include signed auxiliary features, indicators, peer-stock channels, tabular-model scores or engineered feature-selection outputs.
- Fix the initial transform to a 32-observation Hann window, hop 8, one-sided transform, no boundary padding, no segment demeaning and log-one-plus-power. Optuna selects between 20 and 60 accepted-session lookbacks. The resulting arrays contain 17 frequency bins and respectively 22 or 72 time frames from 200 or 600 returns, with one earlier close needed for the first return.
- Build each transform from a bounded historical input rather than transforming complete history and cropping. Treat the input axis as trading-observation order, not elapsed-time uniform sampling. Do not synthesize bars during market closures or future-fill missing observations. The accepted power-only representation cannot distinguish global return sign inversion; record this limitation rather than adding another input.
- Use a compact CNN with three convolution blocks and global average pooling as one family, and a small residual CNN with global average pooling as the challenger. Start from the researched 16/32/64-filter compact configuration, but permit bounded capacity and training settings to be selected by Optuna. Train both families from scratch; use the existing approved neural runtime without introducing a new framework.
- Make search bounds and all changeable experiment values explicit configuration. Keep the transform type, stock isolation, target, cutoff, fixed classification threshold and loss family outside the search space. Record actual parameter counts and frozen search bounds in every result.
- Run an independent study for each stock, architecture and outer fold, with 50 trials per study. This is a maximum of 1,600 trial attempts across two stocks, two architectures and eight folds. The 20/60 lookback is a trial parameter, not a second separate 50-trial study. Record completed, failed and pruned trials; fail a study with no valid completed trial rather than substituting an undocumented default.
- Reserve the latest 15% of each outer-training prefix for chronological inner validation, then purge the last inner-training row. Preserve inner-validation row identities and outer-fold assignments. Require all remaining inner-training outcomes to be available before the first inner-validation prediction cutoff. Keep this correction local to the CNN workflow rather than altering the previous experiment.
- Fit normalization on purged inner-training tensors during tuning. Select parameters and stopping epoch count using inner-validation balanced accuracy at the fixed 0.5 decision threshold. Refitting for outer scoring uses fresh model state and normalization fitted on the complete permitted outer-training prefix, with settings and epoch counts already frozen.
- Retain sample weights based on absolute next-session return and exponential recency decay, re-anchored to the relevant training endpoint, and weighted focal loss with gamma 2. Zero-return rows retain the existing zero training weight while remaining in unweighted evaluation. Target values and weights are supervision, never extra spectral channels.
- Use the existing seeds 42, 43 and 44 for candidate stability assessment. Freeze a common seed policy for tuning and outer fitting before results are observed. Produce seed-level metrics and the corresponding three-seed averaged sigmoid-score predictions; the sigmoid score is not asserted to be a calibrated probability.
- Apply the fixed 0.5 threshold identically during tuning and reporting, using the existing binary decision convention. No threshold optimization, calibration or transfer across refits is permitted. Unweighted outer metrics include balanced accuracy, ordinary accuracy, F1-Up and macro-F1, ROC AUC, confusion counts and evaluated dates.
- Rank the two architectures separately for each stock with the existing development consistency-first rule: worst fold, mean balanced accuracy, lower variability, ROC AUC and simplicity. Apply a documented deterministic final tie-break if necessary. Distinguish this ranking from the user-defined success criterion: the selected CNN's mean balanced accuracy across the eight outer blocks must be strictly above 0.5.
- Report fold scores, seed sensitivity and uncertainty alongside observed success. Reuse existing chronological moving-block-bootstrap conventions where applicable and document whether an interval concerns pooled outer predictions or the mean fold statistic; do not conflate those quantities. A point estimate above chance remains a research criterion even if its interval includes 0.5.
- Never use outer-validation labels for study continuation, parameter changes, epoch selection or normalization. Aggregate outer results may select the architecture as in the existing development protocol, but those already-used development results are not a new final holdout.
- Keep the exposed historical test outside this comparison's scoring, selection and success assessment. Neither full-history refitting nor live-order prediction is required by this spec. Previously selected models, reports and deployment gates remain unchanged.
- Produce independent comparison summaries and reproducibility records for both architectures and stocks, including the original data identities/hashes, row and fold dates, transform parameters, search bounds and trials, seeds, normalization provenance, weight/loss settings, epoch counts, actual model sizes, fixed threshold, metrics and observed-success flag. Store generated studies and model states under existing artifact-ignore conventions.

## Testing Decisions

- Confirmed primary seam: the public experiment comparison workflow, supplied with a small chronological canonical-bar fixture and explicit lightweight trial/epoch limits. Use that single high-level seam for integration and mutation checks rather than exposing private convolution or optimizer helpers solely for tests. The user confirmed this testing boundary on 2026-10-14.
- Good tests assert externally observable row identities, classifications, error behavior, provenance and reports. Avoid asserting layer implementation order, optimizer call sequences or duplicated transform internals.
- Modules covered through the workflow are reference dataset assembly, spectrogram construction, local inner partitioning, neural candidate adapters, fitting/evaluation and reporting. Reuse existing interfaces and fixture conventions wherever possible.
- Prior art: existing next-session dataset tests use synthetic canonical intraday bars; target tests cover next-trading-session alignment, ties and missing closes; expanding-window tests verify exact fold geometry and exclude test rows; structural leakage tests mutate source bars to prove cutoff invariance. Extend those externally visible patterns for the new experiment.
- On actual saved inputs, verify original hashes and exact equality of prediction dates, outcome dates, targets, split memberships and outer-fold row identities with the reference dataset. Check both lookbacks cover every eligible development row. Treat these as data-contract checks, not model-performance tests.
- Through the workflow, independently mutate the other stock, current post-cutoff bars and later future bars. Require identical modeled-stock tensors and unchanged earlier fitted decisions under the same seed. A pre-cutoff control mutation must affect the relevant tensor, so a vacuous invariance implementation cannot pass.
- Mutating label closes may change target values or training weights but must not place those values in spectrogram tensors, including later tensors built from historical cutoff-only bars. Preserve Next-session Up ties, missing-label behavior and prediction/outcome date alignment.
- Verify the additional inner purge excludes only the boundary inner-training example and that all retained labels resolve before first inner validation. The original saved rows, outer training prefixes and outer validation blocks must remain unchanged.
- Perturb inner-validation observations and verify training-only normalization provenance remains unchanged; their effect on legitimate inner tuning is allowed. Perturb outer outcomes and verify that fold's frozen parameters, stopping epoch counts and training preprocessing remain unchanged while evaluation metrics may change.
- Verify report metadata records 50 trials as the full-run budget, the actual study outcomes, lookback choices, fixed threshold and seed policy. Lightweight test overrides must be explicit and must not be reported as a completed full experiment.
- Verify fixed-threshold classifications from controlled scores, arithmetic correctness of unweighted metrics, separate per-stock success, and deterministic architecture ranking. A mean exactly equal to 0.5 must not pass the strictly-above-chance criterion.
- Require finite tensor values and scores, clear errors for insufficient history or invalid prices, exact tensor-shape reporting and reproducible seeded smoke results on the same environment. CPU/GPU numerical identity is not required.
- Verify generated outputs are isolated from previous experiment outputs. Failure paths must not overwrite original datasets or mark an incomplete study successful.
- Run appropriate Python 3.11 import/syntax checks, targeted workflow tests and the repository's applicable CI checks during implementation. Record full real-data runs separately from fast correctness tests; no performance claim can be made until training is actually completed.

## Out of Scope

- Modifying the previous architectures, their winners, their reports, target definitions, saved split files or deployment gates.
- Peer-stock inputs, pooled or multitask stock models, signed auxiliary inputs, handcrafted indicators, existing tabular features as model input, or combinations with another architecture.
- Backward elimination or manual spectral-feature selection; the CNN learns its representation directly.
- Alternative wavelet or real/imaginary transforms, raw-return 1D CNNs, pretrained vision/audio networks, large model families or a new ANN framework.
- Changing the weighted focal-loss family, optimizing thresholds, modifying the outer evaluation protocol or using the exposed historical test for scoring or tuning.
- Rebuilding datasets, silently removing dates, repairing missing bars through future data, retraining old baselines or creating new data contracts.
- Live market ingestion, automatic orders, trading profitability claims, transaction-cost evaluation, final unseen-forward evaluation and refitting on the full historical period.
- Implementation tickets, source-code changes, dependency installation, training, commits, pushes or remote repository changes during preparation of this specification.

## Further Notes

- The researcher confirmed these decisions through the grilling session on 2026-10-14. [The research note](../../docs/research/cnn-spectrogram-architecture.md) contains source references and the accepted limitations.
- A read-only Python 3.11 check confirmed complete 20- and 60-session inputs for all 1,747 ADVANC and 1,739 KBANK development rows. This checks history availability only; implementation must repeat provenance and row-equality checks on its actual inputs.
- [The domain glossary](../../CONTEXT.md) defines Next-session Up, prediction date and outcome date. [ADR 0001](../../docs/adr/0001-next-session-up-target.md) establishes the target and cutoff. [ADR 0003](../../docs/adr/0003-next-session-development-calibration-and-deployment-gate.md) supplies the current eight-window development and deployment constraints; ADR 0002 is superseded.
- The new mean-above-0.5 research criterion is intentionally less strict than ADR 0003's paper-trading gate. Fixed-threshold CNN scoring is also distinct from that ADR's same-fitted-model median calibration for Logistic Regression. These are experiment-specific decisions; they do not amend the existing architecture or grant paper-trading/live-order eligibility.
- [The issue-tracker guide](../../docs/agents/issue-tracker.md) describes local Markdown publication when GitHub access is unavailable. GitHub read operations for the configured repository failed during spec preparation, so no remote issue or label was created. The user confirmed the testing seam, and local triage is recorded as Status: ready-for-agent.
- Primary-source research supports compact convolutional and residual designs as candidates, not a guarantee of above-chance stock prediction. An unsuccessful but correct, reproducible comparison is still a valid research result.
