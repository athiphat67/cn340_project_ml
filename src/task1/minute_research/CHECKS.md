# Verification record — 2026-09-07

Executed locally with Python 3.11. No CI service or remote workflow was triggered.

| Check | Result |
|---|---|
| `python -m unittest discover -s tests/task1/minute_research -v` | PASS, 17 tests |
| `python -m unittest discover -s tests/task1/v2 -v` | PASS, 23 existing V2 tests |
| `python -m src.task1.minute_research.verify` | PASS, 129 artifact assertions |
| `python -m compileall -q src` | PASS |
| Imports of joblib, matplotlib, numpy, pandas, sklearn, yaml, dotenv | PASS |
| `git diff --check` | PASS |
| Whitespace/newline checks for 14 new code/config/test/document files | PASS |
| Local Markdown links in the new research documentation | PASS |
| Dataset prepare, training, report commands | Completed successfully |

Artifact verification includes frozen source/data hashes, prior-day official context, all arm cutoff and sealed guards, identical inner evaluation boundaries, inner-only winner reconstruction, and deterministic replay of the ten primary outer model fits. Maximum absolute OOF probability error was `8.326672684688674e-17`. Target-free prediction smoke tests are explicitly in-sample and are not additional accuracy claims.

Non-fatal environment observations:

- An existing V2 test emitted a joblib warning about physical-core discovery and fell back to logical cores.
- Matplotlib could not write its default user cache under the sandbox and used its temporary-cache fallback; imports succeeded.
- Git warned that the modified Task 1 README may be converted from LF to CRLF on a subsequent Git write; whitespace validation passed.
- The optional PDF skill file was absent. A one-off PDF reader was installed into an ignored local tool-cache directory and successfully extracted the public SET specification. The installer lingered after reporting successful installation and was interrupted after document inspection; no ML dependency or shared virtual-environment package was changed by that targeted install.
- The PDF review checked extracted specification text, not rendered layout; no SET binary-data parser is claimed as implemented or validated.

No commit, push, merge, remote configuration change, paid subscription, trade, or outbound message was made. Existing models, raw inputs and unrelated working-tree changes were preserved. Public documentation was downloaded read-only from SET.
