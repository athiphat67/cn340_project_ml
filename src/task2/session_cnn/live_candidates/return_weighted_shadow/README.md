# Return-weighted two-stock shadow package

This package requires the project repository on PYTHONPATH. Run from its root.
Install the pinned dependencies in requirements.txt in Python 3.11. Model
inference uses CPU and loads local prefixes and two seed checkpoints offline.

    python -m src.task2.session_cnn.predict_return_weighted_shadow --symbol ADVANC --session morning --date 2025-06-30 --as-of 2025-06-30T09:29:00+07:00 --bars bars.csv --calendar calendar.csv --package src/task2/session_cnn/live_candidates/return_weighted_shadow

Use ADVANC or KBANK and morning or afternoon. The afternoon as-of window is
12:59 through before 13:00 Bangkok time. Morning is 09:29 through before 09:30.
The calendar CSV needs a sorted unique trade_date column with the previous
scheduled trading date and target date. See manifest.json for the bar schema,
threshold, model files, feature geometry, hashes and historical metrics.
Bar timestamps and available_at must be timezone-aware. Inputs are observed
complete M1 bars and the actual first-availability timestamp. Morning uses
the prior scheduled session's last 96 returns. Afternoon uses the same day's
morning session. An incomplete eligible history returns no_signal.

The afternoon target is the M1 close ending 16:30 greater than the M1 open
starting 14:30. The morning target is the M1 close ending 12:30 greater than
the M1 open starting 10:00. These are M1 proxies for official prices. Scores
are mean sigmoid scores of the two checkpoints and Up means score >= 0.50.

Models were trained through 2025-05-27. Both failed the full benchmark on
historical test dates which were exposed in other experiments. This package
is for shadow testing and requires a fresh forward evaluation. The 8 golden
cases and fixture are in golden_cases.json. The package is versioned with its model checkpoints in this repository.
