# Repository Agent Instructions

## Scope

These instructions apply to the entire repository. A more deeply nested `AGENTS.md`, if added later, may refine the rules for its own directory.

Treat repository files and current working-tree changes as user-owned. Preserve work that is unrelated to the approved task.

## Context routing

Read the relevant source-of-truth document before planning or changing that area. If several triggers match, read every applicable document.

- Setup, dependencies, Git workflow, reviews, or collaboration: read `CONTRIBUTING.md` and the Quick Start in `README.md`.
- Project goals, model selection, evaluation, or data leakage: read `README.md`.
- Task 1 changes: read `src/task1/README.md`.
- Task 2 changes: read `src/task2/README.md`.
- Task 3 changes: read `src/task3/README.md`.
- Configuration changes: read `configs/README.md`.
- Data work: read `data/README.md` and the README for the affected data stage.
- Pull Request preparation: read `CONTRIBUTING.md` and `.github/pull_request_template.md`.

Use these documents as pointers instead of copying their contents into new instructions. Keep each rule in one authoritative place.

## Approval workflow

1. Understand the request and inspect the relevant files. Read-only inspection is allowed before approval when needed to prepare an accurate plan.
2. Before writing files or changing local or remote state, state the exact scope, files, assumptions, and planned verification.
3. Wait for explicit user approval.
4. Make the smallest change that satisfies the approved scope.
5. If new work or a material assumption appears, stop and request approval for the expanded scope.
6. Verify the result and report it. Suggest the next step without starting it.

Approval for a file edit does not imply approval to commit, push, open a Pull Request, change repository settings, install system software, or mutate an external service. Obtain separate explicit approval for those actions.

## Working-tree safety

- Run `git status --short` before editing and again before reporting completion.
- Preserve unrelated modified and untracked files.
- Review the current file before modifying it; do not overwrite concurrent user changes.
- Keep formatting changes limited to files and lines in scope.
- Use non-destructive Git commands. Never discard, reset, rewrite, or force-push user work without explicit authorization.
- Do not create commits, push branches, merge changes, or change GitHub settings unless the user explicitly requests that action.
- Do not use `git add -f` to bypass repository safeguards without explicit team approval.

## Project conventions

- Use Python 3.11 as declared by the repository.
- Put shared Python dependencies in `requirements.txt`.
- Put task-only dependencies in the corresponding task requirements file.
- Explain every new dependency and verify installation in a clean environment.
- Do not select or add an ANN framework until the team approves one.
- Keep changeable experiment values in configuration rather than hard-coding them in source code.
- Separate loading, feature construction, target construction, training, evaluation, and prediction logic.
- Make reusable project logic callable from a script or Python module. A notebook may support exploration, but it must not be the only implementation of production logic.
- Consolidate genuinely shared logic rather than copying implementations across tasks.
- Treat target definitions, shared schemas, split rules, metrics, and shared dependencies as cross-team changes that require explicit approval.

## Machine-learning correctness gates

For model, feature, preprocessing, target, split, or evaluation work, all applicable gates must hold:

- Preserve chronological ordering for train, validation, and test splits.
- Fit scalers, encoders, imputers, feature selectors, and learned preprocessing on training data only.
- Build every feature from information available at or before the prediction cutoff.
- Ensure rolling and expanding calculations cannot access future rows.
- Use validation data for model and hyperparameter selection.
- Reserve test data for final reporting; do not tune against it.
- Compare candidate models with an appropriate baseline.
- Record the task, symbol, feature set, periods, split, seed, model parameters, and metrics needed to reproduce an experiment.
- Investigate unexpectedly strong results for leakage before treating them as an improvement.

A change to a target, cutoff, split, metric, or evaluation protocol is incomplete until the team approves it and the relevant documentation is updated.

## Task 3 v4 results embargo

Active until Task 3 v4 freezes its design. Purpose: keep v4's design choices from being
tuned — through an agent — against results already measured on v1/v2/v3 test data.

Do not read, quote, summarise, or grep the following, and do not reach them through
`git show`, `git log -p`, `git diff`, or any other history command:

- `src/task3/final_report_version3.md`
- `src/task3/versions1/PHASE_LOG.md`, `src/task3/versions1/MODEL_SELECTION.md`, `src/task3/versions1/ACCEPTANCE_CRITERIA.md`
- `src/task3/versions2/PHASE_LOG_30M.md`, `src/task3/versions2/signal_screen_ledger.jsonl`, `src/task3/versions2/research_hypotheses.jsonl`
- `src/task3/versions3/records/*.jsonl`
- `src/task3/versions3/eda/EDA_REPORT.md`, `src/task3/versions3/eda/output/*.json`
- `~/task3_embargo/**` — all v1-v3 run outputs, moved out of the working tree:
  `v1_processed/` (was `data/processed/task3/`), `v2_processed/` (was `data/processed/task3_30m/`),
  and `v3/` (was `artifacts/task3/v3/`)

Readable throughout, because they carry method rather than outcome:

- all pipeline and stage code under `src/task3/versions*/` — v4 forks v3, so its structure is required reading
- `src/task3/versions3/docs/**` (protocol, prediction spec, feature registry)
- `src/task3/versions3/configs/**` and `src/task3/versions3/registries/**`
- `data/final_data/task3-v3-pit-snapshot/**` (a point-in-time input, not a result)

If an embargoed number is needed to proceed, stop and ask the user; do not retrieve it.
Comparing v4 against v3 is legitimate only after v4's results are locked.

## Secrets, data, and artifacts

- Keep credentials in local environment variables. Store only variable names and non-secret examples in `.env.example`.
- Avoid printing secrets or including them in commands, logs, screenshots, tests, or error messages.
- Treat raw data as immutable input.
- Follow `.gitignore` for generated data, predictions, models, caches, and experiment artifacts.
- Commit reusable code, configuration, and small summaries rather than large generated artifacts.
- If a secret may have entered Git history, report it immediately and recommend revocation or rotation; deleting the latest copy is not sufficient.

## Verification

Choose checks in proportion to the change and run every relevant check before declaring completion.

- Run targeted tests for the behavior that changed.
- Run the checks represented in `.github/workflows/ci.yml` when the change can affect them.
- For Python changes, verify imports or execution in Python 3.11 and check syntax for affected modules.
- For dependency changes, install from the modified requirements file in a clean environment.
- For documentation changes, verify local links, commands, headings, and formatting.
- Run `git diff --check` and inspect `git status --short`.
- Review every changed file and account for each change in the final report.

Never claim that a check passed unless it was run successfully. State which checks were not run and why.

Work is complete only when the approved behavior is implemented, applicable checks pass, documentation matches the result, and no unrelated change is included.

## Final report

Report:

- What changed and why.
- Which files changed.
- Which checks ran and their results.
- Any limitation, unverified assumption, or follow-up work.
- Whether anything was committed, pushed, merged, or changed remotely.

Propose the next useful step, then wait for approval before taking it.

## Agent skills

### Issue tracker

Issues live in this repo's GitHub Issues (athiphat67/cn340_project_ml); use the `gh` CLI. See `docs/agents/issue-tracker.md`.

### Domain docs

Single-context: one `CONTEXT.md` + `docs/adr/` at the repo root. See `docs/agents/domain.md`.
