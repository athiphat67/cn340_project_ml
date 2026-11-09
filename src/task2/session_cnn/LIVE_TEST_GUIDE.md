# Task 2 live-data shadow testing

For the 09:30 and 13:00 delivery deadlines, use the
[09:29 morning runner](#submit-the-morning-shadow-forecast-before-0930) and the
[12:59 morning-context afternoon runner](#submit-the-afternoon-shadow-forecast-before-1300).
The manifests below distinguish those profiles from earlier replay packages.

This handoff freezes the first-fold signed-STFT CNNs evaluated in the historical
replay. Use the package to log predictions and simulate positions with observed
market data. [Package manifest](live_candidates/manifest.json)

The development validation results combined two folds and were 12.95% gross
XIRR for ADVANC and 29.54% for KBANK. The checkpoints in this package use only
Fold 1, with the distinct historical replay results below. The package contract
is 09:59 and 14:29 Bangkok with one-minute bar settlement. A deployment at
09:30 and 13:00 using an exchange Official Close target requires its own
cutoff-aligned model and validation.

| Stock | Candidate | Morning balanced accuracy | Afternoon balanced accuracy | Gross XIRR | Buy-and-hold gross XIRR |
|---|---|---:|---:|---:|---:|
| ADVANC | [Original signed-STFT CNN](live_candidates/ADVANC/manifest.json) | 51.51% | 50.40% | 12.45% | 10.33% |
| KBANK | [Shared CNN with 0.05 holding-return penalty](live_candidates/KBANK/manifest.json) | 55.03% | 50.80% | 14.90% | 30.17% |

Accuracy uses the historical frozen cohort dates. Continuous trading uses
each stock's full cohort span through 21 October 2026, starting on 16 May
2025 for ADVANC and 15 May 2025 for KBANK. These are already-exposed dates.
At 10 basis points per side the historical net XIRRs were −2.33% and −8.44%,
respectively. KBANK fell short of the gross buy-and-hold benchmark. Both
candidates are designated for shadow testing.

## Submit the morning shadow forecast before 09:30

Run the morning adapter for each symbol. Its cutoff is 09:29 Bangkok.
Supply the actual timezone-aware decision time as `--as-of` in the window
from 09:29 inclusive to 09:30 exclusive. The snapshot uses bars ending by
09:29 that were also received by 09:29. The morning label remains the
observed close of the M1 bar ending 12:30 greater than the observed open
of the M1 bar starting 10:00.

~~~powershell
python -m src.task2.session_cnn.predict_predeadline --symbol ADVANC --date 2026-10-21 --as-of 2026-10-21T09:29:00+07:00 --bars path\to\advanc_m1_snapshot.csv --calendar path\to\set_calendar.csv --device cpu
~~~

The JSON adds `contract` and `submit_before` to the existing decision
record. Use `submit_before` to enforce the delivery deadline in the
scheduler and log the actual receipt time. A forecast delivered at or after
09:30 counts as a missed slot even if inference started on time.

A historical comparison on 12 dates per stock produced identical scores,
decisions and signal eligibility at 09:29 and 09:59. ADVANC forecast all 12
dates and KBANK forecast 11. The comparison used bar-end time as a proxy
for historical receipt time. Use actual feed receipt times during shadow
testing.

## Submit the afternoon shadow forecast before 13:00

For each scheduled trading date, run the afternoon adapter once per
symbol from 12:59 inclusive to 13:00 exclusive, Bangkok time. Use the
same M1 CSV schema as for the morning. The afternoon adapter needs only
the target date's morning bars. The calling scheduler supplies the date
and enforces the delivery deadline in `submit_before`.

~~~powershell
python -m src.task2.session_cnn.afternoon_morning_1259 --symbol KBANK --date 2026-10-21 --as-of 2026-10-21T12:59:00+07:00 --bars path\to\kbank_m1_snapshot.csv --device cpu
~~~

The signed STFT uses the trailing 96 M1 returns of the session ending
12:30, with a 32-bar Hann window and 8-bar hop. ADVANC uses two signed
close-return channels. KBANK adds signed open-to-close and high-to-low
channels. The two context inputs are the 10:00 open-to-12:30 close log
return and realized volatility, computed as the square root of the
sum of squared log returns across consecutive observed morning closes.
Both endpoints must be observed. The spectrogram applies the contract's
coverage and bounded gap rules. Missing coverage emits `no_signal` for
either stock. This profile uses neither afternoon reopening features nor
a KBANK fallback.

The JSON carries `target_kind: m1_bar_proxy`. Here Up means the observed
close of the M1 bar ending 16:30 exceeds the observed open of the M1 bar
starting 14:30. Ties are Not Up. Report comparisons against the SET
Official Close separately when the official settlement data is available.

To regenerate the afternoon checkpoint manifest, weights and replay
report, use Python 3.11 with NumPy, pandas, PyArrow and a CUDA-enabled
PyTorch installation. The command writes to the local ignored
`artifacts/afternoon_1259/` and `reports/afternoon_1259/` directories.
The published checkpoints are bundled in the [morning-context package]
(live_candidates/afternoon_morning_1259/manifest.json). The adapter uses
that directory by default. Pass an explicit `--artifacts` directory to
test a locally regenerated set.

~~~powershell
$env:CUDA_MODULE_LOADING = "LAZY"
$env:CUBLAS_WORKSPACE_CONFIG = ":16:8"
$env:CUBLASLT_WORKSPACE_SIZE = "0"
$env:PYTORCH_NO_CUDA_MEMORY_CACHING = "1"
python -m src.task2.session_cnn.train_afternoon_predeadline --release D:\cn340_project_ml\master-1m-20261106 --device cuda --disable-cudnn
~~~

The fit uses three expanding validation folds from the 70–85% date
segment, followed by a refit on the first 85% and a replay on the final
15%. These are historical dates and results do not establish forward
performance. The fit accumulates gradients in CUDA microbatches before
each configured optimizer update. The M1 release uses bar-end time as a
proxy for historical receipt time. The live adapter uses actual receipt
time from the feed.

The released afternoon models scored 48.71% balanced accuracy for ADVANC
and 45.03% for KBANK on the historical final 15% segment, with forecast
coverage of 58.45% and 55.01%, respectively. Use them for shadow testing.

Check both deadlines with the [two-round golden cases](live_candidates/predeadline_morning_context_goldens.json).

~~~powershell
python -B -m pytest src/task2/session_cnn/tests/test_predeadline_morning_context_package.py -q -p no:cacheprovider
~~~

## Predeadline (12:59) afternoon package

A second package reuses the full frozen CNN campaign (holdout from 15 May
2025) to move the afternoon decision one round earlier: the cutoff is 12:59
and the entry stays at 14:30 against the same 16:30 bar-proxy target.
Because both candidates consume the 96-bar spectrogram of the same-date
morning block that ends at 12:30, the 12:59 decision sees exactly the input
window used during training and no post-cutoff bar can enter it.
[Package manifest](live_candidates/afternoon_1259/manifest.json) ·
[Golden cases](live_candidates/predeadline_golden_cases.json) ·
[Runner](afternoon_predeadline.py)

| Stock | Candidate (input · architecture) | Holdout balanced accuracy | Model net return | Buy-and-hold net return |
|---|---|---:|---:|---:|
| ADVANC | [signed-STFT · inception](live_candidates/afternoon_1259/manifest.json) | 54.99% | −24.85% | 12.95% |
| KBANK | [log-power STFT · efficientnet](live_candidates/afternoon_1259/manifest.json) | 45.44% | −13.25% | 46.17% |

Both symbols lost to buy-and-hold in the frozen replay and KBANK scored
below chance (45.44%, `beat_chance: false`). The package is for shadow
testing only; do not treat its Up decisions as validated signals. The two
seeds (42 and 43) per symbol are averaged in the score just like the 14:29
package. Verify the deployment with the six predeadline golden cases, which
cover both stocks in both synthetic rounds and the post-cutoff exclusion for
each stock. [Predeadline test](tests/test_predeadline_package.py)

~~~powershell
python -B -m pytest src/task2/session_cnn/tests/test_predeadline_package.py -q -p no:cacheprovider
python -m src.task2.session_cnn.afternoon_predeadline --symbol ADVANC --date 2026-10-21 --as-of 2026-10-21T12:59:00+07:00 --bars path\to\advanc_m1_snapshot.csv --calendar path\to\set_calendar.csv --device cpu
~~~

The runner validates bars, availability and the calendar exactly like the
14:29 runner, rejects any as-of outside [12:59, 14:30), and emits
`no_signal` when the morning block is unavailable; there is no reopening
fallback in this package.

## Set up the runner

From the repository root, use Python 3.11 with the pinned CPU inference
dependencies. The historical verification also used the CUDA 12.6 build of
PyTorch 2.13.0. Check the golden cases before deploying a different build or
runtime. [Pinned CPU dependencies](live_candidates/requirements.txt) ·
[PyTorch installation](https://pytorch.org/get-started/locally/)

~~~powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r src/task2/session_cnn/live_candidates/requirements.txt
python -m src.task2.session_cnn.predict_live --help
~~~

The manifests pin the session weights and thresholds. ADVANC uses two seeds
per session at 0.50. KBANK uses two seeds shared by both sessions at 0.45, with
a separate frozen afternoon fallback threshold. The runner checks each
checkpoint hash before loading it and averages the seed sigmoid scores.
The top-level manifest records the input tensor shape and exact feature
order. Checkpoints contain the fitted spectral and context normalization
arrays along with the weights.

## Verify the adapter with golden cases

The six synthetic cases cover both stocks in both rounds, KBANK's reopening
fallback, and a missing-history response. They carry expected scores,
thresholds, decisions, and metadata. Compare scores using an absolute
tolerance of 0.000001 and compare the other fields exactly. The fixtures
include post-cutoff bars so adapters can verify that their timestamp
filtering excludes them. [Golden cases](live_candidates/golden_cases.json) ·
[Fixture builder and test](tests/test_live_golden_cases.py)

~~~powershell
python -m pip install pytest==8.4.2
python -B -m pytest src/task2/session_cnn/tests/test_predict_live.py src/task2/session_cnn/tests/test_live_golden_cases.py -q -p no:cacheprovider
~~~

To export the synthetic KBANK afternoon input for an adapter that expects
CSV files, run the following from the repository root in PowerShell.

~~~powershell
@'
from src.task2.session_cnn.tests.test_live_golden_cases import build_fixture, load_goldens

golden = load_goldens()
case = next(item for item in golden["cases"] if item["id"] == "kbank_afternoon")
bars, calendar = build_fixture(golden, case)
bars.to_csv("task2_golden_bars.csv", index=False)
calendar.to_csv("task2_golden_calendar.csv", index=False)
print(case["expected"])
'@ | python -B -
python -m src.task2.session_cnn.predict_live --symbol KBANK --session afternoon --date 2025-06-30 --as-of 2025-06-30T14:29:00+07:00 --bars task2_golden_bars.csv --calendar task2_golden_calendar.csv --device cpu
~~~

## Prepare one decision snapshot

- Supply a single-symbol M1 CSV with columns
  `symbol,timestamp,bar_end,available_at,open,high,low,close,is_complete,is_imputed`.
  The timestamp denotes the bar start. Use finalized OHLC and timestamps
  with explicit offsets. The availability timestamp is when the feed first
  supplied the finalized values used for this decision. If a bar was revised,
  reconstruct the version actually visible at cutoff. Use actual receipt
  times for live testing.
- Supply a sorted CSV with one `trade_date` column, ISO dates, and at least
  20 prior scheduled SET trading dates plus the target date. Include prior
  observed bars for those dates. An exchange holiday belongs outside this
  calendar, while a scheduled date with missing data stays in it.
- The prediction cutoffs are 09:59 and 14:29 Bangkok time. The designated
  replay entries are 10:00 and 14:30. The outcome uses the observed open and
  the close of the bar ending 12:30 or 16:30. Ties count as Not Up.
- Record the actual decision time as `--as-of`. Run at or just after cutoff
  and before entry. The runner excludes bars whose end or availability time
  exceeds the cutoff. It skips incomplete and imputed records and rejects
  ambiguous duplicate timestamps.

~~~powershell
python -m src.task2.session_cnn.predict_live --symbol KBANK --session afternoon --date 2026-10-21 --as-of 2026-10-21T14:29:00+07:00 --bars path\to\kbank_m1_snapshot.csv --calendar path\to\set_calendar.csv --device cpu
~~~

The output is a JSON decision record. A forecast records the score, threshold
and input type. KBANK can issue an afternoon fallback when its long history
is unavailable and the observed reopening path passes coverage checks.
Otherwise insufficient history emits `no_signal`. Record validation errors
as failed slots and retain the error in the monitoring log. Run the same
command for each scheduled stock and session.

## Run and evaluate the shadow period

1. Before the first live date, record the commit, candidate manifest hashes,
   feed, calendar, first date, planned end or minimum sample, entry/exit fill
   proxies, and cost assumptions. Keep the checkpoints and thresholds fixed
   for the entire period. The historical cohort above is suitable for a
   smoke replay. Use later, unviewed completed dates for forward confirmation.
2. At each cutoff, capture the input snapshot, decision time, candidate,
   score and status. Use a unique key of stock, date and session. Keep the
   first decision and record a missed or invalid slot when its entry time has
   passed. Record observed entry prices and settled labels independently of
   whether a forecast exists.
3. Maintain one long-or-cash paper position per stock across both sessions
   and overnight. Buy at the designated observed open on Up when in cash,
   hold repeated Up, and sell on Not Up when long. Missing decisions and
   missing entry fills carry the existing position. Mark the final holding
   at the common observed 16:30 close. Use the same start, end, and starting
   capital for buy-and-hold. [Replay logic](../session_raw_models/strategy.py)
4. Report forecast and fill coverage, balanced accuracy by session, both
   recalls, F1-Up, combined gross XIRR, trade count and cost sensitivity.
   The two benchmarks require balanced accuracy strictly above 50% in
   each session and gross XIRR above matched buy-and-hold. Report paired
   trading-day block uncertainty. Keep point estimates and confirmation
   separate, and preserve the original candidate records for review.
