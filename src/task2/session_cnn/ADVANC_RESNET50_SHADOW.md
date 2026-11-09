# ADVANC ResNet-50 shadow handoff

The package freezes the Ticket 04 ADVANC ResNet-50 close-to-close candidate
with two seeds per session and threshold 0.50. The historical test from
28 May 2025 through 5 November 2026 gave balanced accuracy of 53.33% in
the morning and 53.52% in the afternoon. Gross XIRR was 20.28% against
11.33% buy-and-hold on the same dates. These results use M1 bar prices.
The package is intended for shadow testing.

## Release files and CPU setup

The Task 2 checkout includes the [release manifest]
(live_candidates/advanc_resnet50_shadow/manifest.json) and offline weights in
`src/task2/session_cnn/live_candidates/advanc_resnet50_shadow/`.
It contains the manifest, golden cases, frozen ResNet-50 prefix and four
final-block/head checkpoints. Inference reads all model weights from these
files. It can run offline after installing the
[pinned CPU dependencies](requirements_advanc_resnet50_shadow.txt) in Python 3.11.

~~~powershell
python -m pip install -r src/task2/session_cnn/requirements_advanc_resnet50_shadow.txt
python -m src.task2.session_cnn.predict_advanc_resnet50_shadow --help
~~~

## Send each forecast before the deadline

All times use Asia/Bangkok. The scheduler supplies the actual decision
timestamp as `--as-of` and records the delivery time separately.

| Round | Accepted decision window | Feature history |
|---|---|---|
| Morning | 09:29 inclusive, 09:30 exclusive | Previous scheduled SET trading date, afternoon ending 16:30 |
| Afternoon | 12:59 inclusive, 13:00 exclusive | Same trading date, morning ending 12:30 |

Supply a CSV with the following columns.

~~~text
symbol,timestamp,bar_end,available_at,open,high,low,close,is_complete,is_imputed
~~~

Use ADVANC M1 bars. `timestamp` is the bar start and `bar_end` is exactly
one minute later. Use explicit timezone offsets. `available_at` is the
first receipt time of that finalized version. The runner uses completed,
non-imputed bars with both bar end and receipt at or before the cutoff.
Supply a sorted calendar CSV with a single `trade_date` column, ISO dates,
and the target scheduled trading date. Morning also needs the previous
scheduled date. Retain missing-data days in the calendar.

~~~powershell
python -m src.task2.session_cnn.predict_advanc_resnet50_shadow --session morning --date 2026-11-05 --as-of 2026-11-05T09:29:00+07:00 --bars path\to\advanc_m1.csv --calendar path\to\set_calendar.csv
python -m src.task2.session_cnn.predict_advanc_resnet50_shadow --session afternoon --date 2026-11-05 --as-of 2026-11-05T12:59:00+07:00 --bars path\to\advanc_m1.csv --calendar path\to\set_calendar.csv
~~~

The runner creates signed STFT from 96 M1 log close-to-close returns
and one leading close. It uses a 32-bar Hann window with hop 8. Tensor
order is real coefficient, imaginary coefficient and per-frame observed
fraction, in shape `[3, 17, 9]` (channels, frequency, time). It checks the
same matched eligibility as Ticket 04, including 90% observed coverage
and a maximum gap of two. The checkpoints carry the train-only normalization.

The JSON returns `forecast` with `score_up` and `decision`, or
`no_signal` with a reason and a null decision. The score averages the two
seed sigmoid outputs and a score of at least 0.50 means Up. Count delivery
at or after the deadline as a missed slot. In the historical cohort the
model forecast 210 of 349 morning slots and 133 of 349 afternoon slots.

The morning settlement is the observed M1 close ending 12:30 versus the
observed open starting 10:00. Afternoon shadow settlement is the observed
M1 close ending 16:30 versus the observed open starting 14:30. Ties are
Not Up. Compare forward results against official settlement separately
when the official data is available.

## Verify or rebuild

Run the golden cases from the source checkout with the package in its
default directory. Forecast scores use absolute tolerance 0.001.

~~~powershell
python -m pip install pytest==8.4.2
python -B -m pytest src/task2/session_cnn/tests/test_predict_advanc_resnet50_shadow.py -q -p no:cacheprovider
~~~

To rebuild, provide the existing Ticket 04 frozen artifact and historical
report directories and set `TORCH_HOME` to the verified ImageNet weights
cache. The build writes to a local artifact directory by default. Supply a new
output path when a package already exists.

~~~powershell
python -m src.task2.session_cnn.build_advanc_resnet50_shadow --output src/task2/session_cnn/artifacts/advanc_resnet50_shadow_rebuild
~~~
