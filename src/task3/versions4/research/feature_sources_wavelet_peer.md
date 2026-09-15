# Wavelet and peer formula source verification

Research note, 2026-09-06. Proposed v4 semantics; the feature registry controls adoption.
Only method documents and primary external sources were consulted; no v1–v3 outcomes or price rows.

## Verified sources and scope

- **W1:** Mallat (1989), *A Theory for Multiresolution Signal Decomposition: The Wavelet Representation*, IEEE TPAMI 11(7), 674–693, DOI 10.1109/34.192463. [Author-hosted paper](https://www.di.ens.fr/~mallat/papiers/MallatTheory89.pdf). Supports the multiresolution/filter-bank construction; it does not establish stock-price predictive value.
- **W2:** [PyWavelets DWT documentation](https://pywavelets.readthedocs.io/en/latest/ref/dwt-discrete-wavelet-transform.html). Authoritative API order, coefficient lengths, maximum useful level.
- **W3:** [PyWavelets wavelet objects](https://pywavelets.readthedocs.io/en/latest/ref/wavelets.html). Authoritative filter order and orthogonality metadata.
- **W4:** [PyWavelets boundary modes](https://pywavelets.readthedocs.io/en/latest/ref/signal-extension-modes.html). Symmetric extension is half-sample reflection, can create edge artifacts, and yields a redundant finite transform.
- **W5:** [PyWavelets official DWT/IDWT example](https://pywavelets.readthedocs.io/en/latest/regression/dwt-idwt.html). Independent published numerical fixture for db2.
- **P1:** [NIST least-squares estimation](https://www.itl.nist.gov/div898/handbook/pmd/section4/pmd431.htm). Defines squared-error minimization and straight-line slope/intercept.
- **P2:** [SciPy Pearson correlation](https://docs.scipy.org/doc/scipy/reference/generated/scipy.stats.pearsonr.html). Gives the centered cross-product equation; constant inputs have undefined correlation.

## Exact wavelet operator

Let the finite vector `x[0:16]` contain returns ordered oldest to newest.
Use `a2, d2, d1 = pywt.wavedec(x, wavelet='db2', mode='symmetric', level=2)`.
No centering, input standardization, denoising threshold or further coefficient normalization is implied.
These would be separate feature specifications. Pin the package version before implementation.

With zero-based indexing and decomposition filters `h=dec_lo`, `g=dec_hi`, the equivalent phase convention is

\[
a_{j+1}[k]=\sum_{\ell=0}^{3}h[\ell]E(a_j)[2k+1-\ell],\qquad
d_{j+1}[k]=\sum_{\ell=0}^{3}g[\ell]E(a_j)[2k+1-\ell],\quad a_0=x.
\]

`E` repeats half-sample reflection at each finite array boundary; e.g. `E(x)[-1]=x[0]`, `E(x)[-2]=x[1]`, `E(x)[N]=x[N-1]`.
The db2 decomposition coefficients are

\[
h=\frac1{4\sqrt2}(1-\sqrt3,3-\sqrt3,3+\sqrt3,1+\sqrt3),\qquad
g[\ell]=(-1)^{\ell+1}h[3-\ell].
\]

The API call is authoritative for coefficient phase/order. Verify the above direct convolution independently against W5 before using it as a test oracle.
For 16 samples, db2 filter length 4 gives lengths `len(d1)=9`, `len(a2)=len(d2)=6`.
`dwt_max_level(16,4)=floor(log2(16/3))=2` means at least one coefficient avoids edge effects; it does **not** make every coefficient edge-free, or higher levels mathematically impossible. [W2]

The five proposed reference summaries preserve the v3 operator definitions:

| Summary | Exact definition | Honest interpretation |
|---|---|---|
| `a2_last` | `a2[5]` | Last approximation coefficient, influenced by reflection at the right boundary; not a reconstructed current price |
| `a2_slope` | `sum((k-kbar)*(a2[k]-mean(a2)))/sum((k-kbar)^2)`, `k=0,…,5` | Coefficient trend per coefficient index; not log-price per minute |
| `re_d1` | `sum(d1^2)/T` | Finest-detail share of squared coefficients |
| `re_d2` | `sum(d2^2)/T` | Second-detail share of squared coefficients |
| `d1_std` | `sqrt(sum((d1-mean(d1))^2)/8)` | Sample standard deviation of finest-detail coefficients |

Here `T=sum(a2^2)+sum(d2^2)+sum(d1^2)`.
For `T=0`, ratios are undefined: proposed representation is missing with `ZERO_COEFFICIENT_ENERGY`, then the registered imputer acts. Do not hide this with an unregistered epsilon.
Because symmetric finite extension is redundant, do not assert `T=sum(x^2)` or call these exact spectral-energy fractions. [W4]
The relationship of scale to frequency is approximate even for regular sampling; a coefficient share does not identify microstructure noise or prove useful signal.

## Sampling and causal boundaries

Source resolution 1min does not require the reference wavelet input to change to 1min sampling.
Changing sixteen 10min returns to sixteen 1min returns changes both horizon and scale.
Changing sixteen returns to 160 1min returns while retaining level 2 also changes scale.

**Design conflict to resolve explicitly:** sixteen 10min returns require 160 trading minutes, longer than a continuous afternoon segment available before 15:59. A same-session 160-minute window can be structurally unavailable.
Proposed reference option: define valid 10min endpoints separately within each continuous session, never create a lunch-spanning increment, then take the last sixteen complete returns in chronological trading sequence.
This is a session-compressed sequence representation; do not label it a uniform 160-minute wall-clock spectrum or assign exact 40–80-minute bands across lunch.
If uniform wall-clock sampling is mandatory, declare reference unavailable or register a different representation; do not silently shorten the window, pad missing prices, or reinterpret the index.
Symmetric padding of a bounded historical vector is causal at the prediction origin, but can distort its endpoint. Never transform the full day then slice the coefficients.

## Peer slope, correlation and residual

For aligned historical own returns `y_d` and fixed-weight peer-basket returns `x_d`, over an allowed index set `I`, define

\[
\hat\beta=\frac{\sum_{d\in I}(x_d-\bar x)(y_d-\bar y)}{\sum_{d\in I}(x_d-\bar x)^2},\qquad
\hat\alpha=\bar y-\hat\beta\bar x,
\]

\[
\hat\rho=\frac{\sum_{d\in I}(x_d-\bar x)(y_d-\bar y)}{\sqrt{\sum_{d\in I}(x_d-\bar x)^2\sum_{d\in I}(y_d-\bar y)^2}}.
\]

The first equation is OLS with an intercept [P1]; the second is Pearson correlation [P2].
Zero basket variance makes beta undefined; either zero variance makes correlation undefined.
Keep paired dates identical and reject missing pairs under the registered full-window policy instead of silently changing `I`.
Fixed equal weights `(1/2,1/2)` do not permit a missing peer to become weight 1.

`own_intraday_return - beta * peer_intraday_return` is a **beta-hedged relative move**.
It is not an exact OLS residual unless the corresponding intercept is subtracted and the fitted relation uses the same horizon/construction as the current observation.
In particular, estimating beta on origin-to-origin daily returns and applying it to today's open-to-origin return is a transfer assumption, not a mathematical identity from the market model.
A peer basket is not automatically a market portfolio; this beta is not automatically CAPM beta.

## Proposed leakage contract and independent fixtures

- Separate fixed-block learned beta/correlation state from a rolling causal feature. For the latter, historical row `t` uses only authorized dates `<t`; the block-wide future portion of training must not be used to construct earlier rows.
- If beta/correlation are classified as fitted state, estimation uses only the fit block's training partition; freeze for predictions in that block. Define construction of historical training rows explicitly, not a single full-training estimate falsely labelled rolling-60d.
- For an inner fold, recompute all fitted states from the inner-training partition. Never reuse the outer-training state.
- All raw peer timestamps and availability times obey the same prediction cutoff; as-of joins must not reach forward.
- Wavelet fixtures: W5's input `[3,7,1,1,-2,5,4,6]`; independent direct convolution; zero/constant/impulse/alternating vectors; length/order checks; inverse reconstruction; scaling of coefficients by `c` and unchanged ratios for nonzero `c`.
- Test db2 filter identities `sum(h)=sqrt(2)`, `sum(g)=0`, `sum(h^2)=sum(g^2)=1`, plus coefficient order. Never assert energy preservation for symmetric mode.
- Perturb/append future prices, excluded peers, today's target and validation rows: frozen admissible features must remain unchanged. Test lunch and missing endpoints explicitly.
- Peer fixture `x=[-1,0,1]`, `y=[-1,1,3]` yields beta 2, alpha 1, correlation 1; distinguish residual `y-alpha-beta*x=0` from beta-hedged move `y-beta*x=1`.
- Formula tolerance must be fixed before data scores: proposed float64 synthetic checks `rtol=1e-12, atol=1e-12`, with exact checks for masks, timestamps, counts and IDs.

These sources substantiate operators and statistics, not expected predictive improvement in v4.
