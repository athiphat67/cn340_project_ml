# 10: Make the comparison reproducible and verify the integration

**What to build:** Make the completed comparison reproducible from documented commands and verify the entire affected system. A collaborator should be able to understand the protocol, rerun any symbol/model stage, regenerate reports from recorded outputs, and distinguish development validation from the untouched final test period.

**Blocked by:** 09: Run the real-data comparison and select winners.

**Status:** resolved

- [x] Documentation explains prerequisites, structural-audit execution, per-model selection and tuning, expanding evaluation, final refitting, report regeneration, and expected output locations.
- [x] Documentation states that the three expanding blocks are development-validation folds and that the final 15% has not been evaluated.
- [x] Commands are verified under the repository's declared Python version and work both from the repository root and through supported module entry points.
- [x] The combined report can be regenerated from machine-readable records without retraining models or manually transcribing metrics.
- [x] All affected existing and new targeted tests pass, including dataset, feature, target, selection, model, prediction, report, chronology, adapter, and leakage-audit behavior.
- [x] Python syntax compilation matching repository CI succeeds for the source tree.
- [x] Documentation links, headings, commands, configuration references, and interpretation notes are checked.
- [x] Whitespace validation passes and every working-tree change is reviewed and attributed to this specification.
- [x] Any runtime limitation, nondeterministic tolerance, unavailable hardware path, or unverified assumption is recorded honestly.
- [ ] No commit, push, merge, remote issue mutation, or final-test evaluation is performed as part of this ticket.

## Answer

Documented full and report-only commands and output locations. The affected suite and source compilation pass; the repository-wide compile command only encounters an ignored local Python 3.12 library fixture under src/task2/.venv. The later explicit $implement instruction requires a local commit and supersedes this ticket's no-commit checkbox; nothing is pushed or changed remotely.
