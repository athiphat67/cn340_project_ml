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
