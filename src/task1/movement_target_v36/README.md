# Task 1 V3.6

This controlled experiment keeps the final Task 1 target unchanged while
testing a finer training label. The model predicts either signed movement
\(K=C_{close}^{tick}-C_{15:45}^{tick}\) or absolute movement \(|K|\). It then
projects the multiclass probabilities to the required final odd probability:

\[
P(Y=1)=\sum_{k:\ c\oplus(|k|\bmod 2)=1}P(K=k),
\]

where \(c\) is cutoff-price parity. This can help only if separating zero,
one-tick, two-tick, and tail regimes is easier than direct parity learning.

The V3 feature profile, selected model family, training scope/history, inner and
outer folds, threshold, and 300-day evaluation cohort are frozen. Component
ensembles use fixed equal weights. Candidate selection uses inner chronological
folds only, and the sealed Test is never scored.

```powershell
.venv\Scripts\python.exe -m src.task1.movement_target_v36.run --stage all
.venv\Scripts\python.exe -m src.task1.movement_target_v36.verify
```
