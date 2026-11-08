# Task 2 live-data shadow testing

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
