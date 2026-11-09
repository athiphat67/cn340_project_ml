# Task 2 same-bar Signed STFT control

This experiment compares two M1 inputs on the same Compact ResNet for ADVANC
and KBANK. The control is the log close-to-close return. The new input is the
return from the open to the close of the same bar, computed as
`close / open - 1`. Both inputs use identical architecture, class-weighted
binary loss, optimization settings, training dates and scored dates. The
forecast threshold is 0.50 for both arms. The GPU run enables deterministic
algorithms and computes the same adaptive pooling averages with fixed weights.

## Inputs and settlement

| Session | Cutoff | Submit before | Spectrogram history | Observed M1 label |
|---|---|---|---|---|
| Morning | 09:29 | 09:30 | Prior trading date's afternoon, ending 16:30 | Close ending 12:30 > open starting 10:00 |
| Afternoon | 12:59 | 13:00 | Same date's morning, ending 12:30 | Close ending 16:30 > open starting 14:30 |

All times use Asia/Bangkok. Use the first receipt time for live snapshots.
The M1 historical master uses bar-end time as a proxy for receipt time.
Build the experiment calendar from the union of the two masters' dates and
exclude the partial final date. Missing entire trading dates in both masters
cannot be recovered from this calendar. The afternoon label is a bar proxy
for historical comparison. Use official settlement data for the separate
forward confirmation.

Each tensor holds 96 values on an M1 grid, with a 32-bar periodic Hann window
and 8-bar hop. Channels are the real coefficient, imaginary coefficient and
fraction of observed signal values per frame, broadcast over frequency.
The close-to-close arm uses one extra preceding close and needs two observed
bars per return. Same-bar needs one observed bar per return. Require both
signal endpoints, at least 90% observed values, and no missing run longer
than two. The two arms compare the complete representations, including
these different observation requirements.
Only finalized, non-imputed bars received by the cutoff qualify. Invalid
values contribute zero to the transform, with their availability recorded
in the coverage channel. A genuine flat bar counts as observed.
Standardize real and imaginary coefficients using the matching training
rows of each fold. The coverage channel stays on its original scale.

## Replay

Fit three fixed-length rolling training windows of 70% of the full date
calendar. Their validation blocks are 70โ€“75%, 75โ€“80%, and 80โ€“85%. Fit each
symbol and session separately using only observed labels in that window.
Generate forecasts on the shared eligible validation slots independently of
whether the later label exists. Report the per-input eligible counts before
matching, then compare both arms on the shared cohort. The final 15% is held
out for the later experiment.

The replay reports balanced accuracy, both recalls, F1-Up and forecast
coverage for each session. It also reports gross XIRR for each fold and for
the stitched chronological validation stream. The strategy buys or holds on
Up and sells on Not Up at an observed session open. A missing signal or
missing fill carries the existing position. The strategy and buy-and-hold
use the same first observed morning open and final observed afternoon close
within each window.

## Run and verify

Use the project's Python 3.11 environment with NumPy, pandas, PyArrow and
CUDA-enabled PyTorch. The current parameters are in the
[experiment config](same_bar_stft_control.json).

~~~powershell
python -m src.task2.session_cnn.run_same_bar_stft_control --release D:\cn340_project_ml\master-1m-20261106 --device cuda
python -B -m pytest src/task2/session_cnn/tests/test_same_bar_stft_control.py -q -p no:cacheprovider
~~~

The experiment writes `report.json` and `predictions.csv` in the local ignored
`reports/same_bar_stft_control/` directory. Checkpoints, normalizers and their
hash manifest are in the local ignored `artifacts/same_bar_stft_control/`
directory. The report and manifest record input and implementation hashes. Keep the
outputs together to verify a saved run.

## Fine-tune the ImageNet ResNet-18 and ResNet-50

The two transfer models train on both close-to-close and same-bar inputs.
They use the same dates, cutoff, labels, seeds and 0.50 threshold as the
Compact ResNet control. The runner checks the input file hashes and verifies
the validation dates against Ticket 01's prediction file. It scores only
the three sliding validation blocks.

Both models use ImageNet-1K V1 weights. The three STFT channels are
real, imaginary and coverage. The stem keeps the pretrained filters with
stride one and omits the max pool to preserve the 17 by 9 grid before the
residual stages. Pool by spatial mean before the binary head. Keep batch
normalization statistics fixed. Train the head for two epochs, then the
head and final residual block for six epochs at separate learning rates.
The runner fits input normalization on the training slice and uses gradient
accumulation to share the same effective batch size across architectures.

Install the [pinned training requirements](requirements_same_bar_finetune.txt)
into a Python 3.11 CUDA environment. Use the existing Task 2 CUDA environment
with an isolated TorchVision overlay if it already has the other pinned
packages. If using an overlay, add it to `PYTHONPATH` and set `TORCH_HOME` to
its weights cache before running the command. TorchVision fetches both base
weights from the official PyTorch distribution. The manifest records their
SHA-256 hashes.

~~~powershell
python -m src.task2.session_cnn.run_same_bar_stft_finetune --release D:\cn340_project_ml\master-1m-20261106
python -B -m pytest src/task2/session_cnn/tests/test_same_bar_stft_finetune.py -q -p no:cacheprovider
~~~

Keep Ticket 01's `report.json` and `predictions.csv` available in the default
control reports directory or pass their directory using `--control-dir`.
The run writes local validation reports under `reports/same_bar_stft_finetune/`
and a manifest and trainable-weight deltas under `artifacts/same_bar_stft_finetune/`.
Restore a checkpoint by loading the pinned pretrained backbone, applying its
final-block and head delta, and using its stored train-only normalization.

## Frozen historical test for ADVANC

The ADVANC plan pins both close-to-close candidates from validation,
Compact ResNet and ImageNet ResNet-50, at threshold 0.50. The two seeds
from validation are refitted independently for each session and architecture.
The fit window uses the same 70% calendar length and ends at the end of
development. For the current M1 release the refit spans 11 September 2018
through 27 May 2025, before filtering the 1,628 dates for data and labels.
The test spans 28 May 2025 through 5 November 2026, with 349 calendar dates
from the union of the symbol masters.

Run the phases separately in the GPU environment above, with both
validation reports and the pinned ImageNet weights cache available.

~~~powershell
python -m src.task2.session_cnn.run_same_bar_stft_frozen_test fit --release D:\cn340_project_ml\master-1m-20261106
python -m src.task2.session_cnn.run_same_bar_stft_frozen_test score --release D:\cn340_project_ml\master-1m-20261106
python -B -m pytest src/task2/session_cnn/tests/test_same_bar_stft_frozen_test.py -q -p no:cacheprovider
~~~

The fit command writes eight checkpoints and a hashed protocol in
`artifacts/same_bar_stft_frozen_test/`. The score command validates those
checkpoints before loading historical test bars. Both architectures receive
the same cutoff-eligible slots independently of whether settlement prices
exist. Reports in `reports/same_bar_stft_frozen_test/` include predictions,
class metrics, coverage and a shared buy-and-hold comparison under the
continuous long-or-cash rule. The commands refuse to overwrite existing runs.

The outcome uses the observed M1 bar proxy. The test is held out from
these refits, and its dates were already used in earlier experiments.
Treat its results as historical evidence and evaluate blind performance
on fresh data with official settlement.

## Additional ResNet validation

The extension compares ResNet-101, ResNeSt-50d, Wide ResNet-50-2 and
ResNeXt-50-32x4d with both inputs for both symbols and sessions. It uses
the same matched three sliding validation folds, two seeds, train-only
normalization, threshold and training budget as the transfer experiment.
The 17 by 9 signed STFT grid is retained. Each backbone starts from its
pinned ImageNet weights, with its prefix frozen and its final block and
head trained. The test portion is excluded from scoring.

Install the pinned packages in requirements_resnet_extension.txt in the
Python 3.11 CUDA environment. The configuration records the pretrained
weight URLs and checksums. Store these files in the weights folder under
the configured runtime root before launching the experiment.

~~~powershell
python -m src.task2.session_cnn.run_resnet_extension --release D:\cn340_project_ml\master-1m-20261106
python -B -m pytest src/task2/session_cnn/tests/test_resnet_extension.py -q -p no:cacheprovider
~~~

The runner verifies the source hashes and matches validation dates against
the existing control. Reports are saved under reports/resnet_extension and
checkpoints under the configured external runtime root. Both the pretrained
weights and saved deltas are required to restore a model.
