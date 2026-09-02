# Governance records (protocol 12.3)

Small records that are **committed**, unlike `artifacts/task3/v3/<RUN_ID>/` which is
gitignored. A record that is missing a required field, or whose artifact hash cannot be
found, is `INVALID` — it is never "written up later" (protocol 12.3).

| File | Written by | Rule |
|---|---|---|
| `validation_ledger.jsonl` | M7 `govern/ledger.py`, one line per config before its metric is read | **append only** — an existing line is never edited or deleted (protocol 11.3) |
| `incident_ledger.jsonl` | any stage or investigation that trips a gate or crosses a boundary | append only · fields of protocol 10.3: gate id, RUN_ID, first bad key, expected/actual, affected hashes, root cause, disposition |
| `blind_prediction_ledger.jsonl` | M10 `deploy-predict`, one line per trading day before 16:00 | append only · a prediction is never edited after it is locked |
| `freeze_record.yaml` | owner, at the Phase 6 -> 7 gate | **absent on purpose until the champion is frozen** — `confirm-predict` refuses to run without it, so an empty placeholder would break that gate |

An empty `.jsonl` means "no record yet", which is a fact worth committing; a missing file
would leave "none yet" and "lost" indistinguishable.
