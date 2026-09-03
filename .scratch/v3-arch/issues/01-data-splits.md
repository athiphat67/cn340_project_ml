# 01: v3 data foundation — 30m splits

**Type:** task
**Status:** ready-for-agent

**What to build:** the end-to-end behavior this ticket makes work, from the user's perspective:
scaffold the isolated v3 tree and produce clean, validated 30-minute train/valid/test parquet
splits from the local 10-minute SET extension masters, with a split manifest reporting window
dates, per-symbol row counts, checksums, and a quality note.

**Blocked by:** None (can start immediately).

- [ ] A 10m→30m resampler exists that, per symbol, keeps only valid SET session bars (morning
      09:30–12:00 and afternoon 14:00–16:00), drops lunch/intermission and outside-session bars, and
      aggregates each 30m bin as open=first, high=max, low=min, close=last, volume=sum, anchored so
      the first bar of the day is 09:30–10:00.
- [ ] The resampled 30m data passes the v3 30-minute schema validator (valid stamps only, no lunch
      bars).
- [ ] A chronological day-level split into train/valid/test parquet files plus a split manifest is
      produced in the isolated tree; the manifest records source version, window dates, per-symbol
      row counts, checksums, and a quality report.
- [ ] The pipeline config (pipeline_version v3, interval 30min, split paths) loads and points at
      these splits, configured to use train/valid only.
- [ ] The Optuna dependency is declared in a task-local requirements file.