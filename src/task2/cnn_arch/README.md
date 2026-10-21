# Spectrogram-only Next-session Up CNN experiment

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


This independent experiment compares a compact 2D CNN with a small residual CNN.
ADVANC uses only ADVANC; KBANK uses only KBANK. Inputs are single-channel
log-power spectrograms of cutoff-visible log returns. The existing architectures
and their outputs remain separate.

Run from `src/task2` using the existing Python 3.11 task environment:

Dependencies are already declared in the existing
[v3 task requirements](../v3_arch/requirements_v3.txt); no additional packages
are required for this experiment.

```powershell
python -m cnn_arch.run_comparison --audit-only
python -m cnn_arch.run_comparison --smoke
python -m cnn_arch.run_comparison --device cuda --jobs 1
```

The first command verifies original train/validation/test file hashes and the
reference eligible development rows, checks 20/60-session availability and audits
cutoff/stock isolation. The test file is loaded solely for original reference
metadata and provenance; no historical-test tensor, label or score is used in
tuning or evaluation. Smoke mode is explicitly partial and cannot pass the full
research-success gate.

The full command executes 50 Optuna trial attempts for each of two architectures,
two stocks and eight outer folds (1,600 attempts). Each study chooses lookback,
width, head size, dropout, batch size, learning rate and weight decay on a purged
inner chronological partition. Training uses the existing weighted focal loss
with gamma 2 and training-end recency weights. Stopping epoch selection uses
unweighted inner balanced accuracy; tied scores favor the earlier epoch. Fresh
outer-prefix refits use seeds 42, 43 and 44, averaging sigmoid scores at fixed
threshold 0.5. Sigmoid scores are not claimed to be calibrated probabilities.

`config_task2_cnn.yaml` records bounded search spaces, the 40-epoch maximum,
six-epoch patience and runtime limits. One CPU thread per job avoids nested thread
oversubscription. No new framework or dependency is introduced. Numeric STFT
uses NumPy with a periodic Hann window, length 32, hop 8, one-sided FFT and no
padding or demeaning. Twenty and sixty sessions yield arrays of 1x17x22 and
1x17x72. Train-only per-frequency standardization uses a recorded numeric floor.

The exact original outcome-date memberships and eight outer folds are preserved.
Only the inner partition gains a one-row purge. History availability is checked
without dropping eligible dates. The reference tabular calculation establishes
date eligibility only: its feature values never enter the CNN. Model-fitting
code sees own-stock tensors, targets and training weights only.

Complete fold checkpoints and trial traces are saved under the ignored `reports`
directory. Models and fitted normalization live under ignored `artifacts`.
Matching checkpoints resume automatically; mismatched configuration, code or
input provenance fails clearly rather than silently reusing stale results.
Choose a fresh reports directory in a separate config for a changed experiment.
The new full summary is `reports/next_session_open_close/EXPERIMENT_REPORT.md`; smoke summaries remain
inside their ignored directory.

Architecture selection follows worst fold, mean balanced accuracy, lower
variability, AUC and simplicity. A selected CNN with mean development balanced
accuracy strictly above 0.5 is an observed research success, separately for each
stock. A pooled-prediction moving-block interval is reported separately from the
mean-fold statistic. Success does not imply statistical significance or alter
the existing deployment gate. Live orders and full-history refitting are outside
this experiment.

Power spectra lose global return sign, since negating all returns leaves their
squared STFT magnitude unchanged. The experiment intentionally retains this
spectrogram-only representation. No auxiliary return features are added.

Design and source references: [research note](../../../docs/research/cnn-spectrogram-architecture.md)
and [confirmed specification](../../../.scratch/task2-cnn-spectrogram/spec.md).

Verification evidence and local test-discovery limitations are recorded in
[VERIFICATION.md](VERIFICATION.md).

## Separate historical-test evaluation

The comparison above remains development-only. The approved shared
[historical evaluator](../historical_test_scoring.py) runs after all four full
campaigns finish. It freezes each candidate's parameters, representation and
epoch count from the last development fold's **inner validation**, before
constructing test inputs. It refits preprocessing and seeds 42/43/44 on
development rows whose outcome dates are strictly before the first test
prediction, purging unresolved boundary labels. Neural refits use CUDA.

Test rows retain their original outcome-date membership. The threshold stays
0.5; test scores never select a parameter, epoch, representation or architecture.
The evaluator verifies restored scores and original input hashes, saves the
frozen decisions, models and per-row predictions, and compares with the fitted
development-majority baseline. The previously exposed historical period is
descriptive and does not grant live-order eligibility.

With `PYTHONPATH=src/task2`, run from the repository root:

```powershell
python -m historical_test_scoring --campaign-status src/task2/next_day_arch/reports/next_session_open_close/full_campaign_status.json
```

This waits for full training to finish, then writes `RESULTS.md`, `RESULTS.csv`
and verification evidence under
`../next_day_arch/reports/next_session_open_close/historical_test/`.

## Why these references informed the design

- [Wang, Yan and Oates](https://arxiv.org/abs/1611.06455) compare FCN and residual
  models on 44 time-series classification datasets. Their three convolution
  blocks followed by global average pooling show a simple learned-feature path,
  and pooling reduces the number of head weights. That motivated the compact
  family; the paper studies raw 1D series, so the smaller 2D widths, normalization
  and spectrogram adaptation here are engineering choices rather than a copied
  published architecture.
- [He et al.](https://arxiv.org/abs/1512.03385) introduce residual shortcut
  connections to make deeper networks easier to optimize. That supplies the
  mechanism for the residual challenger, not evidence that it predicts Thai
  stock direction better.
- [Hiruta and Senoguchi](https://www.sciencedirect.com/science/article/pii/S2667096825000424)
  report one-day accuracy of 51.24% for simple Wavelet-CNN and 50.93% for VGG in
  Table 2. Their different wavelet/financial setup cautions against assuming a
  larger vision network is automatically better. These accuracy figures do not
  establish superiority on this dataset or correspond to its balanced accuracy.
- [SciPy's ShortTimeFFT definition](https://docs.scipy.org/doc/scipy/reference/generated/scipy.signal.ShortTimeFFT.html)
  describes complex windowed Fourier coefficients and squared-magnitude
  spectrograms. It anchors the transform semantics and the accepted sign-loss
  limitation. The implementation uses numerical NumPy FFT operations rather
  than adding SciPy as a direct task dependency.
