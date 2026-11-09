# Batch E model handoffs

These are immutable copies from the latest fetched teammate refs. They live
outside `src/task2/` and `src/task3/`; peer-owned source directories and refs
were not changed.

| Package | Source ref / commit | Handoff identity | Initial compatibility |
|---|---|---|---|
| `task2_cnn_morning/peer_src/` | `origin/Task2/experimentsCNN` / `56d9d5008043356d70a867e4b78c0581246d5a9c` | `task2-signed-stft-shadow-v1` | Adaptation required: candidate declares 09:59 cutoff; replay used 09:20 and exact 10:00 open-to-12:30 close target. Cutoff equivalence was smoke-checked on one date per symbol, not established for full live deployment. |
| `task2_afternoon_v37_v40/` | `origin/codex/task2-final-afternoon` / `8efe02689273be464bdd5a50bb7b554e259b122c` | `task2-final-afternoon-advanc-v37-kbank-v40-v1.0.1` | Target/cutoff match the shared contract. Adapter, source parity, and feature tests remain required. |
| `task3_v9/` | `origin/dev/athiphat-task3` / `fe990a6803e2093d6d0b9f62656ffdf68d86bbea` | fitted v9 bundle, train end 2026-10-21 | Morning/afternoon targets align. Cutoff-safe input materialization, fallback evidence, and parity tests remain required. |

The packages are pinned copies, not a merge. The Task 2 morning tree includes
the afternoon candidates too because its signed manifest hashes the complete
candidate set. The `afternoon_1259` CNN candidate is not registered: its
14:30-open to 16:30-close target does not match the shared official-close
target. No package is registered `READY` by virtue of being present here.

Verify copied artifact checksums with:

```bash
python3.11 scripts/verify_batch_e_handoffs.py
```

Task 2 CNN inference requires its pinned CPU PyTorch environment. The Task 2
afternoon package also requires PyTorch. Task 3 v9 has its separate pinned
NumPy/Pandas/scikit-learn/joblib runtime. Local round adapters now register all
four handoffs and use cutoff-safe snapshots. Registration means the code and
release contract are available; each slot still checks actual input coverage,
and Task 3 fails closed unless its XD completeness evidence is present. Current
data-source gaps and verification boundaries are listed in
[`docs/BATCH_E_ADAPTER_COVERAGE.md`](../../../../docs/BATCH_E_ADAPTER_COVERAGE.md).
