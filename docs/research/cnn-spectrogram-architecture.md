# CNN research for next-session Up / Not Up prediction

Research date: 2026-10-14. Status: implemented and full development campaign completed.

The [implementation specification](../../.scratch/task2-cnn-spectrogram/spec.md) records the confirmed requirements and workflow-level verification. This note retains the research evidence and representation limits.

The separate [CNN package](../../src/task2/cnn_arch/README.md) implements the confirmed design. The [completed experiment report](../../src/task2/cnn_arch/EXPERIMENT_REPORT.md) records 1,600 completed trials across the unchanged original development rows and folds. The residual CNN is selected for both stocks: mean fold balanced accuracy is 0.50764 for KBANK and 0.49466 for ADVANC. Only KBANK meets the user-defined observed-above-0.5 criterion; its pooled uncertainty interval still includes 0.5, so a predictive edge is not statistically established.

## Recommendation

Compare a compact single-channel 2D fully convolutional classifier with a small residual 2D CNN. Train independent ADVANC and KBANK models; each model receives only its own stock's log-return log-power spectrogram. The CNN learns its features from that tensor. No peer-stock input, signed auxiliary input or existing architecture is combined with the CNN.

The user confirmed the following experiment decisions:

- Keep this as a separate experiment even if the existing experiment performs better.
- Assess each stock separately: mean unweighted development balanced accuracy strictly greater than 0.5 counts as observed above-chance research success. Report uncertainty; this is not a claim of statistical significance or deployment eligibility.
- Preserve the exact existing train/validation rows and eight outer development folds.
- Let Optuna choose the 20- or 60-session lookback and bounded model settings, with 50 trials per architecture, stock and outer fold. Use chronological inner validation only for tuning.
- Retain the existing training weights and focal loss with gamma 2. Add a one-row inner purge while preserving the outer folds and original datasets.
- Use a fixed 0.5 decision threshold for tuning and reporting. The decision threshold and balanced-accuracy chance reference are separate quantities.

This is the best starting candidate given the repository's limited number of daily labels, not an experimentally proven best model. The existing expanding-window report contains approximately 955-1,647 training labels per symbol per fold. Intraday observations enrich each daily input but do not create additional independent next-session labels. See the [existing comparison report](../../src/task2/next_day_arch/reports/comparison_expanding.md).

## Existing dataset and protocol must be reused

The user explicitly requires the same training and validation datasets as the existing next-session experiment. Reuse the actual saved files and row assignments, not merely the same percentage split.

Source-of-truth references:

- [Next-session configuration](../../src/task2/next_day_arch/config_task2_next_day.yaml): dataset paths, target, cutoff, seeds and comparison settings.
- [Split loader](../../src/task2/v3_arch/load_data.py): `load_split_frames` and `combine_splits`.
- [Next-session dataset assembly](../../src/task2/next_day_arch/dataset.py): prediction dates, outcome dates, targets and split assignments.
- [Next-session comparison](../../src/task2/next_day_arch/comparison.py): `build_development_folds` and the existing row universe.
- [Next-session README](../../src/task2/next_day_arch/README.md): interpretation and evaluation limits.
- [Canonical session grid](../../src/task2/v3_arch/session.py): the existing 30-minute bars and cutoff.

Required data reuse:

1. Read `src/task2/v3_arch/data-30m-splits/train.parquet` and `valid.parquet`, as configured by the existing next-session package. Preserve their contents, provenance and boundaries. Keep the existing split manifest and verify file hashes against it; do not rebuild or overwrite splits.
2. Keep the chronological 70% train / 15% validation / 15% historical-test assignments. Assign next-session rows by **outcome date**, exactly as `assemble_next_session_dataset` does. Spectrogram features change the input representation, not the target or membership of a row.
3. Establish the existing per-symbol eligible daily row universe first, then attach spectrograms by `(symbol, prediction_date, outcome_date)`. Preserve its ordered row identities and labels. Do not add dates that the existing experiment excluded or silently remove dates because a spectrogram is unavailable.
4. Reuse the existing eight development folds: the first 55% of train-plus-validation initializes the expanding training prefix, followed by eight disjoint validation blocks and a one-row purge. Preserve the same actual fold dates and row identities. Do not recompute fold edges after dropping feature warm-up rows. Keep the existing inner chronological validation fraction of 0.15 for tuning and early stopping, but exclude one additional training row immediately before each inner-validation block. Verify that all training labels are available before the first inner-validation prediction cutoff. This user-approved CNN-only correction does not alter the existing experiment's split helper.
5. Historical observations before an eligible prediction row may supply lookback context, provided they were available at its cutoff. That context does not move the prediction row into another split. A validation input may legitimately include earlier training history.
6. Fit normalization only on the modeled stock's training-fold tensors. During tuning, use the purged inner-training tensors only; after settings and epoch count are frozen, refit preprocessing on the outer-training prefix. The other stock must not influence tensors, normalization, fitted state or scores.
7. Require spectrogram availability on every existing train and validation row for the proposed lookback. If warm-up or incomplete bars prevent this, report the mismatch and stop for approval rather than changing the datasets, filling from future data or moving boundaries. Any approved reduced-row comparison must rerun all baselines on identical dates and be identified as a separate protocol.
8. Preserve the existing sample-weight construction and re-anchor weights at each training endpoint. For the initial neural comparison, retain the current MLP's weighted focal loss with gamma 2. Report unweighted metrics, consistent with the existing experiment. Loss changes are separate experiments.
9. Compare the two CNN architectures on identical development rows and folds. Preserve the existing consistency-first architecture ranking: worst development balanced accuracy, mean, stability, ROC AUC and simplicity. The user's research success criterion is separately the selected candidate's mean balanced accuracy above 0.5. Existing Logistic Regression results may be cited for context but do not determine CNN success or replace either experiment's winner. Use the existing seeds 42, 43 and 44 to assess training sensitivity. Keep the decision threshold fixed at 0.5; no threshold sweep, calibration or transfer between fitted models is part of this experiment.
10. The historical test is already exposed. Exclude it from all architecture, representation and parameter decisions; it cannot become a pristine holdout for the CNN. A final generalization claim requires genuinely unseen forward data and a separately approved evaluation plan.

The manifest records these saved input-session boundaries:

| Symbol | Train sessions | Validation sessions | Historical test sessions |
|---|---|---|---|
| KBANK | 2017-04-07 to 2023-10-31 | 2023-11-01 to 2025-03-25 | 2025-03-26 to 2026-08-28 |
| ADVANC | 2017-04-18 to 2023-11-01 | 2023-11-02 to 2025-03-26 | 2025-03-27 to 2026-08-28 |

These are the existing accepted input-session ranges, not a replacement fold definition. The next-session dataset additionally applies feature eligibility and maps labels to outcome dates. The two symbols have different boundaries; retain each target model's existing assignments instead of creating a pooled split.

### Read-only lookback feasibility check

Actual dataset assembly and a per-row history check under the existing Python 3.11 environment confirmed both lookbacks cover every development row, without dropping dates:

| Symbol | Eligible train rows | Eligible validation rows | First prediction date | First outcome date |
|---|---:|---:|---|---|
| ADVANC | 1,406 | 341 | 2017-07-20 | 2017-07-21 |
| KBANK | 1,398 | 341 | 2017-07-20 | 2017-07-21 |

The check verified 200 or 600 cutoff-visible bars, one earlier close for the initial return, positive finite prices, chronological history and a final 15:30 bar for every eligible development date. These are input-availability checks, not model results. A later implementation must repeat equality and provenance checks on the files it actually consumes.

## Target and information boundary

Preserve the [existing target implementation](../../src/task2/next_day_arch/target.py):

`Up = final_close(next_trading_session) > final_close(current_session)`

Ties are Not Up. Missing current or next closes remain unlabeled. "Tomorrow" means the next trading session, not necessarily the next calendar day.

The existing prediction cutoff is 16:00 Asia/Bangkok. Current-session feature bars stop at the canonical 15:30 bar; that bar's completed values are available by the cutoff. The canonical 16:00 label bar is excluded from current inputs. Current official close is a target reference realized after prediction, not an input. Official-close features stop at the preceding session.

## Proposed architecture

| Stage | Initial design |
|---|---|
| Spectral input | One log-power STFT channel from the modeled stock only |
| Convolution blocks | Three 3x3 blocks with 16, 32 and 64 filters; normalization and ReLU |
| Spatial reduction | Global average pooling; avoid aggressive early downsampling on small arrays |
| Classifier | Dense 32, ReLU, dropout initially 0.2, one logit; sigmoid for prediction |
| Parameter budget | Approximately 26,000 for the initial compact configuration; report actual counts for tuned candidates |
| Residual challenger | Small 2D CNN with residual shortcuts and global average pooling; train from scratch |

A practical training implementation consumes logits directly in its focal-loss calculation. Model inputs are exclusively spectrogram tensors; target values and training sample weights are supervision, not input features.

These layer widths are engineering starting choices, not settings established as optimal by a paper. Optuna selects bounded capacity and training settings within the confirmed budget. Global average pooling reduces learned head parameters but can weaken sensitivity to absolute recency; report this limitation without adding auxiliary inputs.

## Spectrogram construction

- Start with log returns rather than raw price levels. Supply numerical tensors, not screenshots with axes, labels, color bars or arbitrary RGB mappings.
- Compare 20-session and 60-session histories using the existing ten cutoff-visible canonical bars per session. Use the same cutoff-visible bar template in each historical session for the initial representation.
- Use a Hann window of 32 observations, hop 8, one-sided STFT, no boundary padding and no segment demeaning for the initial candidate. Apply `log(1 + power)` before train-only normalization. Record all transform settings.
- With 200 or 600 return observations, those settings yield 17 frequency bins and respectively 22 or 72 time frames. Return calculation needs one additional earlier price observation. Validate availability without dropping existing labeled rows.
- Construct each transform from its already cutoff-bounded lookback. Do not transform the complete history and then crop prediction windows: transform windows could otherwise include post-cutoff prices.
- Preserve within-stock chronological observation order. Lunch, overnight and holiday gaps mean a concatenated trading-observation index is not uniformly spaced in elapsed time. Interpret frequency as cycles per trading observation, and investigate session-boundary artifacts. Do not fabricate bars across closed-market intervals.
- For a single prediction at the final cutoff, centered CNN kernels within an entirely historical tensor are permissible; a causal convolution is not required merely because the task is forecasting.

The STFT definition and window/hop interpretation are documented by [SciPy](https://docs.scipy.org/doc/scipy/reference/generated/scipy.signal.ShortTimeFFT.html). Actual implementation compatibility with the project's environment remains to be checked; this note adds no dependencies.

### Accepted limitation of power-only inputs

For a real return sequence `r`, linearity gives `STFT(-r) = -STFT(r)`. Therefore `abs(STFT(-r))**2 = abs(STFT(r))**2`. Magnitude or power alone cannot distinguish a return sequence from its global sign inversion.

This is a mathematical inference from [SciPy's complex-STFT and power-spectrogram definitions](https://docs.scipy.org/doc/scipy/reference/generated/scipy.signal.ShortTimeFFT.html), not an empirical claim that spectrograms cannot predict direction. They can retain volatility and oscillation information. The user accepts this limitation and requires spectrogram-only inputs. Signed auxiliary features and real/imaginary STFT alternatives are outside the confirmed experiment.

## Primary-source evidence and limits

| Source | Relevant evidence | Limit for this recommendation |
|---|---|---|
| [Wang, Yan and Oates: Time Series Classification from Scratch](https://arxiv.org/abs/1611.06455) | Three-block FCN with global average pooling; competitive FCN and residual models on 44 time-series datasets; pooling reduces learned weights | Raw 1D classification, not two-stock spectrogram forecasting; supports a design principle rather than the exact proposed CNN |
| [Hiruta and Senoguchi: Wavelet-CNN for temporal data](https://www.sciencedirect.com/science/article/pii/S2667096825000424) | Table 2 reports one-day accuracy of 51.24% for simple Wavelet-CNN, 50.93% for VGG, 51.84% for XGBoost and 51.63% for LightGBM | Different financial data and wavelet representation; these accuracy values are not comparable to this repository's balanced accuracy and do not establish a Thai-stock winner |
| [He et al.: Deep Residual Learning for Image Recognition](https://arxiv.org/abs/1512.03385) | Residual shortcuts improve optimization of deeper networks | Image-recognition evidence; no proof that a residual CNN predicts the next stock session better |
| [Kong et al.: PANNs](https://arxiv.org/abs/1912.10211) | CNNs learn from spectrograms, including a combined waveform and spectral architecture | Audio data and audio-transfer tasks; pretrained audio weights are not established as appropriate for stock returns |
| [SciPy ShortTimeFFT documentation](https://docs.scipy.org/doc/scipy/reference/generated/scipy.signal.ShortTimeFFT.html) | Complex STFT, squared-magnitude spectrogram, sampling and window definitions | Establishes transform semantics, not financial predictability |
| [PyWavelets CWT documentation](https://pywavelets.readthedocs.io/en/latest/ref/cwt.html) | Scale/time wavelet coefficients and frequency conversion | CWT scalograms are a different representation; they introduce another selection dimension and may require a new dependency |

The financial Wavelet-CNN paper emphasizes longer-horizon benefits. Its next-day results support caution about deeper models, not a claim that spectrogram CNNs outperform the current baseline. Avoid adopting its reported evaluation procedure without checking it against this repository's chronological protocol.

## Confirmed comparison

| Candidate | Question |
|---|---|
| Compact single-channel 2D CNN above | Does the spectrogram-only candidate exceed the 0.5 chance reference? |
| Small residual 2D CNN | Does added depth and residual optimization help on the same inputs? |

Use the same eligible rows, folds, target, cutoff, loss and fixed threshold for both architectures. Each outer fold gets an independent 50-trial Optuna study per architecture and stock. Tune and select stopping epochs inside its purged inner partition, then refit on the outer-training prefix for the frozen epoch count and score the outer block once. Outer labels must not drive tuning, continuation or early stopping.

Architecture ranking follows the existing consistency-first development ranking. Report each candidate's mean, worst fold, stability and uncertainty, as well as whether the selected CNN exceeds the chance reference. A score above 0.5 is the user-defined observed research success criterion; it does not override the stricter deployment rules in [ADR 0003](../adr/0003-next-session-development-calibration-and-deployment-gate.md).

## Verification required before an implementation result

The subsequent implementation and training were explicitly approved by the user. [Verification evidence](../../src/task2/cnn_arch/VERIFICATION.md) records the completed checks below. No dependency installation, commit, push or remote change was made.

- Exact equality of existing and CNN train/validation row identities, target values, outcome-date memberships and development-fold dates; original dataset hashes unchanged.
- Post-cutoff mutations do not change the modeled stock's current prediction tensor, and arbitrary mutations of the other stock cannot affect the modeled stock's pipeline.
- Changing final-close label bars changes target references or training weights as appropriate but never the spectrogram inputs, which use the cutoff-only bar template in every historical session.
- Normalization, early stopping and hyperparameters use purged training/inner validation only; the threshold remains fixed at 0.5.
- Identical-row CNN comparisons, per-stock worst/mean balanced accuracy, accuracy, F1, confusion matrices, ROC AUC and seed stability.
- Full experiment provenance: input hashes, dates, cutoff, representation, seeds, model settings, normalization, weighting, thresholds and metrics.
- Unseen forward evaluation remains a follow-up before treating any historical improvement as a final generalization result.

Both confirmed CNN architectures have now been benchmarked on these spectrograms. This remains a separate research comparison; the existing experiment and its selected models are unchanged. The references motivated the candidates and design principles, not a guarantee of successful stock-direction prediction.
