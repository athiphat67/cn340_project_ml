# Spectrogram alternatives and CNN architecture research

Research date: 2026-10-14. Status: research complete; proposed experiments have not been implemented or trained.

## Recommendation

The strongest next research direction is a **signed wavelet coefficient map of a normalized price path**, compared with a **complex STFT map of the same price path**. Test these representations with the existing small residual CNN first. Then compare the strongest representation with a **compact 2D Inception-inspired CNN** and a **compact Xception-style CNN**. Retain the existing residual model as a control. Full ImageNet Xception, Inception-v3 and ResNet backbones are lower-priority choices for the current small inputs and limited daily labels.

This ranking is an engineering inference from transform properties, architecture studies and the repository's results. No inspected source demonstrates that these alternatives achieve balanced accuracy above 0.5 on ADVANC or KBANK. A source can justify a candidate without establishing its predictive value here.

The new experiment should remain independent: ADVANC uses only ADVANC; KBANK uses only KBANK. All proposed inputs are numerical time-frequency maps. No peer stock, tabular feature branch or existing model ensemble is proposed. The [previous research](cnn-spectrogram-architecture.md) and [completed experiment](../../src/task2/cnn_arch/EXPERIMENT_REPORT.md) remain unchanged.

## What the completed experiment establishes

The selected residual CNN has mean fold balanced accuracy of **0.50764 for KBANK** and **0.49466 for ADVANC**. Their mean ROC AUC values are 0.4998 and 0.4937. Each selected residual model predicts only one class in **six of eight outer folds** at the fixed 0.5 threshold. A constant classifier has balanced accuracy 0.5 when both true classes occur, so many folds contribute no directional discrimination. KBANK's pooled balanced-accuracy interval is [0.4719, 0.5391]; this is an interval for pooled predictions, not mean fold balanced accuracy. See the [fold confusion matrices and uncertainty report](../../src/task2/cnn_arch/EXPERIMENT_REPORT.md).

These findings support calling the **current configuration weak**. They do not isolate whether the cause is representation, training loss, stopping behavior, threshold behavior, capacity or missing predictive information. They do not show that all CNNs or all spectrograms are ineffective. The user-defined observed-success criterion remains mean balanced accuracy strictly above 0.5; statistical evidence and training efficiency are separate questions.

The existing outer folds contain approximately 955-1,647 training labels per stock. Additional intraday observations or pixels do not create independent next-session labels. Inspect score distributions and per-seed behavior before increasing capacity. Weighted focal loss differs from unweighted balanced accuracy; it may matter, but is not a proven cause of class collapse.

## Separate the input signal from the transform

There are two decisions: **what signal to transform** and **what information to retain from the transform**. Replacing log returns with simple percentage returns while retaining power alone does not resolve sign loss. Likewise, replacing Fourier power with wavelet power changes resolution but keeps the same global-sign ambiguity.

[SciPy's ShortTimeFFT documentation](https://docs.scipy.org/doc/scipy/reference/generated/scipy.signal.ShortTimeFFT.html) defines the complex STFT and its squared-magnitude spectrogram. For a linear transform T, T(-x) = -T(x), while |T(-x)|² = |T(x)|². This mathematical inference explains why opposite signed signals can have identical power maps. It does not imply that volatility information has no predictive value.

A read-only synthetic check used 200 Gaussian returns, seed 42, standard deviation 0.005, and prices 100 × exp(cumulative returns). Mirroring prices as 10,000 / price reverses their log returns. The [current power-spectrogram function](../../src/task2/cnn_arch/spectral.py) produced exactly identical arrays, maximum absolute difference 0.0. Complex coefficients change sign. This checks information loss; it is not a trained forecasting result.

Strict terminology matters: a conventional spectrogram is magnitude or power; real/imaginary STFT maps retain complex coefficients. Similarly, a conventional scalogram usually denotes wavelet magnitude or power; a signed wavelet coefficient map retains more information. Both alternatives remain spectral-only numerical inputs, but they broaden the original **power-only** contract and require an approved implementation specification.

## Representation candidates

All formulas below use only the selected stock's observations available at its prediction cutoff. Suggested settings are bounded research choices, not values proven optimal by a paper.

| Priority | Candidate | Why investigate it | Main limitation |
|---|---|---|---|
| 1 | Signed CWT of normalized price path | Variable time-scale resolution and signed local structure | More transform choices, edge effects and backend verification |
| 2 | Complex STFT of normalized price path | Simpler Fourier alternative retaining signed coefficients | Fixed window trades temporal against frequency resolution |
| 3 | Own-stock price and volume time-frequency channels | Adds a distinct observable signal within the spectral input | Availability, adjustments and channel-normalization audit required |
| 4 | Multiple STFT resolutions | Examines short and long patterns without deeper networks | More channels and selection complexity; power still loses sign |
| Control | Complex STFT of existing log returns | Separates coefficient retention from changing the signal | Still uses returns, so it is a diagnostic rather than the requested replacement alone |

### Normalized price path

For each historical window, use x_t = log(C_t / C_start), where C_start is the first available close. This is a cumulative relative price path. An alternative is C_t / C_start - 1. These engineering proposals remove absolute price scale while retaining the path; they do not establish stationarity or eliminate corporate-action artifacts.

Prefer these candidates over unnormalized absolute prices as the first investigation: price levels and low-frequency/DC energy can dominate comparisons across market regimes. Compute the window reference from known observations and fit population normalization on training tensors only. Do not normalize with full-history, validation or post-cutoff statistics.

### Signed continuous wavelet transform

[PyWavelets' CWT documentation](https://pywavelets.readthedocs.io/en/latest/ref/cwt.html) describes scale-by-time coefficients, real and complex wavelets, scale-to-frequency conversion and aliasing at inadequately sampled small scales. It also warns of known implementation issues. This motivates a coefficient-map candidate and explicit backend checks; it does not support a financial accuracy claim.

Apply a real wavelet and retain signed coefficients, or use complex Morlet coefficients as separate real and imaginary channels. Avoid discarding sign through absolute value or power in the first directional-information experiment. An illustrative search might use 16-32 scales over the existing 200/600 observations, with physically interpretable frequency bounds. Neither this count nor a particular wavelet family is established as optimal here.

[Torrence and Compo's practical guide, section 3g](https://paos.colorado.edu/research/wavelets/bams_79_01_0061.pdf), explains finite-series edge effects and the cone of influence. This persuades us to investigate wavelets while explicitly handling unreliable boundaries. Transform each cutoff-bounded prefix independently; never transform the full timeline and crop afterward. Specify edge handling before evaluation and audit it by changing future observations. Future padding cannot supply unavailable prices. Do not claim that finite coefficient maps are fully invertible.

### Complex STFT

Retain Re(STFT(x)) and Im(STFT(x)) as two ordinary real-valued CNN channels. They distinguish a signal from its sign inversion, unlike power, without adding a raw feature branch. Finite Hann windows, missing boundary samples and the chosen hop mean complete reconstruction should not be assumed.

Prefer real/imaginary components to an initial raw phase-angle channel: angles wrap at ±π and become unstable where magnitude is very small. Component-wise signed compression such as asinh(z / scale) is an optional engineering choice; its scale must be determined from training data. This proposal applies either to normalized price paths or to the existing return signal for the diagnostic control.

### Price/volume channels and multiple resolutions

Initially compare price-path maps with maps of log(1 + volume), computed from the same own-stock bars. OHLC-derived maps are possible later, but adding every channel at once makes attribution harder. Each channel needs training-only normalization. The local train/validation audit found finite OHLCV values on the canonical cutoff-visible bars; KBANK training has 133 zero-volume bars and ADVANC 35, while their validation bars have no zero or negative volume. Log1p handles zeros without fabricated observations. Exact transformed-row coverage and corporate-action/source-volume checks remain unverified.

An illustrative multi-resolution STFT comparison could use windows 16, 32 and 64 observations. Select resolutions inside training/inner validation. Align maps explicitly rather than stretching them into colored screenshots. Extra resolutions cannot recover sign already discarded by power. Interpret frequency as cycles per trading observation: lunch, overnight and holiday gaps make concatenated bars irregular in elapsed time.

Mel/MFCC compression and audio-pretrained weights are lower-priority options. Human auditory frequency scales have no established correspondence to stock trading-observation frequencies, and compression may discard useful information. No inspected source validates that transfer for this task. Gramian angular fields and Markov transition fields are other image encodings, but time-by-time images are outside the strict time-frequency scope considered here.

## Architecture evidence: what persuaded us, and what it does not prove

| Primary reference | Verified finding | Why it is useful here | Evidence boundary |
|---|---|---|---|
| [Szegedy et al., Going Deeper with Convolutions, 2014/2015](https://arxiv.org/abs/1409.4842) | Inception uses parallel scales and dimensional reduction to improve resource use | Motivates multiple temporal receptive fields in one compact block | ImageNet classification/detection, not financial forecasting |
| [Szegedy et al., Rethinking Inception, 2015/2016](https://arxiv.org/abs/1512.00567) | Factorized convolutions reduce cost; section 9 adapts strides/pooling for lower-resolution inputs | Motivates anisotropic kernels and restrained downsampling | Even its smallest tested input was 79 × 79, larger than ours |
| [Fawaz et al., InceptionTime, 2019/2020](https://arxiv.org/abs/1909.04939) | Five-model ensemble on 85 UCR datasets; 40/6/39 wins/ties/losses versus HIVE-COTE, no significant difference; wider/deeper variants can overfit | Strongest time-series justification for bounded multi-scale convolution | Original architecture is 1D; benchmark accuracy is not our financial balanced accuracy |
| [Chollet, Xception, 2016/2017](https://arxiv.org/abs/1610.02357) | Depthwise spatial filters followed by pointwise channel mixing; ImageNet top-1 accuracy 79.0% versus Inception-v3 78.2% | Motivates a separable-convolution challenger | Large image datasets; does not establish stock-direction performance |
| [He et al., Deep Residual Learning, 2015/2016](https://arxiv.org/abs/1512.03385) | Shortcuts ease optimization; CIFAR experiments use a small-input stem; extreme depth can overfit | Supports a small residual control and adapting the stem | Vision evidence; easier optimization does not create predictive information |
| [Wang, Yan and Oates, Time Series Classification from Scratch, 2016/2017](https://arxiv.org/abs/1611.06455) | FCN and residual models compete on 44 datasets; global average pooling reduces learned head weights; deeper models can overfit | Supports compact models and retaining the current baseline | Raw 1D classification; not the exact proposed 2D map |

### First new challenger: compact 2D Inception-inspired CNN

Use parallel short and longer temporal kernels, modest frequency kernels, a channel-reduction/projection path and a small classification head. Illustrative kernels are 1 × 3, 3 × 3 and 3 × 7, with frequency first and time second. Two or three modules and small channel widths are reasonable bounded candidates. These sizes are engineering proposals for 17-frequency-bin inputs, not an original-paper reproduction.

This is **Inception-inspired 2D**, not literal InceptionTime. Applying the original 1D model along time with frequency bins as input channels is a distinct candidate: it no longer applies spatial convolution along frequency. Flattening the map into an arbitrary sequence also changes its structure. The [authors' InceptionTime implementation](https://github.com/hfawaz/InceptionTime) is useful for checking the original design, not for claiming identical behavior after adaptation.

### Second challenger: compact Xception-style CNN

Use a small stem to create feature channels, followed by depthwise spatial filtering, pointwise mixing and residual connections. Its factorization offers a controllable parameter budget. With a single raw input channel, separability is most meaningful after the stem or when multiple transformed channels are supplied; the hypothesis concerns learned feature maps, not merely the count of raw signals.

The original Xception has about 22.86 million parameters versus Inception-v3's 23.63 million. Its reported training speed was 28 versus 31 steps/second on the authors' setup. Thus parameter efficiency is a reason to test a **small adaptation**, not evidence that it will train faster on this CPU or beat 0.5 here. Measure actual runtime.

### Residual control and full backbones

The [existing model](../../src/task2/cnn_arch/models.py) already has three small residual blocks. It is ResNet-inspired, not ResNet18/50. Keep it unchanged during initial representation comparisons. A deeper residual challenger is optional later, with limited downsampling and a stem suited to tiny maps.

The original ResNet CIFAR design uses a 3 × 3 stem for 32 × 32 inputs. Its 1,202-layer model performed worse than its 110-layer model despite similar training error, which the authors attribute to overfitting. This persuades us to constrain depth rather than assume that a bigger named backbone fixes the current weakness.

Official Keras implementations require minimum spatial dimensions of [71 for Xception](https://keras.io/api/applications/xception/xception_model/) and [75 for Inception-v3](https://keras.io/api/applications/inceptionv3/inception_v3_model/), with three input channels. Current 17 × 22/72 maps do not fit those native requirements. Resizing supplies interpolated pixels, not new evidence. [Torchvision's ResNet18](https://docs.pytorch.org/vision/stable/models/generated/torchvision.models.resnet18.html) has 11,689,512 parameters and ImageNet-oriented preprocessing. These facts motivate adapted models; no framework or pretrained weights are selected by this research.

Global average pooling keeps heads small but weakens explicit recency information. A modest time-bin pooling head could test whether recent map regions deserve distinct treatment. This is a separate engineering ablation, not a claim established by the cited papers.

## Direct financial evidence deserves a narrower interpretation

[Hiruta and Senoguchi, Wavelet-CNN for temporal data, 2025](https://doi.org/10.1016/j.jjimei.2025.100360), reports one-day accuracy of 51.24% for simple Wavelet-CNN, 50.93% for VGG, 51.84% for XGBoost and 51.63% for LightGBM in Table 2. Its stronger results concern longer horizons. The method uses multilevel Haar DWT, multiple Japanese/US indices and macro ratios, and 4,000-business-day rolling training. It is not own-stock CWT classification under this repository's cutoff. The daily CNN is not statistically superior to the reported baselines. This persuades us to investigate resolution while remaining cautious about daily predictability and greater depth. Accuracy is not balanced accuracy. The publisher page was intermittently inaccessible; the table and method were verified through the [author-uploaded full text](https://www.researchgate.net/publication/394138758_Wavelet-CNN_for_temporal_data_Enhancing_long-term_stock_price_prediction_via_multi-resolution_wavelet_decomposition_and_CNN-based_feature_extraction).

No inspected paper demonstrates above-0.5 balanced accuracy for this exact ADVANC/KBANK protocol. Image recognition, generic classification and price-regression results cannot substitute for that evidence.

[Jia, Gao and Deng, Stock Market Prediction Based on Time-frequency Analysis and Convolutional Neural Network, 2022](https://doi.org/10.1088/1742-6596/2224/1/012017), applies STFT to price histories from the Shanghai Composite Index and predicts one-/two-day price changes. Table 1 reports one-day MAE falling from 10.5899 to 9.8692 with frequency-band extraction and pre-weighting, a 6.8% relative reduction. This is a direct financial precedent for investigating price-path spectra and resolution choices. It evaluates regression error, not direction balanced accuracy, and does not establish our proposed normalized-price or complex-coefficient variant. Its split description does not establish the leakage gates required here. IOP access was blocked; the [available original paper text](https://www.researchgate.net/publication/360106977_Stock_Market_Prediction_Based_on_Time-frequency_Analysis_and_Convolutional_Neural_Network) supplied the method and table. Its band choices would require training-only selection, rather than adoption after inspecting development outcomes.

## Proposed staged comparison

This is a proposal, not authorization to run another campaign.

1. **Representation stage:** keep the existing residual CNN, loss and fixed threshold. Compare original return power, complex-return control, complex normalized-price STFT and signed normalized-price CWT. Verify every original row before training.
2. **Architecture stage:** compare the strongest admissible representation with the existing residual control, compact 2D Inception-inspired model and compact Xception-style model. Predeclare candidates and matched tuning budgets.
3. **Additional ablations:** investigate price/volume channels, multiple resolutions, recency-aware pooling or a separately approved loss comparison only if earlier evidence warrants them. Changing focal loss to binary cross-entropy must not be silently bundled with a representation change.

Preserve exact saved train/validation rows, eight outer folds, target definitions, 20/60-session context and stock isolation. Maintain the 16:00 Bangkok cutoff, latest visible 15:30 bar and exclusion of 16:00 label bars from inputs. Fit normalization only on the applicable training prefix; retain chronological inner purging. If a new representation is unavailable for a row, stop and resolve coverage instead of silently dropping it or moving boundaries.

If representation selection is part of the selected pipeline, perform it inside each inner partition. Selecting the best representation after viewing all outer scores makes that outer comparison exploratory. The development history has already been used repeatedly; future confirmation requires genuinely unseen dates. The already-exposed historical test must not select transforms, architectures, thresholds or training duration.

Subject to approval, retain 50 Optuna trials per stock/architecture/fold and three seeds with predefined bounds. Report balanced accuracy, worst fold, AUC, class-collapse counts, confusion matrices, uncertainty and seed variation. Measure parameters, CPU time and memory separately from the >0.5 criterion.

## Verification and remaining limits

Research used primary papers, official documentation and read-only local inspection. Sources accompany claims; adaptations are identified as engineering choices. Local document links and formatting were checked. Only this note was written.

No new representation was attached to the original row universe, no new architecture was trained, and no expected accuracy is claimed. CWT backend precision, transform availability on every row, corporate actions, source-volume semantics and runtime remain implementation checks. No dependencies, source code, datasets, experiment artifacts, commits or remote services were changed. The next useful step is an approved specification for the bounded representation stage.
