# Dual-metric next-session morning experiments

This separate experimental profile predicts **Next-session morning Up** after
the completed Prediction date: the next observed session's 12:29 close is
strictly greater than its eligible morning open. Ties are Not Up. Tomorrow's
prices are labels only. The original morning campaign and its default recipes
remain available through the same public campaign entry point.

See the [spec](../../../.scratch/task2-cnn-dual-metric-improvement/spec.md),
[research](../../../docs/research/next-morning-cnn-dual-metric-improvement.md),
[source/target contract](../noon_arch/README.md) and
[selection decision](../../../docs/adr/0005-frozen-ensemble-dual-metric-morning-experiments.md).

## What changes

Success requires both unrounded arithmetic mean window metrics to exceed all
applicable frozen and refreshed baselines: training-majority direction, latest
resolved morning direction and regularized matching-input Logistic Regression.
The strongest reference can differ for balanced accuracy and ordinary accuracy.
Standalone historical tabular Logistic Regression is an additional benchmark.
Blends receive a comparator on their combined CNN/tabular information. Frozen
comparator probabilities are restored from verified old bundles where available;
aggregate-only references are marked unpaired rather than reconstructed from
confusion matrices.

Inside each outer training prefix, reserve the last 15% for decision selection
and purge the preceding row. Split the remaining prefix again, reserving its
last 15% for hyperparameter/epoch selection with another purge. Fit preprocessing
and trial networks on the earlier subset; choose parameters and epochs on the
selection block. Refit fresh ensembles and preprocessing on the fitting prefix,
then choose thresholds on the later decision block for that exact ensemble.
There is no further refit. Actual Outcome/Prediction-date inequalities and both
true classes are checked at every inner boundary.

The threshold grid is 0.10 through 0.90 by 0.02, including 0.5. Prefer settings
with both margins positive, then the larger minimum margin, balanced accuracy
and accuracy. Threshold ties favor proximity to 0.5 and then the lower value;
trial/epoch identifiers break remaining selection ties deterministically.
Infeasible settings remain labeled infeasible. Selection-block thresholds never
transfer to the refitted model. Baseline Logistic Regression chooses C and its
decision threshold against the two nonlearned baselines, not against itself.
Frozen outer scores enter reporting only, never an inner tuning objective.

## Stages and budgets

Each stage executes KBANK and ADVANC independently at 30, 15, 10, 5 and 1 minute,
with fresh tuning at every duration. All candidates participate regardless of
their outer scores.

1. **original:** Tatane and Proposed, unchanged architectures with the new
   selection/decision procedure and a default-0.5 control from the same ensemble.
2. **heads:** Tatane heads of 16 and 32 units, keeping indicator selection and
   input layout unchanged; compare with the original 100-unit head.
3. **temporal:** causal residual CNN, widths 16/32 and depths 2/3, using a fixed
   1,800-trading-minute history of candle return, range, log volume per minute,
   coverage, duration, phase boundaries, wall-clock gaps, time of day and a slot
   mask. Fit per-channel normalization on earlier data and append missingness.
   Dilations derive from configured minute offsets; actual candle support and
   phase-boundary partial candles are recorded rather than claiming identical
   raw support across different candle widths. Low-coverage histories have price/
   volume features masked, retaining their daily identity and coverage signals.
4. **blends:** frozen CNN plus a new unweighted regularized Logistic Regression
   on the existing fifteen tabular features. Test weights 0.25/0.5/0.75; choose
   weight and threshold only on the decision block. Report all fixed-weight and
   unblended controls, without choosing a weight from outer results. Exact
   duplicate union-input columns are identified on training data only.

Full mode uses eight outer windows, 20 trials per neural variant/stock/duration/
window, BCE, AdamW, at most 100 epochs, patience 10, tuning seed 42 and final
seeds 42/43/44. The five neural variants give **50 CNN records, 400 neural outer
fits and 8,000 tuning trials**. The five selected blend procedures give another
**50 records and 400 restored composite bundles**, reusing verified frozen base
fits within each fold. Fixed-weight/default-threshold controls do not add neural
training. Logistic Regression searches C=0.01/0.1/1/10 separately on earlier data.

## Run and verify

From the repository root, using the existing Python 3.11 GPU environment:

```powershell
$env:PYTHONPATH = "$PWD\src\task2"
$morningPython = "$PWD\src\task2\spectral_v2_arch\.venv\gpu\Scripts\python.exe"
& $morningPython -B -m pytest src/task2/dual_metric_arch/tests -q -p no:cacheprovider
& $morningPython -u -B -m noon_arch.run_campaign --config src/task2/campaigns/noon_dual_20261030/config.yaml --smoke
& $morningPython -u -B -m noon_arch.run_campaign --config src/task2/campaigns/noon_dual_20261030/config.yaml
```

Use an explicit fresh output path to repeat a run. Existing directories are
refused. Smoke mode uses one fold/trial, two epochs and seed 42 and cannot claim
full performance completion. CPU verification is available through the existing
device option. There is no dependency or framework addition and no automatic
historical-test evaluator.

The configuration can declare a named subset of ordered stages. Blend execution
requires its base stages in the same run. A full-budget stage subset reports
stage completion; full-spec completion requires the complete declared stock,
duration, variant and stage universe. Technical failures stop dependent work;
negative performance results do not stop finer durations. Existing runs are not
resumed or overwritten automatically.

## Artifacts and interpretation

Ignored reports contain the manifest/status, resolved configuration, runtime
versions, source hashes, exact runtime source snapshot, sample identities,
exclusions, temporal-support audits, trial/epoch histories, model/decision state,
baseline predictions, fresh fold bundles and verified within-run base caches.
The runtime snapshot includes pre-existing shared-module changes for reproducible
evidence without committing that unrelated work. Source and implementation hashes
are checked before completion.

The summary separates CNNs and blends. Detailed records include both margins,
binding baselines, eight-window and pooled metrics separately, class recalls,
Up precision, true/false Up calls, ROC-AUC, log loss, default/fixed-weight controls,
partition dates and fitting counts. Paired noncircular moving-block diagnostics
recompute equal-window means and baseline maxima with 10,000 replicates, seed
42, five-session blocks and ten/twenty-session sensitivity. Degenerate replicates
and unpaired comparisons are visible. These intervals condition on fitted models
and omit training/selection/multiplicity uncertainty; they are not confirmation.

Source opening prices/volume and timezone/missing-record provenance retain their
existing limitations. Viewed development and historical market dates do not become
independent because the target or architecture changes. A restored development
bundle is not deployment approval, and no architecture is guaranteed to beat the
baselines on both metrics.
