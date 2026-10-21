# Three paper-inspired CNNs on GPU

## Current target and execution

The active target is `Up(d) = final_close(d+1) > open(d+1)`, where
`d+1` is the next observed trading session. Prediction remains at 16:00
Bangkok on `d`, with completed bars through 15:30. Both tomorrow prices
are labels only; neither enters today's inputs. Ties are Not Up; missing
next-session prices remain unlabeled without skipping to a later session.

This corrected contract supersedes target descriptions in the archived
research specifications linked below. Architectures, representations,
train-only preprocessing, chronological split boundaries, folds, losses
and tuning budgets are preserved. Existing outcome-date memberships are
reused where prices are valid; label values and return weights change.

Neural training and refits default to explicit CUDA, with no silent CPU
fallback. Use the existing Python 3.11 GPU environment. New outputs are
under `reports/next_session_open_close` and
`artifacts/next_session_open_close` (plus existing device/run subfolders).
Old results, weights and incompatible references are not reused.
Historical-test scoring remains outside these CNN development workflows.


This isolated Task 2 package implements Jia-style spectral, Tatane-style
indicator-image and proposed indicator/lookback CNNs. They predict the existing
next-session open-to-close Up outcome separately for KBANK and ADVANC. No earlier experiment,
raw data, shared dependency, split boundary or deployment gate is changed by the target correction.

These are documented adaptations, not exact reproductions of incompletely
specified papers. Read the [frozen experiment specification](../../../docs/research/three-cnn-experiment-spec.md)
for definitions and limitations. In particular, their input families differ;
this first comparison measures whole pipelines, not architecture in isolation.

## Environment

Use the existing Python 3.11 CUDA environment. Its dependencies are already
declared in the sibling [GPU requirements](../spectral_v2_arch/requirements_gpu.txt).
No new package, environment, driver, framework or system installation is needed.
The default device is explicitly CUDA. Unavailable CUDA raises an error; there
is no silent CPU fallback. CPU is an explicit verification option.

Run from the repository root:

```powershell
$env:PYTHONPATH = "$PWD\src\task2"
$gpuPython = "$PWD\src\task2\spectral_v2_arch\.venv\gpu\Scripts\python.exe"
& $gpuPython -B -m paper_cnn_arch.run_comparison --audit-only
& $gpuPython -B -m paper_cnn_arch.run_comparison --smoke
& $gpuPython -B -m pytest src/task2/paper_cnn_arch/tests -q -p no:cacheprovider
```

Smoke runs exercise all six stock/model combinations: one outer fold, one
tuning trial, at most two epochs and one refit seed. They verify execution,
not statistical significance or predictive improvement.

The full campaign is a separate, explicitly invoked run after approval:

```powershell
& $gpuPython -B -m paper_cnn_arch.run_comparison --full
```

It performs 20 trials x 3 models x 2 stocks x 8 outer folds = **960 tuning fits**,
then 3 seeded outer refits for each combination = **144 refits**, plus inner
Logistic Regression selection and outer baseline fits. Epochs are capped at
100 with patience 10. One process trains one model at a time on the 6-GiB GPU.
FP32 and deterministic convolution settings are retained. Batches of 32/64 and
bounded inference keep data transfers manageable. Runtime must be profiled on
the implemented models; old campaign timings are not an ETA.

Every invocation creates fresh ignored `reports/<device>/<run-name>` and
`artifacts/<device>/<run-name>` directories. `--run-name` can provide a simple
unique directory name. Existing names fail rather than overwrite. Interrupted
runs retain completed fold JSON/bundles but automatic resume is not implemented.
`--config` accepts a separate YAML using the same validated contracts.

## Inputs and learning

- Jia: 20/60 cutoff-visible sessions, log-power STFT, 16 triangular frequency
  bands, then train-fitted per-band normalization and fixed frequency weights.
- Tatane: 441 causal OHLCV indicator/period candidates, training-only median
  imputation and scaling, training-label ANOVA/MI selection of 225 values,
  sorted feature indices, 15x15 reshape and identical copies in three channels.
- Proposed: eight close-based indicators at six lookbacks, using official-close
  history only through the preceding session; 1x8x6 input with cell-wise scaling.

All models use unweighted binary cross-entropy, a fixed 0.5 score threshold and
fresh fitting at each boundary. Early stopping selects epochs on inner
validation balanced accuracy. Refits use only that selected epoch count;
outer outcomes are not passed to the trainer. Fold baselines are training
majority, the last official direction available at the cutoff, and Logistic
Regression using the same corresponding input/selection family. Logistic
Regression chooses C (and Jia context) on inner validation independently.

Original eligible dates, outcome-date split assignments, eight expanding folds
and one-row inner/outer purges are retained. No date is silently dropped to
resolve warm-up NaNs. Imputation fits each training prefix only. The historical
test file may be read by existing reference/provenance helpers; its predictions
are never constructed or scored by this package's comparison.

## Outputs and interpretation

Each run records a configuration/source/data fingerprint, exact date identity,
every tuning trace, refit seeds and losses, model sizes, CUDA allocation,
selected features, predictions, baseline scores and saved-model checksums.
Restored models are independently run against the saved outer inputs and
checked numerically. Source or input changes during a run prevent completion.

`SUMMARY.md` inside the ignored run directory reports fold metrics, pooled
balanced-accuracy intervals and paired improvements against each baseline.
The five-day moving-block bootstrap keeps truth/model/baseline aligned. Its
95% intervals describe pooled predictions, not mean fold BA. Repeatedly viewed
development data and six stock/model comparisons make these descriptive,
uncorrected intervals; none is fresh independent confirmation.

The included [verification record](VERIFICATION.md) describes checks actually
executed during implementation. No complete campaign, production refit, orders,
commit, push, merge or remote action is implied by implementation verification.

## Separate historical-test evaluation

The approved shared [historical evaluator](../historical_test_scoring.py) runs
after all full campaigns. Each candidate's final parameters, Jia lookback and
epoch count come from its last development fold's inner validation and are
frozen before test inputs are constructed. Preprocessing, including Tatane's
supervised selection, fits only development rows with outcomes strictly before
the first test prediction. Boundary labels that are still unresolved are
purged; all original test dates remain. Three fresh seeds train on CUDA at
fixed epoch counts, with no test labels passed into fitting and threshold 0.5.

The same-input Logistic Regression comparator keeps its own last-inner-selected
C and Jia context; its preprocessing is also refitted on the eligible
development prefix. Development-majority and available previous-direction
baselines are reported as well. Test scores never change these choices.
Saved-model restoration, input hashes, frozen decisions and per-row predictions
are verified and recorded. The previously exposed historical period provides
descriptive reporting, not independent confirmation or live-order approval.

See the [base CNN instructions](../cnn_arch/README.md#separate-historical-test-evaluation)
for the shared command and combined `RESULTS.md` / `RESULTS.csv` location.
